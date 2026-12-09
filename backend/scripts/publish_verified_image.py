"""Publish an approved tested Docker archive; never build or overwrite versions."""
import base64
import hashlib
import json
import os
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from release_policy import IMAGE, evaluate, stable
from verify_release_image import DOCKER_MANIFEST, archive_check, config_check, manifest_check
from registry_blobs import download_blob, MAX_METADATA

NAME = 'timberlandre-de/vorrat'


def registry_transport(command, *, input=None):
    # Skopeo failures can include signed CDN URLs: never forward its diagnostics.
    try:
        result = subprocess.run(command, input=input, capture_output=True, timeout=600)
        if result.returncode:
            raise RuntimeError('Registry transport failed')
    except Exception:
        raise RuntimeError('Registry transport failed; no diagnostic URLs logged') from None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('Registry credential redirect rejected')


class Registry:
    def __init__(self, actor, password, *, write=True):
        self.client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        basic = base64.b64encode(f'{actor}:{password}'.encode()).decode()
        request = urllib.request.Request(
            f'https://ghcr.io/token?service=ghcr.io&scope=repository:{NAME}:' + ('pull,push' if write else 'pull'),
            headers={'Authorization': 'Basic ' + basic})
        with self.client.open(request, timeout=30) as response:
            raw = response.read(MAX_METADATA + 1)
            if len(raw) > MAX_METADATA:
                raise ValueError('Authentication metadata too large')
            self.token = json.loads(raw)['token']

    def get(self, suffix):
        if suffix.startswith('blobs/'):
            digest = suffix[6:]
            return download_blob(f'https://ghcr.io/v2/{NAME}/blobs/{digest}', digest,
                                 authorization='Bearer ' + self.token)
        if not re.fullmatch(r'manifests/(?:[A-Za-z0-9_.-]+|sha256:[a-f0-9]{64})', suffix):
            raise ValueError('Unexpected registry operation')
        request = urllib.request.Request(f'https://ghcr.io/v2/{NAME}/{suffix}', headers={
            'Authorization': 'Bearer ' + self.token, 'Accept': DOCKER_MANIFEST})
        try:
            with self.client.open(request, timeout=30) as response:
                raw = response.read(2 * 1024 * 1024 + 1)
                if len(raw) > 2 * 1024 * 1024:
                    raise ValueError('Registry metadata too large')
                return raw
        except urllib.error.HTTPError as error:
            # Permission, transport and malformed responses are NOT absence.
            if error.code == 404:
                raw = error.read(MAX_METADATA + 1)
                if len(raw) > MAX_METADATA:
                    raise ValueError('Registry metadata too large') from None
                errors = json.loads(raw).get('errors', [])
                if errors and all(e.get('code') in {'MANIFEST_UNKNOWN', 'NAME_UNKNOWN'} for e in errors):
                    return None
            raise RuntimeError('Registry read failed; refusing publication') from None

    def put_alias(self, name, raw, digest):
        # Same-package aliases require only the already-verified manifest bytes;
        # never upload/copy blobs or allow redirected authenticated writes.
        allowed = name == 'latest' or (name.startswith('v') and stable(name[1:]) > (1, 3, 0))
        if not allowed or len(raw) > MAX_METADATA or 'sha256:' + hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError('Invalid publication alias request')
        request = urllib.request.Request(f'https://ghcr.io/v2/{NAME}/manifests/{name}', data=raw, method='PUT',
            headers={'Authorization': 'Bearer ' + self.token, 'Content-Type': DOCKER_MANIFEST})
        try:
            with self.client.open(request, timeout=30) as response:
                if response.status != 201 or response.headers.get('Docker-Content-Digest') != digest:
                    raise ValueError('Unexpected alias write result')
                if len(response.read(MAX_METADATA + 1)) > MAX_METADATA:
                    raise ValueError('Alias response too large')
        except Exception:
            raise ValueError('Alias write failed; verify registry state before retrying') from None


def require_absent(registry, tags):
    for tag in tags:
        if registry.get('manifests/' + tag) is not None:
            raise ValueError('Immutable release tag already exists: ' + tag)


def latest_state(registry, new_version):
    raw = registry.get('manifests/latest')
    if raw is not None:
        descriptor = json.loads(raw)['config']['digest']
        manifest_check(raw, descriptor)
        config_raw = registry.get('blobs/' + descriptor)
        if 'sha256:' + hashlib.sha256(config_raw).hexdigest() != descriptor:
            raise ValueError('Invalid latest configuration digest')
        config = json.loads(config_raw)
        labels = config['config']['Labels']
        old = labels['org.opencontainers.image.version']
        revision = labels['org.opencontainers.image.revision']
        if not re.fullmatch(r'[a-f0-9]{40}', revision):
            raise ValueError('Invalid latest source revision')
        config_check(config, old, revision)
        if stable(old) >= stable(new_version):
            raise ValueError('Refusing latest downgrade or repeat release')
    return raw


