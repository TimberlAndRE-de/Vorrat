"""One-release, explicitly approved alias recovery. Never builds/pushes a base image."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile

from publish_verified_image import Registry, NoRedirect, IMAGE, registry_transport
from registry_blobs import download_blob, MAX_LAYER
from release_policy import REPOSITORY, version
from verify_release_image import archive_check, config_check, manifest_check

RELEASE = '8a28f98224b6e0d86ea7f3dca372d840cbfde059'
RUN = 48148496418
ARTIFACT = 16209702690
ZIP_DIGEST = 'sha256:164a3ae4fd206dabbd804c276720716bc8e1a95b94ae782d040b3c4330260706'
ARCHIVE_SHA = 'e67b26dfc81b909f7f389ed3045839defc909a79768b1e89515b0e5211c6292c'
CONFIG = 'sha256:ef3e269ee0c6604f5f0f320b6a76720984c1a2a5d7f66677aa7186d46b0dd7eb'
MANIFEST = 'sha256:215938cb9b6c4eaad7d9525ca5660055ecfaa1aa6b0eb2ef3ec0daef1f9bd867'
TAG = 'v1.3.0'
CONFIRMATION = 'recover-v1.3.0-from-48148496418'


def approval(environment, head, tag_commit, on_main):
    required = {'GITHUB_EVENT_NAME': 'workflow_dispatch', 'GITHUB_REF': 'refs/heads/main',
                'GITHUB_REPOSITORY': REPOSITORY, 'GITHUB_SHA': head,
                'GITHUB_WORKFLOW_REF': REPOSITORY + '/.github/workflows/recover-v1.3.0.yml@refs/heads/main',
                'GITHUB_ACTOR': REPOSITORY.split('/')[0], 'GITHUB_TRIGGERING_ACTOR': REPOSITORY.split('/')[0],
                'APPROVED_RECOVERY_WORKFLOW_SHA': head, 'APPROVED_RELEASE_TAG': TAG,
                'APPROVED_RELEASE_SHA': RELEASE, 'APPROVED_RECOVERY_RUN_ID': str(RUN),
                'RECOVERY_CONFIRMATION': CONFIRMATION}
    if not re.fullmatch(r'[a-f0-9]{40}', head) or tag_commit != RELEASE or not on_main:
        raise ValueError('Recovery requires reviewed main and the unchanged original tag')
    if any(environment.get(key) != value for key, value in required.items()):
        raise ValueError('Explicit exact-release, artifact-run and workflow approval required')


def api(path):
    # Metadata calls must never redirect or expose token-bearing errors.
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    request = urllib.request.Request('https://api.github.com/repos/' + REPOSITORY + '/' + path,
        headers={'Authorization': 'Bearer ' + os.environ['GH_TOKEN'], 'Accept': 'application/vnd.github+json'})
    try:
        with client.open(request, timeout=30) as response:
            raw = response.read(2 * 1024 * 1024 + 1)
            if len(raw) > 2 * 1024 * 1024:
                raise ValueError('Metadata too large')
            return json.loads(raw)
    except Exception:
        raise ValueError('Original recovery metadata unavailable; no recovery allowed') from None


def provenance(run, artifact, jobs, release):
    if not (run['id'] == RUN and run['head_sha'] == RELEASE and run['run_attempt'] == 1
            and run['event'] == 'release' and run['path'] == '.github/workflows/release.yml'
            and run['workflow_id'] == 446018076 and run['status'] == 'completed'
            and run['conclusion'] == 'failure' and run['repository']['full_name'] == REPOSITORY):
        raise ValueError('Wrong original workflow provenance')
    if not (artifact['id'] == ARTIFACT and artifact['name'] == 'verified-release-image'
            and artifact.get('expired') is False and artifact.get('digest') == ZIP_DIGEST
            and artifact['workflow_run']['id'] == RUN and artifact['workflow_run']['head_sha'] == RELEASE):
        raise ValueError('Original artifact missing, expired or changed')
    states = {job['name']: job['conclusion'] for job in jobs['jobs']}
    if len(jobs['jobs']) != jobs['total_count'] or any(states.get(name) != 'success' for name in
        ('approve', 'validate / backend', 'validate / frontend', 'validate / docker')) or states.get('publish') != 'failure':
        raise ValueError('Original complete validation was not successful')
    if release['tag_name'] != TAG or release['draft'] or release['prerelease'] or release['target_commitish'] != 'main':
        raise ValueError('Original stable release is not published')


def artifact_check(root):
    expected = json.loads((root / 'verified-image.json').read_text())
    pinned = {'config_digest': CONFIG, 'platform': 'linux/amd64', 'revision': RELEASE, 'version': '1.3.0'}
    if expected != pinned:
        raise ValueError('Original image metadata differs')
    with open(root / 'verified-image.tar', 'rb') as image:
        if hashlib.file_digest(image, 'sha256').hexdigest() != ARCHIVE_SHA:
            raise ValueError('Original archive differs; rebuilding is forbidden')
    if (root / 'verified-image.tar.sha256').read_text().split() != [ARCHIVE_SHA, 'verified-image.tar']:
        raise ValueError('Original archive checksum file differs')
    if archive_check(root / 'verified-image.tar', '1.3.0', RELEASE) != pinned:
        raise ValueError('Original archive configuration differs')
    return expected


def obtain_artifact(root):
    path = root / 'original.zip'
    with path.open('wb') as sink:
        download_blob(f'https://api.github.com/repos/{REPOSITORY}/actions/artifacts/{ARTIFACT}/zip',
                      ZIP_DIGEST, authorization='Bearer ' + os.environ['GH_TOKEN'], sink=sink, limit=128 * 1024 * 1024)
    with zipfile.ZipFile(path) as archive:
        names = ['verified-image.tar', 'verified-image.json', 'verified-image.tar.sha256']
        if sorted(archive.namelist()) != sorted(names) or sum(i.file_size for i in archive.infolist()) > 512 * 1024 * 1024:
            raise ValueError('Unexpected original artifact ZIP')
        for name in names:
            # Fixed destinations only, bounded known/pinned ZIP; no extractall.
            with archive.open(name) as source, open(root / name, 'wb') as sink:
                while chunk := source.read(65536):
                    sink.write(chunk)
    return artifact_check(root)


def layer_hash(stream, compressed):
    digest, size = hashlib.sha256(), 0
    source = gzip.GzipFile(fileobj=stream) if compressed else stream
    try:
        while chunk := source.read(65536):
            size += len(chunk)
            if size > 512 * 1024 * 1024:
                raise ValueError('Expanded layer too large')
            digest.update(chunk)
    finally:
        if compressed:
            source.close()
    return 'sha256:' + digest.hexdigest()


def verify_existing(registry, root):
    """Independently verify every compressed blob AND original uncompressed layer."""
    raw = registry.get('manifests/' + TAG + '-amd64')
    if raw is None or manifest_check(raw, CONFIG) != MANIFEST:
        raise ValueError('Existing immutable base manifest is absent or different')
    config_raw = registry.get('blobs/' + CONFIG)
    if 'sha256:' + hashlib.sha256(config_raw).hexdigest() != CONFIG:
        raise ValueError('Existing configuration digest differs')
    config = json.loads(config_raw)
    config_check(config, '1.3.0', RELEASE)
    layers = json.loads(raw)['layers']
    with tarfile.open(root / 'verified-image.tar') as archive:
        original = json.load(archive.extractfile('manifest.json'))[0]
        original_config = archive.extractfile(original['Config']).read()
        if original_config != config_raw or len(layers) != len(original['Layers']):
            raise ValueError('Published image differs from original archive')
        total = 0
        for index, (layer, name) in enumerate(zip(layers, original['Layers'])):
            size = layer['size']
            total += size
            if not isinstance(size, int) or not 0 < size <= MAX_LAYER or total > 1024 * 1024 * 1024:
                raise ValueError('Invalid registry layer size')
            with archive.extractfile(name) as stream:
                prefix = stream.read(2)
                stream.seek(0)
                expected = layer_hash(stream, prefix == b'\x1f\x8b')
            if expected != config['rootfs']['diff_ids'][index]:
                raise ValueError('Original layer differs from approved config')
            path = root / 'downloaded-layer.tmp'
            try:
                actual_size = registry.download_layer(layer['digest'], path, size)
                if actual_size != size:
                    raise ValueError('Downloaded layer size differs')
                with path.open('rb') as stream:
                    if layer_hash(stream, True) != expected:
                        raise ValueError('Published layer contents differ from original')
            finally:
                path.unlink(missing_ok=True)
    return raw


def alias_plan(registry, raw):
    alias = registry.get('manifests/' + TAG)
    if alias is not None and alias != raw:
        raise ValueError('Existing immutable version alias differs')
    latest = registry.get('manifests/latest')
    if latest is not None and latest != raw:
        descriptor = json.loads(latest)['config']['digest']
        config_raw = registry.get('blobs/' + descriptor)
        if 'sha256:' + hashlib.sha256(config_raw).hexdigest() != descriptor:
            raise ValueError('Invalid latest digest')
        old = json.loads(config_raw)['config']['Labels']['org.opencontainers.image.version']
        if not re.fullmatch(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)', old) or tuple(map(int, old.split('.'))) >= (1, 3, 0):
            raise ValueError('Recovery would replace a same/newer latest')
    return [name for name, value in ((TAG, alias), ('latest', latest)) if value != raw]


def recover_aliases(registry, raw, copy):
    if manifest_check(raw, CONFIG) != MANIFEST:
        raise ValueError('Unapproved recovery manifest')
    alias_plan(registry, raw)  # fail before any write if either existing alias differs
    for name in (TAG, 'latest'):
        if registry.get('manifests/' + TAG + '-amd64') != raw:
            raise ValueError('Immutable base changed during recovery')
        pending = alias_plan(registry, raw)  # repeat before each write
        if name not in pending:
            continue
        copy(IMAGE + '@' + MANIFEST, IMAGE + ':' + name)
        if registry.get('manifests/' + name) != raw:
            raise ValueError('Recovered alias digest differs')
    if any(registry.get('manifests/' + name) != raw for name in (TAG + '-amd64', TAG, 'latest')):
        raise ValueError('Final alias state changed during recovery')


def main():
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
    tagged = subprocess.check_output(['git', 'rev-parse', f'refs/tags/{TAG}^{{commit}}'], text=True).strip()
    on_main = subprocess.run(['git', 'merge-base', '--is-ancestor', head, 'origin/main']).returncode == 0
    approval(os.environ, head, tagged, on_main)
    if version(Path(__file__).resolve().parents[2]) != '1.3.0':
        raise ValueError('Recovery source is not the reviewed v1.3.0 fix')
    provenance(api(f'actions/runs/{RUN}'), api(f'actions/artifacts/{ARTIFACT}'),
               api(f'actions/runs/{RUN}/attempts/1/jobs?per_page=100'), api('releases/tags/' + TAG))
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        expected = obtain_artifact(root)
        registry = Registry(os.environ['GITHUB_ACTOR'], os.environ['GHCR_TOKEN'],
                            write=os.environ.get('RECOVERY_MODE') == 'publish')
        raw = verify_existing(registry, root)
        pending = alias_plan(registry, raw)
        if os.environ.get('RECOVERY_MODE') == 'publish':
            authfile = str(root / 'registry-auth.json')
            registry_transport(['skopeo', 'login', '--authfile', authfile, '--username', os.environ['GITHUB_ACTOR'],
                                '--password-stdin', 'ghcr.io'], input=os.environ['GHCR_TOKEN'].encode())
            def copy(source, destination):
                registry_transport(['skopeo', 'copy', '--authfile', authfile, '--preserve-digests',
                                    'docker://' + source, 'docker://' + destination])
            recover_aliases(registry, raw, copy)
        elif os.environ.get('RECOVERY_MODE') != 'verify':
            raise ValueError('Explicit recovery mode required')
        record = expected | {'original_run': RUN, 'artifact_id': ARTIFACT, 'manifest_digest': MANIFEST,
                             'artifact_zip_digest': ZIP_DIGEST, 'original_archive_sha256': ARCHIVE_SHA,
                             'recovery_workflow_revision': head, 'verified_layers': len(json.loads(raw)['layers']),
                             'initial_missing_aliases': pending,
                             'mode': os.environ['RECOVERY_MODE']}
        Path('recovery-verification.json').write_text(json.dumps(record, indent=2) + '\n')
        print('Original artifact and all existing image contents verified; mode:', os.environ['RECOVERY_MODE'])


if __name__ == '__main__':
    main()
