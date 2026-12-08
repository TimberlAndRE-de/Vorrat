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

from release_policy import IMAGE, main as approve_again, version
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

    def download_layer(self, digest, path, limit):
        with open(path, 'wb') as sink:
            return download_blob(f'https://ghcr.io/v2/{NAME}/blobs/{digest}', digest,
                                 authorization='Bearer ' + self.token, sink=sink, limit=limit)

    def put_recovery_alias(self, name, raw, digest):
        # Same-package aliases require only the already-verified manifest bytes;
        # never upload/copy blobs or allow redirected authenticated writes.
        if name not in {'v1.3.0', 'latest'} or len(raw) > MAX_METADATA or 'sha256:' + hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError('Invalid recovery alias request')
        request = urllib.request.Request(f'https://ghcr.io/v2/{NAME}/manifests/{name}', data=raw, method='PUT',
            headers={'Authorization': 'Bearer ' + self.token, 'Content-Type': DOCKER_MANIFEST})
        try:
            with self.client.open(request, timeout=30) as response:
                if response.status != 201 or response.headers.get('Docker-Content-Digest') != digest:
                    raise ValueError('Unexpected alias write result')
                if len(response.read(MAX_METADATA + 1)) > MAX_METADATA:
                    raise ValueError('Alias response too large')
        except Exception:
            raise ValueError('Recovery alias write failed; verify registry state before retrying') from None


def require_absent(registry, tags):
    for tag in tags:
        if registry.get('manifests/' + tag) is not None:
            raise ValueError('Immutable release tag already exists: ' + tag)


def promote(registry, copy, tag, expected):
    """Version aliases and latest all use the SAME registry manifest by digest."""
    raw = registry.get('manifests/' + tag + '-amd64')
    digest = manifest_check(raw, expected['config_digest'])
    for destination in (tag, 'latest'):
        if destination != 'latest':
            require_absent(registry, [destination])
        copy(IMAGE + '@' + digest, IMAGE + ':' + destination)
        actual = registry.get('manifests/' + destination)
        if actual != raw:
            raise ValueError('Tag does not reference the verified manifest')
    return digest


def main():
    approve_again()  # repeat event/main/version/per-commit gate inside write job
    expected = json.loads(Path('verified-image.json').read_text())
    if expected['version'] != version(Path(__file__).resolve().parents[2]):
        raise ValueError('Artifact version differs from the approved release')
    actual = archive_check('verified-image.tar', expected['version'], expected['revision'])
    if actual != expected:
        raise ValueError('Artifact metadata mismatch')
    checksum = Path('verified-image.tar.sha256').read_text().split()[0]
    with open('verified-image.tar', 'rb') as image:
        if hashlib.file_digest(image, 'sha256').hexdigest() != checksum:
            raise ValueError('Verified archive checksum mismatch')
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    if expected['revision'] != commit:
        raise ValueError('Verified image is not this approved commit')
    tag = 'v' + expected['version']
    registry = Registry(os.environ['GITHUB_ACTOR'], os.environ['GHCR_TOKEN'])
    require_absent(registry, [tag + '-amd64', tag])
    latest = registry.get('manifests/latest')
    if latest is not None:
        descriptor = json.loads(latest)['config']['digest']
        raw_config = registry.get('blobs/' + descriptor)
        if 'sha256:' + hashlib.sha256(raw_config).hexdigest() != descriptor:
            raise ValueError('Invalid latest configuration digest')
        old = json.loads(raw_config)['config']['Labels']['org.opencontainers.image.version']
        if tuple(map(int, old.split('.'))) >= tuple(map(int, expected['version'].split('.'))):
            raise ValueError('Refusing latest downgrade or repeat release')
    with tempfile.TemporaryDirectory() as directory:
        authfile = str(Path(directory) / 'auth.json')
        registry_transport(['skopeo', 'login', '--authfile', authfile, '--username', os.environ['GITHUB_ACTOR'],
                            '--password-stdin', 'ghcr.io'], input=os.environ['GHCR_TOKEN'].encode())

        def copy(source, destination):
            registry_transport(['skopeo', 'copy', '--authfile', authfile, '--preserve-digests',
                                'docker://' + source, 'docker://' + destination])

        require_absent(registry, [tag + '-amd64', tag])
        registry_transport(['skopeo', 'copy', '--authfile', authfile, '--format', 'v2s2',
                            '--dest-compress-format', 'gzip', 'docker-archive:verified-image.tar',
                            'docker://' + IMAGE + ':' + tag + '-amd64'])
        raw = registry.get('manifests/' + tag + '-amd64')
        manifest_check(raw, expected['config_digest'])
        config_raw = registry.get('blobs/' + expected['config_digest'])
        if 'sha256:' + hashlib.sha256(config_raw).hexdigest() != expected['config_digest']:
            raise ValueError('Published config differs from verified archive')
        config_check(json.loads(config_raw), expected['version'], commit)
        digest = promote(registry, copy, tag, expected)
    record = expected | {'image': IMAGE, 'manifest_digest': digest,
                         'tags': [tag + '-amd64', tag, 'latest'], 'archive_sha256': checksum}
    Path('published-digests.json').write_text(json.dumps(record, indent=2) + '\n')
    with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as summary:
        summary.write(f"Published {IMAGE}@{digest}\n\n```json\n{json.dumps(record, indent=2)}\n```\n")


if __name__ == '__main__':
    main()
