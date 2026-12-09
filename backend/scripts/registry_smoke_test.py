"""Test schema2/gzip/digest promotion in a disposable LOCAL registry, not GHCR."""
import secrets
import sys
from pathlib import Path
from proxy_smoke_test import docker


def main(root):
    tag = 'vorrat-registry-test-' + secrets.token_hex(6)
    network, registry = tag, tag + '-registry'
    code = r'''
import json,sys,subprocess,urllib.request,time,ssl,socket,threading,hashlib,tarfile,io
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit
sys.path.insert(0,'/review/backend/scripts')
from publish_verified_image import publish,require_absent,IMAGE
from verify_release_image import manifest_check,config_check
import registry_blobs
expected=json.load(open('/review/verified-image.json'))
subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
    '-keyout','/tmp/blob-key.pem','-out','/tmp/blob-cert.pem','-subj','/CN=registry.test',
    '-addext','subjectAltName=DNS:registry.test,DNS:storage.test'],check=True,
    stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
observed=[]
class BlobStorage(BaseHTTPRequestHandler):
    def log_message(self,*args): pass  # never log signed URLs
    def do_GET(self):
        host=self.headers['Host']
        if host=='registry.test':
            assert self.headers.get('Authorization')=='Bearer synthetic-registry-credential'
            self.send_response(302)
            self.send_header('Location','https://storage.test'+urlsplit(self.path).path+'?signature=synthetic')
            self.send_header('Set-Cookie','registry-secret=synthetic; Secure')
            self.end_headers()
        else:
            assert host=='storage.test'
            assert not any(self.headers.get(h) for h in ('Authorization','Cookie','Proxy-Authorization','Referer'))
            observed.append('credential-free-storage-read')
            with urllib.request.urlopen('http://registry:5000'+urlsplit(self.path).path,timeout=10) as upstream:
                data=upstream.read()
            self.send_response(200);self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
server=ThreadingHTTPServer(('0.0.0.0',443),BlobStorage)
server_context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);server_context.load_cert_chain('/tmp/blob-cert.pem','/tmp/blob-key.pem')
server.socket=server_context.wrap_socket(server.socket,server_side=True)
threading.Thread(target=server.serve_forever,daemon=True).start()
client_context=ssl.create_default_context(cafile='/tmp/blob-cert.pem')
def test_network_addresses(host):
    # Only this disposable fixture substitutes private Docker DNS; production
    # public-address validation has no environment/configuration bypass.
    assert host in ('registry.test','storage.test')
    return [socket.gethostbyname(host)]
registry_blobs.public_addresses=test_network_addresses
class LocalRegistry:
    def get(self,path):
        if path.startswith('blobs/'):
            return registry_blobs.download_blob('https://registry.test/v2/vorrat/'+path,path[6:],
                authorization='Bearer synthetic-registry-credential',context=client_context)
        try:
            request=urllib.request.Request('http://registry:5000/v2/vorrat/'+path,
                headers={'Accept':'application/vnd.docker.distribution.manifest.v2+json'})
            with urllib.request.urlopen(request,timeout=10) as r: return r.read()
        except urllib.error.HTTPError as e:
            if e.code==404: return None
            raise
    def put_alias(self,name,raw,digest):
        request=urllib.request.Request('http://registry:5000/v2/vorrat/manifests/'+name,
            data=raw,method='PUT',headers={'Content-Type':'application/vnd.docker.distribution.manifest.v2+json'})
        with urllib.request.urlopen(request,timeout=10) as response:
            assert response.status==201 and response.headers['Docker-Content-Digest']==digest
r=LocalRegistry()
for _ in range(60):
    try:
        require_absent(r,['verification-amd64','verification','latest']);break
    except urllib.error.URLError: time.sleep(1)
else: raise RuntimeError('local registry not ready')
subprocess.run(['skopeo','copy','--format','v2s2','--dest-compress-format','gzip',
    'docker-archive:/review/verified-image.tar','docker://registry:5000/vorrat:verification-amd64',
    '--dest-tls-verify=false'],check=True)
# Verify the actual application archive before exercising the shared publisher
# with synthetic future versions. No application version is changed by this test.
base=r.get('manifests/verification-amd64')
manifest_check(base,expected['config_digest'])
config_check(json.loads(r.get('blobs/'+expected['config_digest'])),expected['version'],expected['revision'])
assert observed, 'Real cross-origin HTTPS storage redirect was not exercised'

def sha(data): return 'sha256:'+hashlib.sha256(data).hexdigest()
def synthetic(version):
    layer=io.BytesIO()
    with tarfile.open(fileobj=layer,mode='w') as archive:
        data=b'local registry regression fixture'
        info=tarfile.TarInfo('fixture.txt');info.size=len(data);archive.addfile(info,io.BytesIO(data))
    layer=layer.getvalue()
    config=json.dumps({'os':'linux','architecture':'amd64','rootfs':{'type':'layers','diff_ids':[sha(layer)]},
        'config':{'Labels':{'org.opencontainers.image.'+k:v for k,v in {
            'version':version,'revision':expected['revision'],'source':'https://github.com/TimberlAndRE-de/Vorrat',
            'licenses':'MIT'}.items()}}}).encode()
    with tarfile.open('/tmp/fixture.tar','w') as archive:
        for name,data in {'manifest.json':json.dumps([{'Config':'config.json','Layers':['layer.tar']}]).encode(),
                          'config.json':config,'layer.tar':layer}.items():
            info=tarfile.TarInfo(name);info.size=len(data);archive.addfile(info,io.BytesIO(data))
    return {'version':version,'revision':expected['revision'],'config_digest':sha(config),'platform':'linux/amd64'}

def upload(tag):
    subprocess.run(['skopeo','copy','--format','v2s2','--dest-compress-format','gzip','--digestfile','/tmp/digest',
        'docker-archive:/tmp/fixture.tar','docker://registry:5000/vorrat:'+tag,'--dest-tls-verify=false'],check=True)
    return Path('/tmp/digest').read_text().strip()
receipts=[]
metadata=synthetic('1.3.2')
receipt=publish(r,upload,metadata,receipts.append)
digest=receipt['manifest_digest']
for tag in ('v1.3.2-amd64','v1.3.2','latest'):
    assert manifest_check(r.get('manifests/'+tag),metadata['config_digest'])==digest
latest=r.get('manifests/latest')
# Complete existing releases and even matching version tags must never be written again.
try: publish(r,upload,metadata,receipts.append)
except ValueError: pass
else: raise AssertionError('Existing version accepted')
# Interrupt after the first real upload. A retry must refuse partial publication.
metadata=synthetic('1.3.3')
def interrupted(tag):
    upload(tag)
    raise TimeoutError('synthetic interruption')
for action in (interrupted,upload):
    try: publish(r,action,metadata,receipts.append)
    except ValueError: pass
    else: raise AssertionError('Partial publication accepted')
assert r.get('manifests/v1.3.3-amd64') is not None
assert r.get('manifests/v1.3.3') is None and r.get('manifests/latest')==latest
# Conflicting orphan alias: fail before creating its architecture tag.
r.put_alias('v1.3.4',latest,digest)
try: publish(r,upload,synthetic('1.3.4'),receipts.append)
except ValueError: pass
else: raise AssertionError('Conflicting alias accepted')
assert r.get('manifests/v1.3.4-amd64') is None
# Numeric version monotonicity rejects an older release before its upload.
try: publish(r,upload,synthetic('1.3.1'),receipts.append)
except ValueError: pass
else: raise AssertionError('Latest downgrade accepted')
assert r.get('manifests/v1.3.1-amd64') is None and r.get('manifests/latest')==latest
server.shutdown();server.server_close()
print('PASS: LOCAL actual application schema2/gzip and redirected config, shared publisher same-manifest aliases, immutable complete/partial/conflicting tags, latest monotonicity, compact receipts; not physical Docker 20.10.3 acceptance')
'''
    try:
        docker('network', 'create', network)
        docker('run', '-d', '--name', registry, '--network', network, '--network-alias', 'registry', '--tmpfs', '/var/lib/registry',
               'registry:2@sha256:a3d8aaa63ed8681a604f1dea0aa03f100d5895b6a58ace528858a7b332415373')
        print(docker('run', '--rm', '-i', '--network', network, '--network-alias', 'registry.test',
                     '--network-alias', 'storage.test', '-v', str(root.resolve()) + ':/review:ro',
                     'alpine:3.23@sha256:469c9ea410b9215eaee7976ba6c0639039b444be8e5d638f7abbada189971eb2',
                     'sh', '-c', 'apk add --no-cache python3 skopeo openssl >/dev/null && python3 -', stdin=code.encode()))
    finally:
        docker('rm', '-f', registry, check=False)
        docker('network', 'rm', network, check=False)


if __name__ == '__main__':
    main(Path(__file__).resolve().parents[2])
