import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
import urllib.error
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend/scripts'))
from release_policy import plan, stable, version, REPOSITORY
from verify_release_image import config_check, archive_check, manifest_check, DOCKER_MANIFEST, DOCKER_CONFIG, GZIP_LAYER
from publish_verified_image import Registry, require_absent, publish, latest_state, verified_artifact, NoRedirect
from check_production_compose import check as compose_check

SHA = 'a' * 40
CONFIG = 'sha256:' + 'b' * 64


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.event = {'repository': {'full_name': REPOSITORY}, 'ref': 'refs/heads/main',
                      'after': SHA, 'before': 'd' * 40, 'deleted': False, 'forced': False}
        self.env = {'GITHUB_EVENT_NAME': 'push', 'GITHUB_REPOSITORY': REPOSITORY,
                    'GITHUB_REF': 'refs/heads/main', 'GITHUB_SHA': SHA}
        self.config = {'os': 'linux', 'architecture': 'amd64', 'rootfs': {'type': 'layers', 'diff_ids': [CONFIG]},
                       'config': {'Labels': {'org.opencontainers.image.' + key: value for key, value in {
                           'version': '1.3.0', 'revision': SHA, 'source': 'https://github.com/TimberlAndRE-de/Vorrat', 'licenses': 'MIT'}.items()}}}
        self.manifest = {'schemaVersion': 2, 'mediaType': DOCKER_MANIFEST, 'config': {'mediaType': DOCKER_CONFIG, 'digest': CONFIG},
                         'layers': [{'mediaType': GZIP_LAYER, 'digest': 'sha256:' + 'c' * 64}]}

    def test_all_repository_versions_still_match(self):
        self.assertRegex(version(Path(__file__).resolve().parents[2]), r'^\d+\.\d+\.\d+$')

    def test_docker_default_cannot_drift_from_application_version(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ('backend/app', 'frontend', 'vorrat'):
                (root / name).mkdir(parents=True)
            (root / 'backend/pyproject.toml').write_text('[project]\nversion="1.3.0"\n')
            (root / 'backend/uv.lock').write_text('[[package]]\nname="vorrat-backend"\nversion="1.3.0"\n')
            (root / 'backend/app/__init__.py').write_text('__version__ = "1.3.0"\n')
            (root / 'frontend/pubspec.yaml').write_text('version: 1.3.0\n')
            (root / 'vorrat/Dockerfile').write_text('ARG APP_VERSION=1.3.0\n')
            self.assertEqual(version(root), '1.3.0')
            (root / 'vorrat/Dockerfile').write_text('ARG APP_VERSION=1.2.0\n')
            with self.assertRaises(ValueError):
                version(root)

    def test_wrong_platform_denied(self):
        for change in ({'os': 'windows'}, {'architecture': 'arm64'}):
            with self.subTest(change=change), self.assertRaises(AssertionError):
                config_check(self.config | change, '1.3.0', SHA)

    def test_all_metadata_required(self):
        for key in ('version', 'revision', 'source', 'licenses'):
            config = copy.deepcopy(self.config)
            config['config']['Labels']['org.opencontainers.image.' + key] = 'wrong'
            with self.subTest(key=key), self.assertRaises(AssertionError):
                config_check(config, '1.3.0', SHA)

    def test_schema2_and_gzip_required(self):
        for media in ('application/vnd.oci.image.manifest.v1+json', 'application/vnd.docker.distribution.manifest.list.v2+json'):
            with self.subTest(media=media), self.assertRaises(AssertionError):
                manifest_check(json.dumps(self.manifest | {'mediaType': media}).encode(), CONFIG)
        for media in ('application/vnd.oci.image.layer.v1.tar+zstd', 'application/vnd.oci.image.layer.v1.tar+gzip'):
            manifest = copy.deepcopy(self.manifest)
            manifest['layers'][0]['mediaType'] = media
            with self.subTest(media=media), self.assertRaises(AssertionError):
                manifest_check(json.dumps(manifest).encode(), CONFIG)

    def test_wrong_config_digest_denied(self):
        with self.assertRaises(AssertionError):
            manifest_check(json.dumps(self.manifest).encode(), 'sha256:' + 'd' * 64)

    def test_foreign_layer_denied(self):
        self.manifest['layers'][0]['urls'] = ['https://external.invalid/layer']
        with self.assertRaises(AssertionError):
            manifest_check(json.dumps(self.manifest).encode(), CONFIG)

    def test_archive_single_platform_and_config_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'image.tar'
            raw = json.dumps(self.config).encode()
            with tarfile.open(path, 'w') as archive:
                for name, data in {'manifest.json': json.dumps([{'Config': 'config.json', 'Layers': ['layer.tar']}]).encode(), 'config.json': raw, 'layer.tar': b'test layer'}.items():
                    info = tarfile.TarInfo(name)
                    info.size = len(data)
                    archive.addfile(info, io.BytesIO(data))
            self.assertEqual(archive_check(path, '1.3.0', SHA)['config_digest'], 'sha256:' + hashlib.sha256(raw).hexdigest())

    def test_immutable_tags_rejected(self):
        registry = Mock()
        registry.get.return_value = b'exists'
        with self.assertRaises(ValueError):
            require_absent(registry, ['v1.3.0'])

    def test_registry_only_explicit_not_found_is_absence(self):
        registry = Registry.__new__(Registry)
        registry.token = 'synthetic'
        registry.client = Mock()
        for status in (401, 403, 429, 500):
            registry.client.open.side_effect = urllib.error.HTTPError('https://ghcr.io/', status, 'failure', {}, io.BytesIO(b'{}'))
            with self.subTest(status=status), self.assertRaises(RuntimeError):
                registry.get('manifests/v1.3.0')
        registry.client.open.side_effect = urllib.error.HTTPError('https://ghcr.io/', 404, 'missing', {}, io.BytesIO(b'{"errors":[{"code":"MANIFEST_UNKNOWN"}]}'))
        self.assertIsNone(registry.get('manifests/v1.3.0'))

    def test_credential_redirect_rejected(self):
        with self.assertRaises(ValueError):
            NoRedirect().redirect_request(None, None, None, None, None, 'https://evil.invalid')

    def compose(self):
        return {'volumes': {'existing-data': {'external': True, 'name': 'verified-source'}}, 'services': {'vorrat': {
            'image': 'ghcr.io/timberlandre-de/vorrat@sha256:' + 'a' * 64, 'restart': 'no',
            'volumes': [{'source': 'existing-data', 'target': '/data'}],
            'ports': [{'target': 8099, 'published': '8099', 'host_ip': '127.0.0.1'}],
            'environment': {'AUTH_COOKIE_SECURE': 'true', 'DATABASE_URL': 'sqlite:////data/vorrat.db',
                'AUTH_DATABASE_URL': 'sqlite:////data/auth.db', 'UPLOADS_DIR': '/data/uploads',
                'TRUSTED_HOSTS': '["inventory.example.com","127.0.0.1"]',
                'PUBLIC_ORIGIN': 'https://inventory.example.com', 'TRUSTED_PROXY_IPS': '["192.0.2.1/32"]'},
            'healthcheck': {'test': ['CMD', 'python', 'http://127.0.0.1:8099/api/health'], 'retries': 3}}}}

    def test_explicit_external_volume_and_digest_configuration(self):
        compose_check(self.compose())

    def test_implicit_volume_creation_rejected(self):
        config = self.compose()
        config['volumes']['existing-data']['external'] = False
        with self.assertRaises(AssertionError):
            compose_check(config)

    def test_floating_image_and_local_build_rejected(self):
        for change in ({'image': 'ghcr.io/timberlandre-de/vorrat:latest'}, {'build': '.'}):
            config = self.compose()
            config['services']['vorrat'].update(change)
            with self.subTest(change=change), self.assertRaises(AssertionError):
                compose_check(config)

    def test_proxy_wildcard_and_insecure_cookie_rejected(self):
        for change in ({'TRUSTED_PROXY_IPS': '["0.0.0.0/0"]'}, {'AUTH_COOKIE_SECURE': 'false'}, {'TRUSTED_HOSTS': '["*"]'}):
            config = self.compose()
            config['services']['vorrat']['environment'].update(change)
            with self.subTest(change=change), self.assertRaises(AssertionError):
                compose_check(config)

    def test_broad_port_or_restart_policy_rejected(self):
        config = self.compose()
        config['services']['vorrat']['restart'] = 'always'
        with self.assertRaises(AssertionError):
            compose_check(config)
        config = self.compose()
        config['services']['vorrat']['ports'][0]['host_ip'] = '0.0.0.0'
        with self.assertRaises(AssertionError):
            compose_check(config)


if __name__ == '__main__':
    unittest.main()
