"""Publish an approved tested Docker archive; never build or overwrite versions."""
import base64
import hashlib
import json
import os
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

from release_policy import IMAGE, main as approve_again, version
from verify_release_image import DOCKER_MANIFEST, archive_check, config_check, manifest_check

NAME = 'timberlandre-de/vorrat'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('Registry credential redirect rejected')


class Registry:
    def __init__(self, actor, password):
        self.client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        basic = base64.b64encode(f'{actor}:{password}'.encode()).decode()
        request = urllib.request.Request(
            f'https://ghcr.io/token?service=ghcr.io&scope=repository:{NAME}:pull,push',
            headers={'Authorization': 'Basic ' + basic})
        with self.client.open(request, timeout=30) as response:
            self.token = json.load(response)['token']

    def get(self, suffix):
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
                errors = json.loads(error.read()).get('errors', [])
                if errors and all(e.get('code') in {'MANIFEST_UNKNOWN', 'NAME_UNKNOWN'} for e in errors):
                    return None
            raise RuntimeError('Registry read failed; refusing publication') from None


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
        subprocess.run(['skopeo', 'login', '--authfile', authfile, '--username', os.environ['GITHUB_ACTOR'],
                        '--password-stdin', 'ghcr.io'], input=os.environ['GHCR_TOKEN'].encode(), check=True,
                       stdout=subprocess.DEVNULL)

        def copy(source, destination):
            subprocess.run(['skopeo', 'copy', '--authfile', authfile, '--preserve-digests',
                            'docker://' + source, 'docker://' + destination], check=True)

        require_absent(registry, [tag + '-amd64', tag])
        subprocess.run(['skopeo', 'copy', '--authfile', authfile, '--format', 'v2s2',
                        '--dest-compress-format', 'gzip', 'docker-archive:verified-image.tar',
                        'docker://' + IMAGE + ':' + tag + '-amd64'], check=True)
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
