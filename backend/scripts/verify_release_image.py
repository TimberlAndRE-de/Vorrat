"""Inspect the exact build archive and Docker v2 schema2 registry manifests."""
import hashlib
import json
import re
import sys
import tarfile

DOCKER_MANIFEST = 'application/vnd.docker.distribution.manifest.v2+json'
DOCKER_CONFIG = 'application/vnd.docker.container.image.v1+json'
GZIP_LAYER = 'application/vnd.docker.image.rootfs.diff.tar.gzip'


def config_check(config, version, revision):
    assert config['os'] == 'linux' and config['architecture'] == 'amd64', 'Expected linux/amd64'
    labels = config['config']['Labels']
    for key, value in {
        'source': 'https://github.com/TimberlAndRE-de/Vorrat',
        'version': version, 'revision': revision, 'licenses': 'MIT',
    }.items():
        assert labels['org.opencontainers.image.' + key] == value, 'Invalid OCI label: ' + key
    assert config['rootfs']['type'] == 'layers'


def archive_check(path, version, revision):
    with tarfile.open(path) as archive:
        manifest = json.load(archive.extractfile('manifest.json'))
        assert len(manifest) == 1, 'Expected exactly one platform/image'
        item = manifest[0]
        raw = archive.extractfile(item['Config']).read()
        config = json.loads(raw)
        config_check(config, version, revision)
        assert item['Layers'] and len(item['Layers']) == len(config['rootfs']['diff_ids'])
        # A Docker archive must contain every referenced layer, not remote URLs.
        for layer in item['Layers']:
            assert archive.getmember(layer).isfile()
        return {'config_digest': 'sha256:' + hashlib.sha256(raw).hexdigest(),
                'version': version, 'revision': revision, 'platform': 'linux/amd64'}


def manifest_check(raw, expected_config):
    manifest = json.loads(raw)
    assert manifest.get('schemaVersion') == 2 and manifest.get('mediaType') == DOCKER_MANIFEST, 'Expected Docker schema2, not OCI/index'
    assert manifest['config']['mediaType'] == DOCKER_CONFIG
    assert manifest['config']['digest'] == expected_config, 'Registry image differs from tested image'
    assert manifest['layers']
    for layer in manifest['layers']:
        assert layer['mediaType'] == GZIP_LAYER and not layer.get('urls'), 'Only ordinary gzip layers supported'
        assert re.fullmatch(r'sha256:[a-f0-9]{64}', layer['digest'])
    return 'sha256:' + hashlib.sha256(raw).hexdigest()


if __name__ == '__main__':
    print(json.dumps(archive_check(*sys.argv[1:]), sort_keys=True))
