import copy
import gzip
import hashlib
import io
import json
from pathlib import Path
import ssl
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend/scripts'))
import registry_blobs as blobs
from publish_verified_image import Registry, NoRedirect, registry_transport


def sha(data):
    return 'sha256:' + hashlib.sha256(data).hexdigest()


class Response(io.BytesIO):
    def __init__(self, data=b'', status=200, **headers):
        super().__init__(data)
        self.status, self.headers = status, headers

    def getheader(self, name, default=None):
        return self.headers.get(name, default)


class BlobTests(unittest.TestCase):
    def fetch(self, responses, *, limit=1024, data=b'configuration'):
        connection = Mock()
        calls = []
        def request(url, headers, timeout, context):
            calls.append((url, headers.copy()))
            return connection, responses.pop(0)
        with patch.object(blobs, 'open_https', side_effect=request):
            result = blobs.download_blob('https://ghcr.io/blob', sha(data),
                authorization='Bearer secret', limit=limit)
        return result, calls

    def test_cross_origin_https_redirect_strips_all_credentials(self):
        result, calls = self.fetch([Response(status=302, Location='https://storage.example/blob?signature=hidden',
                                             **{'Set-Cookie': 'sensitive=value'}), Response(b'configuration')])
        self.assertEqual(result, b'configuration')
        self.assertEqual(calls[0][1]['Authorization'], 'Bearer secret')
        for header in ('Authorization', 'Cookie', 'Referer', 'Proxy-Authorization'):
            self.assertNotIn(header, calls[1][1])

    def test_even_same_origin_redirect_receives_no_credentials(self):
        _, calls = self.fetch([Response(status=307, Location='/other'), Response(b'configuration')])
        self.assertNotIn('Authorization', calls[1][1])

    def test_all_supported_redirect_statuses(self):
        for status in (301, 302, 303, 307, 308):
            with self.subTest(status=status):
                self.fetch([Response(status=status, Location='https://storage.example/blob'), Response(b'configuration')])

    def test_downgrade_and_unsafe_destinations_rejected_before_request(self):
        for url in ('http://storage.example/blob', 'https://localhost/blob', 'https://127.0.0.1/blob',
                    'https://[::1]/blob', 'https://user:pass@storage.example/blob',
                    'https://storage.example:8443/blob', 'file:///etc/passwd',
                    'https://storage.example/blob#fragment', 'https://storage.example/\nsecret'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                self.fetch([Response(status=302, Location=url)])

    def test_private_mixed_dns_and_rebinding_targets_rejected(self):
        for addresses in (['127.0.0.1'], ['169.254.169.254'], ['10.0.0.1'], ['8.8.8.8', '192.168.0.1'], ['::ffff:8.8.8.8']):
            results = [(2, 1, 6, '', (address, 443)) for address in addresses]
            with self.subTest(addresses=addresses), patch.object(blobs.socket, 'getaddrinfo', return_value=results), self.assertRaises(ValueError):
                blobs.public_addresses('storage.example')

    def test_checked_ip_is_pinned_and_original_tls_name_retained(self):
        connection = Mock()
        with patch.object(blobs, 'public_addresses', return_value=['8.8.8.8']), \
             patch.object(blobs.http.client, 'HTTPSConnection', return_value=connection) as constructor, \
             patch.object(blobs.socket, 'create_connection') as connect:
            context = ssl.create_default_context()
            blobs.open_https('https://storage.example/path?signature=hidden', {}, 10, context)
            self.assertEqual(constructor.call_args.args, ('storage.example', 443))
            connection._create_connection(('storage.example', 443), 10, None)
            connect.assert_called_with(('8.8.8.8', 443), 10, None)

    def test_redirect_loop_and_excessive_chain_rejected(self):
        with self.assertRaises(ValueError):
            self.fetch([Response(status=302, Location='https://ghcr.io/blob')])
        with self.assertRaises(ValueError):
            self.fetch([Response(status=302, Location=f'https://storage.example/{i}') for i in range(6)])

    def test_invalid_digest_is_rejected(self):
        with self.assertRaises(ValueError):
            self.fetch([Response(b'forged')])

    def test_stream_and_declared_size_limits(self):
        with self.assertRaises(ValueError):
            self.fetch([Response(b'configuration')], limit=2)
        with self.assertRaises(ValueError):
            self.fetch([Response(b'configuration', **{'Content-Length': '99999'})])
        with self.assertRaises(ValueError):
            self.fetch([Response(b'configuration', **{'Content-Length': '1'})])

    def test_tls_verification_cannot_be_disabled(self):
        context = ssl._create_unverified_context()
        with self.assertRaises(ValueError):
            blobs.download_blob('https://storage.example/blob', sha(b'a'), context=context)

    def test_timeout_and_missing_redirect_location_fail_closed(self):
        with patch.object(blobs, 'open_https', side_effect=TimeoutError('signed URL must not leak')):
            with self.assertRaises(ValueError) as error:
                blobs.download_blob('https://storage.example/blob', sha(b'a'))
        self.assertNotIn('signed URL', str(error.exception))
        with self.assertRaises(ValueError):
            self.fetch([Response(status=302)])

    def test_signed_urls_and_credentials_do_not_appear_in_failures(self):
        with patch.object(blobs, 'open_https', side_effect=RuntimeError('Bearer secret https://storage.example/?signature=secret')):
            with self.assertRaises(ValueError) as error:
                blobs.download_blob('https://storage.example/?signature=secret', sha(b'a'))
        self.assertNotIn('secret', str(error.exception))
        self.assertIsNone(error.exception.__cause__)

    def test_authentication_and_manifest_redirects_still_rejected(self):
        with self.assertRaises(ValueError):
            NoRedirect().redirect_request(None, None, None, None, None, 'https://storage.example')
        registry = Registry.__new__(Registry)
        registry.token, registry.client = 'secret', Mock()
        registry.client.open.side_effect = ValueError('Registry credential redirect rejected')
        with self.assertRaises(ValueError):
            registry.get('manifests/v1.3.0')
        with self.assertRaises(ValueError):
            registry.get('../unexpected')

    def test_registry_transport_diagnostics_are_sanitized(self):
        with patch('subprocess.run', return_value=Mock(returncode=1, stderr=b'https://cdn/?signed=secret')):
            with self.assertRaises(RuntimeError) as error:
                registry_transport(['skopeo', 'copy'])
        self.assertNotIn('secret', str(error.exception))

    def test_publication_writes_only_stable_alias_manifests_without_redirects(self):
        registry = Registry.__new__(Registry)
        registry.token, registry.client = 'synthetic', Mock()
        data = b'verified manifest bytes'
        registry.client.open.return_value = Response(status=201, **{'Docker-Content-Digest': sha(data)})
        registry.put_alias('v1.3.1', data, sha(data))
        request = registry.client.open.call_args.args[0]
        self.assertEqual(request.method, 'PUT')
        self.assertEqual(request.full_url, 'https://ghcr.io/v2/timberlandre-de/vorrat/manifests/v1.3.1')
        self.assertEqual(request.data, data)
        with self.assertRaises(ValueError):
            registry.put_alias('v1.3.0-amd64', data, sha(data))
        with self.assertRaises(ValueError):
            registry.put_alias('latest', data, sha(b'different'))
        registry.client.open.side_effect = ValueError('Registry credential redirect rejected')
        with self.assertRaises(ValueError):
            registry.put_alias('latest', data, sha(data))


if __name__ == '__main__':
    unittest.main()
