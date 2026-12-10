import copy
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'backend/scripts'))
from release_policy import evaluate, plan, stable, REPOSITORY
from publish_verified_image import publish, latest_state, Registry, verified_artifact
from verify_release_image import DOCKER_MANIFEST, DOCKER_CONFIG, GZIP_LAYER

SHA = 'a' * 40
ROOT = Path(__file__).resolve().parents[2]


def sha(data):
    return 'sha256:' + hashlib.sha256(data).hexdigest()


def fixture(version='1.3.1'):
    config = json.dumps({'os': 'linux', 'architecture': 'amd64',
        'rootfs': {'type': 'layers', 'diff_ids': [sha(b'layer')]},
        'config': {'Labels': {'org.opencontainers.image.' + key: value for key, value in {
            'version': version, 'revision': SHA, 'source': 'https://github.com/TimberlAndRE-de/Vorrat',
            'licenses': 'MIT'}.items()}}}).encode()
    manifest = json.dumps({'schemaVersion': 2, 'mediaType': DOCKER_MANIFEST,
        'config': {'mediaType': DOCKER_CONFIG, 'digest': sha(config)},
        'layers': [{'mediaType': GZIP_LAYER, 'digest': sha(b'compressed layer')}]}).encode()
    return config, manifest


class MainPolicyTests(unittest.TestCase):
    def setUp(self):
        self.event = {'repository': {'full_name': REPOSITORY}, 'ref': 'refs/heads/main',
                      'after': SHA, 'before': 'b' * 40, 'deleted': False, 'forced': False}
        self.env = {'GITHUB_EVENT_NAME': 'push', 'GITHUB_REF': 'refs/heads/main',
                    'GITHUB_REPOSITORY': REPOSITORY, 'GITHUB_SHA': SHA}

    def decision(self, **changes):
        return plan(changes.get('event', self.event), changes.get('env', self.env),
                    changes.get('version', '1.3.1'), changes.get('previous', '1.3.0'),
                    changes.get('commit', SHA), changes.get('on_main', True))

    def test_new_stable_main_version_publishes_without_approval_variables_or_git_tag(self):
        self.assertEqual(self.decision()['publish'], 'true')

    def test_pr_develop_manual_release_tag_and_foreign_events_never_publish(self):
        for event, ref in [('pull_request', 'refs/pull/42/merge'), ('pull_request_target', 'refs/heads/main'),
                           ('push', 'refs/heads/develop'), ('push', 'refs/tags/v1.3.1'),
                           ('workflow_dispatch', 'refs/heads/main'), ('release', 'refs/tags/v1.3.1'),
                           ('workflow_run', 'refs/heads/main')]:
            with self.subTest(event=event, ref=ref):
                self.assertEqual(self.decision(env=self.env | {'GITHUB_EVENT_NAME': event, 'GITHUB_REF': ref})['publish'], 'false')

    def test_unchanged_application_version_including_documentation_merge_skips_publication(self):
        self.assertEqual(self.decision(version='1.3.0')['publish'], 'false')

    def test_invalid_stable_versions_and_downgrade_rejected(self):
        for value in ('1.03.1', 'v1.3.1', '1.3.1-rc.1', '1.3.1+build', '1.3', '1.3.0\n', '1.2.9'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.decision(version=value)

    def test_v130_can_never_be_republished(self):
        with self.assertRaises(ValueError):
            self.decision(previous='1.2.0', version='1.3.0')

    def test_wrong_repository_checkout_or_forced_history_rejected(self):
        for changes in ({'env': self.env | {'GITHUB_REPOSITORY': 'evil/Vorrat'}},
                        {'env': self.env | {'GITHUB_SHA': 'c' * 40}}, {'on_main': False},
                        {'event': self.event | {'after': 'c' * 40}},
                        {'event': self.event | {'forced': True}}, {'event': self.event | {'deleted': True}},
                        {'event': self.event | {'ref': 'refs/heads/develop'}}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.decision(**changes)

    def test_actual_git_before_commit_version_is_used_and_missing_history_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def git(*args):
                return subprocess.check_output(['git', *args], cwd=root, text=True).strip()
            git('init', '-q'); git('config', 'user.email', 'synthetic@example.invalid'); git('config', 'user.name', 'Fixture')
            def commit(version):
                files = {'backend/pyproject.toml': '[project]\nversion="' + version + '"\n',
                         'backend/uv.lock': '[[package]]\nname="vorrat-backend"\nversion="' + version + '"\n',
                         'backend/app/__init__.py': '__version__ = "' + version + '"\n',
                         'frontend/pubspec.yaml': 'version: ' + version + '\n',
                         'vorrat/Dockerfile': 'ARG APP_VERSION=' + version + '\n'}
                for name, data in files.items():
                    path = root / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_text(data)
                git('add', '.'); git('commit', '-qm', 'Fixture ' + version)
                return git('rev-parse', 'HEAD')
            before, after = commit('1.3.0'), commit('1.3.1')
            git('update-ref', 'refs/remotes/origin/main', after)
            event_path = root / 'event.json'
            env = self.env | {'GITHUB_EVENT_PATH': str(event_path), 'GITHUB_SHA': after}
            event_path.write_text(json.dumps(self.event | {'before': before, 'after': after}))
            self.assertEqual(evaluate(root, env)['publish'], 'true')
            for missing in ('0' * 40, '', '--help', 'c' * 40):
                event_path.write_text(json.dumps(self.event | {'before': missing, 'after': after}))
                with self.subTest(missing=missing), self.assertRaises((ValueError, subprocess.CalledProcessError)):
                    evaluate(root, env)

    def test_workflow_requires_all_successful_checks_with_write_permission_only_in_publish(self):
        workflow = (ROOT / '.github/workflows/ci.yml').read_text()
        validation, publication = workflow.split('\n  publish:\n')
        self.assertIn('needs: [backend, frontend, docker]', publication)
        condition = next(line for line in publication.splitlines() if line.strip().startswith('if:'))
        for required in ("github.event_name == 'push'", "github.ref == 'refs/heads/main'", "needs.backend.outputs.publish == 'true'"):
            self.assertIn(required, condition)
        self.assertNotIn('always()', condition)  # GitHub's implicit success() enforces all needs.
        self.assertNotIn('packages: write', validation)
        self.assertEqual(workflow.count('packages: write'), 1)
        self.assertNotIn('environment:', publication)
        self.assertNotIn('APPROVED_', workflow)
        self.assertNotIn('docker build', publication)
        self.assertEqual(publication.count('actions/download-artifact@'), 1)
        self.assertIn('concurrency:', publication)
        self.assertIn('cancel-in-progress: false', publication)
        self.assertIn('workflow_dispatch:\n', validation)
        self.assertIn("branches: [develop, main, 'feature/**', 'fix/v2.0.0-audit-*']", validation)
        self.assertNotIn('inputs.publish', workflow)  # Dispatch is always build-only.
        self.assertFalse((ROOT / '.github/workflows/release.yml').exists())
        self.assertFalse((ROOT / '.github/workflows/recover-v1.3.0.yml').exists())
        for check in ('external_recovery_test.py', 'proxy_smoke_test.py', 'registry_smoke_test.py', 'smoke_test.sh',
                      'runtime_fixture check', 'check_image_deps.py', 'CRITICAL,HIGH', '--fatal-infos --fatal-warnings',
                      'check_arb_completeness.py', 'uv lock --check'):
            self.assertIn(check, validation)


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.config, self.raw = fixture()
        self.expected = {'version': '1.3.1', 'revision': SHA, 'config_digest': sha(self.config), 'platform': 'linux/amd64'}
        self.state = {'blobs/' + sha(self.config): self.config}
        self.registry = Mock()
        self.registry.get.side_effect = lambda path: self.state.get(path)
        self.writes, self.receipts = [], []
        def put(name, raw, digest):
            self.assertEqual(sha(raw), digest)
            if name != 'latest':
                self.assertNotIn('manifests/' + name, self.state)
            self.state['manifests/' + name] = raw
            self.writes.append(name)
        self.registry.put_alias.side_effect = put

    def upload(self, tag):
        self.state['manifests/' + tag] = self.raw
        self.writes.append(tag)
        return sha(self.raw)

    def run_publication(self, upload=None):
        return publish(self.registry, upload or self.upload, self.expected, self.receipts.append)

    def test_success_same_raw_manifest_for_all_tags_latest_last_and_compact_receipt(self):
        receipt = self.run_publication()
        self.assertEqual(self.writes, ['v1.3.1-amd64', 'v1.3.1', 'latest'])
        self.assertEqual({self.state['manifests/' + t] for t in self.writes}, {self.raw})
        self.assertEqual(receipt['manifest_digest'], sha(self.raw))
        self.assertEqual(receipt['status'], 'complete')
        self.assertEqual(receipt['revision'], SHA)

    def test_existing_or_partial_versioned_tags_never_written_even_if_matching(self):
        for tags in (['v1.3.1-amd64'], ['v1.3.1'], ['v1.3.1-amd64', 'v1.3.1']):
            for raw in (self.raw, b'conflicting'):
                with self.subTest(tags=tags, matching=raw == self.raw):
                    self.state = {'manifests/' + tag: raw for tag in tags}
                    upload = Mock()
                    with self.assertRaises(ValueError):
                        self.run_publication(upload)
                    upload.assert_not_called()
                    self.registry.put_alias.assert_not_called()

    def test_registry_failures_never_treated_as_missing(self):
        for cause in (TimeoutError(), urllib.error.URLError('network'),
                      *[urllib.error.HTTPError('https://ghcr.io/', n, 'error', {}, io.BytesIO()) for n in (401, 403, 429, 500)]):
            with self.subTest(cause=type(cause).__name__):
                self.registry.get.side_effect = cause
                upload = Mock()
                with self.assertRaises(ValueError):
                    self.run_publication(upload)
                upload.assert_not_called()

    def test_interruption_after_first_version_tag_does_not_promote_and_retry_fails_closed(self):
        def interrupted(tag):
            self.upload(tag)
            raise TimeoutError('signed-query-never-log')
        with self.assertRaises(ValueError) as error:
            self.run_publication(interrupted)
        self.assertNotIn('signed-query', str(error.exception))
        self.assertEqual(self.writes, ['v1.3.1-amd64'])
        self.assertEqual(self.receipts[-1]['phase'], 'versioned upload')
        retry = Mock()
        with self.assertRaises(ValueError):
            self.run_publication(retry)
        retry.assert_not_called()

    def test_version_alias_failure_preserves_previous_latest(self):
        self.registry.put_alias.side_effect = TimeoutError()
        with self.assertRaises(ValueError):
            self.run_publication()
        self.assertNotIn('manifests/latest', self.state)

    def test_upload_digest_or_config_mismatch_blocks_aliases(self):
        def wrong_digest(tag):
            self.upload(tag)
            return sha(b'wrong')
        with self.assertRaises(ValueError):
            self.run_publication(wrong_digest)
        self.registry.put_alias.assert_not_called()
        self.state = {'blobs/' + sha(self.config): b'wrong config'}
        with self.assertRaises(ValueError):
            self.run_publication()
        self.registry.put_alias.assert_not_called()

    def test_latest_repeat_and_downgrade_rejected_before_upload(self):
        for version in ('1.3.1', '1.3.2', '1.10.0', '2.0.0', '1.03.0', 'invalid'):
            config, raw = fixture(version)
            self.state.update({'manifests/latest': raw, 'blobs/' + sha(config): config})
            upload = Mock()
            with self.subTest(version=version), self.assertRaises(ValueError):
                self.run_publication(upload)
            upload.assert_not_called()

    def test_older_latest_can_advance(self):
        config, raw = fixture('1.3.0')
        self.state.update({'manifests/latest': raw, 'blobs/' + sha(config): config})
        self.run_publication()
        self.assertEqual(self.state['manifests/latest'], self.raw)

    def test_concurrent_external_latest_change_prevents_promotion(self):
        def upload(tag):
            result = self.upload(tag)
            config, raw = fixture('1.3.0')
            self.state.update({'manifests/latest': raw, 'blobs/' + sha(config): config})
            return result
        with self.assertRaises(ValueError):
            self.run_publication(upload)
        self.assertNotIn('latest', self.writes)

    def test_historical_v130_rejected_before_network(self):
        with self.assertRaises(ValueError):
            publish(self.registry, Mock(), self.expected | {'version': '1.3.0'}, Mock())
        self.registry.get.assert_not_called()

    def test_alias_writer_rejects_historical_tags_and_bad_digest(self):
        registry = Registry.__new__(Registry)
        registry.client, registry.token = Mock(), 'synthetic'
        for name, digest in [('v1.3.0', sha(self.raw)), ('v1.3.0-amd64', sha(self.raw)),
                             ('v1.3.1-amd64', sha(self.raw)), ('v1.3.1', sha(b'wrong'))]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                registry.put_alias(name, self.raw, digest)
        registry.client.open.assert_not_called()

    def test_artifact_wrong_revision_or_checksum_rejected_before_registry_authentication(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'verified-image.json').write_text(json.dumps(self.expected))
            decision = {'version': '1.3.1', 'commit': 'b' * 40}
            with self.assertRaises(ValueError):
                verified_artifact(root, decision)
            (root / 'verified-image.tar').write_bytes(b'tampered')
            (root / 'verified-image.tar.sha256').write_text('0' * 64)
            with patch('publish_verified_image.archive_check', return_value=self.expected), self.assertRaises(ValueError):
                verified_artifact(root, decision | {'commit': SHA})

    def test_latest_config_digest_and_identity_are_validated_before_any_upload(self):
        for field, value in (('os', 'windows'), ('architecture', 'arm64'), ('source', 'https://evil.invalid'),
                             ('revision', 'invalid'), ('licenses', 'wrong')):
            config = json.loads(fixture('1.3.0')[0])
            if field in ('os', 'architecture'):
                config[field] = value
            else:
                config['config']['Labels']['org.opencontainers.image.' + field] = value
            raw_config = json.dumps(config).encode()
            manifest = json.loads(self.raw)
            manifest['config']['digest'] = sha(raw_config)
            self.state = {'manifests/latest': json.dumps(manifest).encode(), 'blobs/' + sha(raw_config): raw_config}
            upload = Mock()
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.run_publication(upload)
            upload.assert_not_called()
        self.state['blobs/' + sha(raw_config)] = b'forged config'
        with self.assertRaises(ValueError):
            self.run_publication(upload)
        upload.assert_not_called()


if __name__ == '__main__':
    unittest.main()
