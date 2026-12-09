import hashlib
import http.client
import io
import os
from pathlib import Path
import socket
import ssl
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend/scripts'))
import registry_blobs as blobs
import recover_v130 as recovery

URL = 'https://api.github.com/repos/TimberlAndRE-de/Vorrat/actions/artifacts/16209702690/zip'
DATA = b'PK synthetic artifact bytes'
DIGEST = 'sha256:' + hashlib.sha256(DATA).hexdigest()


class Response(io.BytesIO):
    def __init__(self, data=b'', status=200, **headers):
        super().__init__(data)
        self.status, self.headers = status, headers

    def getheader(self, name, default=None):
        return self.headers.get(name, default)


class ArtifactDownloadTests(unittest.TestCase):
    def test_actual_header_failure_then_json_redirect_and_verified_zip(self):
        calls = []
        def request(url, headers, timeout, context):
            calls.append((url, headers.copy()))
            if url == URL:
                if not headers.get('User-Agent'):
                    return Mock(), Response(status=403)
                if headers['Accept'] != 'application/vnd.github+json':
                    return Mock(), Response(status=415)
                self.assertEqual(headers['Authorization'], 'Bearer synthetic')
                return Mock(), Response(status=302, Location='https://storage.example/file?sig=private',
                                        **{'Set-Cookie': 'secret=value'})
            self.assertEqual(headers['Accept'], 'application/octet-stream')
            for key in ('Authorization', 'Cookie', 'Referer', 'Proxy-Authorization', 'User-Agent'):
                self.assertNotIn(key, headers)
            return Mock(), Response(DATA, **{'Content-Length': str(len(DATA))})
        with patch.object(blobs, 'open_https', side_effect=request):
            with self.assertRaises(blobs.DownloadError) as original:
                blobs.download_blob(URL, DIGEST, authorization='Bearer synthetic')
            self.assertEqual((original.exception.code, original.exception.status, original.exception.hop), ('http_status', 403, 0))
            result = blobs.download_blob(URL, DIGEST, authorization='Bearer synthetic', github_artifact=True)
        self.assertEqual(result, DATA)
        self.assertEqual(len(calls), 3)

    def test_authenticated_415_is_distinct_from_validation_and_hash_failure(self):
        with patch.object(blobs, 'open_https', return_value=(Mock(), Response(status=415))):
            with self.assertRaises(blobs.DownloadError) as error:
                blobs.download_blob(URL, DIGEST, github_artifact=True)
        self.assertEqual(error.exception.code, 'http_status')
        self.assertEqual(error.exception.status, 415)

    def test_artifact_headers_cannot_be_enabled_for_other_endpoints(self):
        for url in ('https://evil.example/repos/a/b/actions/artifacts/1/zip',
                    'https://api.github.com/repos/a/b/releases/assets/1', URL + '?other=true'):
            with self.subTest(url=url), patch.object(blobs, 'open_https') as network:
                with self.assertRaises(blobs.DownloadError):
                    blobs.download_blob(url, DIGEST, github_artifact=True)
                network.assert_not_called()

    def test_malicious_redirects_fail_before_credentials_can_be_forwarded(self):
        for target in ('http://storage.example/file', 'https://127.0.0.1/file',
                       'https://user:secret@storage.example/file', 'https://storage.example:8443/file'):
            with self.subTest(target=target), patch.object(blobs, 'open_https', return_value=(Mock(), Response(status=302, Location=target))) as network:
                with self.assertRaises(blobs.DownloadError) as error:
                    blobs.download_blob(URL, DIGEST, authorization='Bearer synthetic', github_artifact=True)
                self.assertEqual(error.exception.code, 'url_validation')
                self.assertEqual(network.call_count, 1)
                self.assertNotIn('secret', str(error.exception))

    def test_truncation_length_and_digest_failures_have_safe_distinct_codes(self):
        cases = [(lambda: Response(DATA, **{'Content-Length': str(len(DATA) + 1)}), 'truncated'),
                 (lambda: Response(DATA, **{'Content-Length': '-1'}), 'content_length'),
                 (lambda: Response(b'forged'), 'sha256')]
        for response, code in cases:
            with self.subTest(code=code), patch.object(blobs, 'open_https', return_value=(Mock(), response())):
                with self.assertRaises(blobs.DownloadError) as error:
                    blobs.download_blob(URL, DIGEST, github_artifact=True)
                self.assertEqual(error.exception.code, code)
                self.assertNotIn('https://', str(error.exception))

    def test_tls_dns_timeout_and_incomplete_read_are_sanitized(self):
        for cause, code in ((ssl.SSLError('signed-url-secret'), 'tls'),
                            (socket.gaierror('signed-url-secret'), 'dns'),
                            (TimeoutError('signed-url-secret'), 'timeout'),
                            (http.client.IncompleteRead(b'signed-url-secret'), 'truncated')):
            with self.subTest(code=code), patch.object(blobs, 'open_https', side_effect=cause):
                with self.assertRaises(blobs.DownloadError) as error:
                    blobs.download_blob(URL, DIGEST, github_artifact=True)
                self.assertEqual(error.exception.code, code)
                self.assertNotIn('secret', str(error.exception))
                self.assertTrue(error.exception.__suppress_context__)

    def test_streamed_artifact_remains_size_bounded(self):
        with patch.object(blobs, 'open_https', return_value=(Mock(), Response(DATA))):
            with self.assertRaises(blobs.DownloadError) as error:
                blobs.download_blob(URL, DIGEST, limit=2, github_artifact=True)
        self.assertEqual(error.exception.code, 'size_limit')

    def test_obtain_artifact_uses_profile_and_keeps_original_pins(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {'GH_TOKEN': 'synthetic'}), \
             patch.object(recovery, 'download_blob', side_effect=blobs.DownloadError('http_status', status=410)) as download:
            with self.assertRaises(blobs.DownloadError):
                recovery.obtain_artifact(Path(directory))
            self.assertEqual(download.call_args.args, (URL, recovery.ZIP_DIGEST))
            self.assertTrue(download.call_args.kwargs['github_artifact'])
            self.assertEqual(download.call_args.kwargs['limit'], 128 * 1024 * 1024)


if __name__ == '__main__':
    unittest.main()
