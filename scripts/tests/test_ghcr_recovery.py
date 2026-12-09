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
import recover_v130 as recovery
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

    def test_recovery_writes_only_fixed_alias_manifests_without_redirects(self):
        registry = Registry.__new__(Registry)
        registry.token, registry.client = 'synthetic', Mock()
        data = b'verified manifest bytes'
        registry.client.open.return_value = Response(status=201, **{'Docker-Content-Digest': sha(data)})
        registry.put_recovery_alias('v1.3.0', data, sha(data))
        request = registry.client.open.call_args.args[0]
        self.assertEqual(request.method, 'PUT')
        self.assertEqual(request.full_url, 'https://ghcr.io/v2/timberlandre-de/vorrat/manifests/v1.3.0')
        self.assertEqual(request.data, data)
        with self.assertRaises(ValueError):
            registry.put_recovery_alias('v1.3.0-amd64', data, sha(data))
        with self.assertRaises(ValueError):
            registry.put_recovery_alias('latest', data, sha(b'different'))
        registry.client.open.side_effect = ValueError('Registry credential redirect rejected')
        with self.assertRaises(ValueError):
            registry.put_recovery_alias('latest', data, sha(data))


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.head = 'b' * 40
        self.env = {'GITHUB_EVENT_NAME': 'workflow_dispatch', 'GITHUB_REF': 'refs/heads/main',
            'GITHUB_REPOSITORY': 'TimberlAndRE-de/Vorrat', 'GITHUB_SHA': self.head,
            'GITHUB_WORKFLOW_REF': 'TimberlAndRE-de/Vorrat/.github/workflows/recover-v1.3.0.yml@refs/heads/main',
            'GITHUB_ACTOR': 'TimberlAndRE-de', 'GITHUB_TRIGGERING_ACTOR': 'TimberlAndRE-de',
            'APPROVED_RECOVERY_WORKFLOW_SHA': self.head, 'APPROVED_RELEASE_TAG': 'v1.3.0',
            'APPROVED_RELEASE_SHA': recovery.RELEASE, 'APPROVED_RECOVERY_RUN_ID': str(recovery.RUN),
            'RECOVERY_CONFIRMATION': recovery.CONFIRMATION}
        self.run = {'id': recovery.RUN, 'head_sha': recovery.RELEASE, 'run_attempt': 1, 'event': 'release',
            'path': '.github/workflows/release.yml', 'workflow_id': 446018076, 'status': 'completed',
            'conclusion': 'failure', 'repository': {'full_name': 'TimberlAndRE-de/Vorrat'}}
        self.artifact = {'id': recovery.ARTIFACT, 'name': 'verified-release-image', 'expired': False,
            'digest': recovery.ZIP_DIGEST, 'workflow_run': {'id': recovery.RUN, 'head_sha': recovery.RELEASE}}
        self.jobs = {'total_count': 5, 'jobs': [{'name': name, 'conclusion': 'success'} for name in
            ('approve', 'validate / backend', 'validate / frontend', 'validate / docker')] + [{'name': 'publish', 'conclusion': 'failure'}]}
        self.release = {'tag_name': 'v1.3.0', 'target_commitish': 'main', 'draft': False, 'prerelease': False}
        self.config = json.dumps({'os': 'linux', 'architecture': 'amd64', 'rootfs': {'type': 'layers', 'diff_ids': [sha(b'layer')]},
            'config': {'Labels': {'org.opencontainers.image.' + key: value for key, value in {
                'source': 'https://github.com/TimberlAndRE-de/Vorrat', 'version': '1.3.0',
                'revision': recovery.RELEASE, 'licenses': 'MIT'}.items()}}}).encode()
        self.raw = json.dumps({'schemaVersion': 2, 'mediaType': 'application/vnd.docker.distribution.manifest.v2+json',
            'config': {'mediaType': 'application/vnd.docker.container.image.v1+json', 'digest': sha(self.config)},
            'layers': [{'mediaType': 'application/vnd.docker.image.rootfs.diff.tar.gzip',
                        'digest': sha(gzip.compress(b'layer', mtime=0)), 'size': len(gzip.compress(b'layer', mtime=0))}]}).encode()
        self.state = {'manifests/v1.3.0-amd64': self.raw, 'blobs/' + sha(self.config): self.config}
        self.registry = Mock()
        self.registry.get.side_effect = lambda name: self.state.get(name)
        self.pins = patch.multiple(recovery, CONFIG=sha(self.config), MANIFEST=sha(self.raw))
        self.pins.start()
        self.addCleanup(self.pins.stop)

    def test_exact_owner_approval(self):
        recovery.approval(self.env, self.head, recovery.RELEASE, True)
        for key in self.env:
            with self.subTest(key=key), self.assertRaises(ValueError):
                recovery.approval(self.env | {key: 'wrong'}, self.head, recovery.RELEASE, True)

    def test_protected_original_tag_and_main_required(self):
        with self.assertRaises(ValueError):
            recovery.approval(self.env, self.head, 'c' * 40, True)
        with self.assertRaises(ValueError):
            recovery.approval(self.env, self.head, recovery.RELEASE, False)

    def test_original_successful_validation_and_failed_publish_provenance(self):
        recovery.provenance(self.run, self.artifact, self.jobs, self.release)
        self.jobs['jobs'][0]['conclusion'] = 'failure'
        with self.assertRaises(ValueError):
            recovery.provenance(self.run, self.artifact, self.jobs, self.release)

    def test_missing_expired_or_replaced_artifact_rejected(self):
        for change in ({'expired': True}, {'id': 42}, {'digest': sha(b'other')}, {'name': 'other'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                recovery.provenance(self.run, self.artifact | change, self.jobs, self.release)
        with tempfile.TemporaryDirectory() as directory, self.assertRaises(FileNotFoundError):
            recovery.artifact_check(Path(directory))

    def test_other_run_revision_or_rerun_rejected(self):
        for change in ({'run_attempt': 2}, {'head_sha': 'c' * 40}, {'id': 42}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                recovery.provenance(self.run | change, self.artifact, self.jobs, self.release)

    def test_rebuilt_or_replaced_original_archive_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'verified-image.json').write_text(json.dumps({'config_digest': recovery.CONFIG,
                'platform': 'linux/amd64', 'revision': recovery.RELEASE, 'version': '1.3.0'}))
            (root / 'verified-image.tar').write_bytes(b'rebuilt image is not the original')
            with self.assertRaises(ValueError):
                recovery.artifact_check(root)

    def copy_alias(self, source, destination):
        self.assertEqual(source, recovery.IMAGE + '@' + sha(self.raw))
        tag = destination.rsplit(':', 1)[1]
        self.assertNotIn(tag, ('v1.3.0-amd64',))
        if tag != 'latest':
            self.assertIsNone(self.state.get('manifests/' + tag))
        self.state['manifests/' + tag] = self.raw

    def test_interrupted_publication_after_first_tag_creates_missing_aliases_only(self):
        calls = []
        def copy_image(source, destination):
            calls.append(destination.rsplit(':', 1)[1])
            self.copy_alias(source, destination)
        recovery.recover_aliases(self.registry, self.raw, copy_image)
        self.assertEqual(calls, ['v1.3.0', 'latest'])
        self.assertEqual(self.state['manifests/v1.3.0-amd64'], self.raw)

    def test_matching_existing_aliases_are_never_overwritten(self):
        self.state.update({'manifests/v1.3.0': self.raw, 'manifests/latest': self.raw})
        copy_image = Mock()
        recovery.recover_aliases(self.registry, self.raw, copy_image)
        copy_image.assert_not_called()

    def test_interruption_after_version_alias_is_safely_resumable(self):
        self.state['manifests/v1.3.0'] = self.raw
        calls = []
        recovery.recover_aliases(self.registry, self.raw, lambda source, dest: (calls.append(dest), self.copy_alias(source, dest)))
        self.assertEqual(calls, [recovery.IMAGE + ':latest'])

    def test_mismatching_immutable_alias_aborts_before_writes(self):
        self.state['manifests/v1.3.0'] = b'different manifest'
        copy_image = Mock()
        with self.assertRaises(ValueError):
            recovery.recover_aliases(self.registry, self.raw, copy_image)
        copy_image.assert_not_called()

    def test_base_change_during_recovery_aborts(self):
        self.state['manifests/v1.3.0-amd64'] = b'different'
        with self.assertRaises(ValueError):
            recovery.recover_aliases(self.registry, self.raw, Mock())

    def test_latest_downgrade_and_same_version_mismatch_rejected(self):
        for version in ('1.3.0', '1.3.1', '2.0.0'):
            config = json.dumps({'config': {'Labels': {'org.opencontainers.image.version': version}}}).encode()
            self.state['manifests/latest'] = json.dumps({'config': {'digest': sha(config)}}).encode()
            self.state['blobs/' + sha(config)] = config
            with self.subTest(version=version), self.assertRaises(ValueError):
                recovery.alias_plan(self.registry, self.raw)

    def test_older_latest_can_be_promoted_last(self):
        config = json.dumps({'config': {'Labels': {'org.opencontainers.image.version': '1.2.0'}}}).encode()
        self.state['manifests/latest'] = json.dumps({'config': {'digest': sha(config)}}).encode()
        self.state['blobs/' + sha(config)] = config
        recovery.recover_aliases(self.registry, self.raw, self.copy_alias)
        self.assertEqual(self.state['manifests/latest'], self.raw)

    def test_invalid_latest_digest_rejected(self):
        self.state['manifests/latest'] = json.dumps({'config': {'digest': sha(b'expected')}}).encode()
        self.state['blobs/' + sha(b'expected')] = b'forged'
        with self.assertRaises(ValueError):
            recovery.alias_plan(self.registry, self.raw)

    def test_all_layer_contents_compared_to_original(self):
        compressed = gzip.compress(b'layer', mtime=0)
        def download(digest, path, limit):
            self.assertEqual(digest, sha(compressed))
            path.write_bytes(compressed)
            return len(compressed)
        self.registry.download_layer.side_effect = download
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with tarfile.open(root / 'verified-image.tar', 'w') as archive:
                for name, data in {'manifest.json': json.dumps([{'Config': 'config', 'Layers': ['layer']}]).encode(),
                                   'config': self.config, 'layer': compressed}.items():
                    info = tarfile.TarInfo(name); info.size = len(data); archive.addfile(info, io.BytesIO(data))
            self.assertEqual(recovery.verify_existing(self.registry, root), self.raw)
            def forged(digest, path, limit):
                data = gzip.compress(b'other', mtime=0)
                path.write_bytes(data)
                return len(data)
            self.registry.download_layer.side_effect = forged
            with self.assertRaises((ValueError, TypeError)):
                recovery.verify_existing(self.registry, root)

    def test_workflow_requires_reviewed_main_environment_and_readonly_preflight(self):
        root = Path(__file__).resolve().parents[2]
        text = (root / '.github/workflows/recover-v1.3.0.yml').read_text()
        self.assertIn('workflow_dispatch:', text)
        self.assertIn("github.ref == 'refs/heads/main'", text)
        self.assertIn('environment: ghcr-release', text)
        self.assertIn('needs: verify-original', text)
        self.assertEqual(text.count('packages: write'), 1)
        self.assertIn('packages: read', text)
        self.assertNotIn('build_verified_image', text)
        self.assertNotIn('contents: write', text)


if __name__ == '__main__':
    unittest.main()