def publish(registry, upload, expected, checkpoint):
    """One verified upload and two identical manifest PUTs. Never resume partial tags."""
    if stable(expected['version']) <= (1, 3, 0):
        raise ValueError('Historical versions through v1.3.0 are immutable')
    tag = 'v' + expected['version']
    tags = [tag + '-amd64', tag, 'latest']
    record = expected | {'image': IMAGE, 'tags': tags, 'status': 'preflight'}
    phase = 'preflight'
    try:
        require_absent(registry, tags[:2])
        previous = latest_state(registry, expected['version'])
        checkpoint(record)
        phase = 'versioned upload'
        require_absent(registry, tags[:2])
        uploaded_digest = upload(tags[0])
        raw = registry.get('manifests/' + tags[0])
        digest = manifest_check(raw, expected['config_digest'])
        if digest != uploaded_digest:
            raise ValueError('Uploaded manifest digest differs from registry')
        config_raw = registry.get('blobs/' + expected['config_digest'])
        if 'sha256:' + hashlib.sha256(config_raw).hexdigest() != expected['config_digest']:
            raise ValueError('Published configuration digest mismatch')
        config_check(json.loads(config_raw), expected['version'], expected['revision'])
        record['manifest_digest'] = digest
        phase = 'version alias'
        checkpoint(record | {'status': phase})
        require_absent(registry, [tag])
        if registry.get('manifests/' + tags[0]) != raw:
            raise ValueError('Versioned manifest changed during publication')
        registry.put_alias(tag, raw, digest)
        if any(registry.get('manifests/' + name) != raw for name in tags[:2]):
            raise ValueError('Versioned aliases disagree')
        phase = 'latest promotion'
        checkpoint(record | {'status': phase})
        if latest_state(registry, expected['version']) != previous:
            raise ValueError('Latest changed outside the serialized publisher')
        registry.put_alias('latest', raw, digest)
        if any(registry.get('manifests/' + name) != raw for name in tags):
            raise ValueError('Published aliases disagree')
        record['status'] = 'complete'
        checkpoint(record)
        return record
    except Exception:
        checkpoint(record | {'status': 'failed', 'phase': phase})
        raise ValueError('Publication failed at ' + phase + '; inspect registry state before retrying; existing version tags must not be overwritten') from None


def verified_artifact(directory, decision):
    expected = json.loads((directory / 'verified-image.json').read_text())
    if expected['version'] != decision['version'] or expected['revision'] != decision['commit']:
        raise ValueError('Artifact differs from this validated main push')
    if archive_check(directory / 'verified-image.tar', expected['version'], expected['revision']) != expected:
        raise ValueError('Artifact metadata mismatch')
    checksum = (directory / 'verified-image.tar.sha256').read_text().split()[0]
    with (directory / 'verified-image.tar').open('rb') as image:
        if not re.fullmatch(r'[a-f0-9]{64}', checksum) or hashlib.file_digest(image, 'sha256').hexdigest() != checksum:
            raise ValueError('Verified archive checksum mismatch')
    return expected, checksum


def main():
    root = Path(__file__).resolve().parents[2]
    decision = evaluate(root)  # Repeat the main push/source/version policy in the write job.
    if decision['publish'] != 'true':
        raise ValueError('Build-only event; publication forbidden')
    expected, checksum = verified_artifact(Path('.'), decision)
    registry = Registry(os.environ['GITHUB_ACTOR'], os.environ['GHCR_TOKEN'])
    def checkpoint(record):
        path = Path('published-digests.json')
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(record | {'archive_sha256': checksum}, indent=2) + '\n')
        temporary.replace(path)
    with tempfile.TemporaryDirectory() as directory:
        authfile = str(Path(directory) / 'auth.json')
        digestfile = str(Path(directory) / 'manifest-digest')
        # Authentication is read-only. No uploads until complete registry preflight.
        registry_transport(['skopeo', 'login', '--authfile', authfile, '--username', os.environ['GITHUB_ACTOR'],
                            '--password-stdin', 'ghcr.io'], input=os.environ['GHCR_TOKEN'].encode())
        def upload(tag):
            registry_transport(['skopeo', 'copy', '--authfile', authfile, '--format', 'v2s2',
                                '--dest-compress-format', 'gzip', '--digestfile', digestfile,
                                'docker-archive:verified-image.tar', 'docker://' + IMAGE + ':' + tag])
            return Path(digestfile).read_text().strip()
        record = publish(registry, upload, expected, checkpoint)
    with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as summary:
        summary.write(f"Published {IMAGE}@{record['manifest_digest']}\n\n```json\n{json.dumps(record, indent=2)}\n```\n")


if __name__ == '__main__':
    main()
