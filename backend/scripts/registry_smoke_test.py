"""Test schema2/gzip/digest promotion in a disposable LOCAL registry, not GHCR."""
import secrets
import sys
from pathlib import Path
from proxy_smoke_test import docker


def main(root):
    tag = 'vorrat-registry-test-' + secrets.token_hex(6)
    network, registry = tag, tag + '-registry'
    code = r'''
import json,sys,subprocess,urllib.request,time
sys.path.insert(0,'/review/backend/scripts')
from publish_verified_image import promote,require_absent,IMAGE
from verify_release_image import manifest_check,config_check
expected=json.load(open('/review/verified-image.json'))
class LocalRegistry:
    def get(self,path):
        try:
            request=urllib.request.Request('http://registry:5000/v2/vorrat/'+path,
                headers={'Accept':'application/vnd.docker.distribution.manifest.v2+json'})
            with urllib.request.urlopen(request,timeout=10) as r: return r.read()
        except urllib.error.HTTPError as e:
            if e.code==404: return None
            raise
r=LocalRegistry()
for _ in range(60):
    try:
        require_absent(r,['verification-amd64','verification','latest']);break
    except urllib.error.URLError: time.sleep(1)
else: raise RuntimeError('local registry not ready')
subprocess.run(['skopeo','copy','--format','v2s2','--dest-compress-format','gzip',
    'docker-archive:/review/verified-image.tar','docker://registry:5000/vorrat:verification-amd64',
    '--dest-tls-verify=false'],check=True)
def copy(source,dest):
    subprocess.run(['skopeo','copy','--preserve-digests','--src-tls-verify=false',
        '--dest-tls-verify=false','docker://'+source.replace(IMAGE,'registry:5000/vorrat'),
        'docker://'+dest.replace(IMAGE,'registry:5000/vorrat')],check=True)
digest=promote(r,copy,'verification',expected)
for t in ('verification-amd64','verification','latest'):
    assert manifest_check(r.get('manifests/'+t),expected['config_digest'])==digest
config_check(json.loads(r.get('blobs/'+expected['config_digest'])),expected['version'],expected['revision'])
try: require_absent(r,['verification'])
except ValueError: pass
else: raise AssertionError('Existing immutable tag accepted')
print('PASS: LOCAL registry Docker schema2/gzip, same tested config, three identical manifest digests, overwrite rejected; not physical Docker 20.10.3 acceptance')
'''
    try:
        docker('network', 'create', network)
        docker('run', '-d', '--name', registry, '--network', network, '--network-alias', 'registry', '--tmpfs', '/var/lib/registry',
               'registry:2@sha256:a3d8aaa63ed8681a604f1dea0aa03f100d5895b6a58ace528858a7b332415373')
        print(docker('run', '--rm', '-i', '--network', network, '-v', str(root.resolve()) + ':/review:ro',
                     'alpine:3.23@sha256:469c9ea410b9215eaee7976ba6c0639039b444be8e5d638f7abbada189971eb2',
                     'sh', '-c', 'apk add --no-cache python3 skopeo >/dev/null && python3 -', stdin=code.encode()))
    finally:
        docker('rm', '-f', registry, check=False)
        docker('network', 'rm', network, check=False)


if __name__ == '__main__':
    main(Path(__file__).resolve().parents[2])
