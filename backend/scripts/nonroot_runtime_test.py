"""Synthetic candidate-runtime acceptance; never accepts a production volume."""
import json,secrets,sys
from proxy_smoke_test import docker


def run(image):
    prefix='vorrat-nonroot-test-'+secrets.token_hex(6)
    source,capture,recovered=[prefix+suffix for suffix in ['-source','-capture','-recovered']]
    containers=[];volumes=[source,capture,recovered]
    uid='12345:12345'
    restricted=['--network','none','--user',uid,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges:true','--tmpfs','/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777']
    def offline(volume,code,*extra):return docker('run','--rm','--network','none','-v',volume+':/data',*extra,'--entrypoint','python',image,'-c',code)
    try:
        for volume in volumes:docker('volume','create',volume)
        # Keep the generated volume nonempty so Docker copy-up cannot reset
        # its prepared ownership on the next mount; production uses a bind.
        offline(source,"import os; from pathlib import Path; assert not list(Path('/data').iterdir()); os.chown('/data',12345,12345); os.chmod('/data',0o700); Path('/data/.synthetic-runtime-test').touch(mode=0o600); os.chown('/data/.synthetic-runtime-test',12345,12345)")
        def start(volume,suffix):
            name=prefix+suffix;containers.append(name)
            docker('run','-d','--name',name,*restricted,'-e','AUTH_COOKIE_SECURE=false','-v',volume+':/data',image)
            return name
        original=start(source,'-original')
        ready="""
import time,urllib.request
for _ in range(60):
 try:
  urllib.request.urlopen('http://localhost:8099/api/health',timeout=2);break
 except Exception:time.sleep(1)
else:raise RuntimeError('not ready')
"""
        docker('exec',original,'python','-c',ready)
        password=secrets.token_urlsafe(32)
        bootstrap="import json,sys; from app import auth; auth.bootstrap('runtime-admin',json.load(sys.stdin)['password'])"
        docker('exec','-i',original,'python','-c',bootstrap,stdin=json.dumps({'password':password}).encode())
        seed="""
import base64,httpx,json,sys,os
from pathlib import Path
assert os.geteuid()==12345
status=Path('/proc/self/status').read_text()
assert 'CapEff:\t0000000000000000' in status and 'NoNewPrivs:\t1' in status
try:Path('/app/unapproved-write').write_text('must fail')
except OSError:pass
else:raise AssertionError('root filesystem writable')
v=json.load(sys.stdin)
with httpx.Client(base_url='http://localhost:8099',trust_env=False) as c:
 r=c.post('/api/auth/login',json={'username':'runtime-admin','password':v['password']});assert r.status_code==200
 identity=r.json()['user'];c.headers['X-CSRF-Token']=r.json()['csrf_token']
 assert c.patch('/api/auth/preferences',json={'language':'de'},headers={'X-Vorrat-Account':identity['account_id']}).status_code==200
 token=c.post('/api/auth/tokens',json={'name':'Runtime token','scopes':['inventory:read'],'expires_at':__import__('time').time().__int__()+3600}).json()['secret']
 p=c.post('/api/products',json={'name':'Synthetic nonroot','quantity_unit':'kg'}).json()
 stock=c.post('/api/stock',json={'product_id':p['id'],'product_uuid':p['product_uuid'],'product_revision':p['revision'],'amount':1.5,'expiry_kind':'use_by','best_before_date':'2032-02-29'}).json()
 png=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAEUlEQVR4nGP4z8AARwgWXg4ArpMP8aaUSCMAAAAASUVORK5CYII=')
 photo=c.post('/api/stock/'+str(stock['id'])+'/photos',files={'file':('fixture.png',png,'image/png')},headers={'X-Vorrat-Batch':stock['batch_uuid']});assert photo.status_code==201
 assert c.get(photo.json()['thumbnail_url']).status_code==200
 print(json.dumps({'cookie':c.cookies.get('vorrat_session'),'token':token,'product_uuid':p['product_uuid'],'batch_uuid':stock['batch_uuid'],'photo':photo.json()}))
"""
        credentials=json.loads(docker('exec','-i',original,'python','-c',seed,stdin=json.dumps({'password':password}).encode()))
        docker('exec',original,'python','-m','scripts.ocr_resource_test')
        docker('stop','-t','30',original)
        assert json.loads(docker('inspect',original))[0]['State']['ExitCode']==0
        manifest="""
import hashlib,json,sqlite3,stat
from pathlib import Path
for name in ['vorrat.db','auth.db']:
 with sqlite3.connect('file:/data/'+name+'?mode=ro',uri=True) as db:
  assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
  assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
assert Path('/data/auth.db').stat().st_mode & 0o777==0o600
print(json.dumps({str(p.relative_to('/data')):[hashlib.sha256(p.read_bytes()).hexdigest(),p.stat().st_uid,p.stat().st_gid,stat.S_IMODE(p.stat().st_mode)] for p in Path('/data').rglob('*') if p.is_file()},sort_keys=True))
"""
        before=offline(source,manifest)
        copy="""
import os,shutil
from pathlib import Path
assert not list(Path('/data').iterdir())
shutil.copytree('/source','/data',dirs_exist_ok=True,copy_function=shutil.copy2)
for target in [Path('/data'),*Path('/data').rglob('*')]:
 assert not target.is_symlink()
 original=Path('/source')/target.relative_to('/data');info=original.stat();os.chown(target,info.st_uid,info.st_gid)
"""
        offline(capture,copy,'-v',source+':/source:ro');assert offline(capture,manifest)==before
        offline(recovered,copy,'-v',capture+':/source:ro');assert offline(recovered,manifest)==before
        docker('run','--rm',*restricted,'-v',recovered+':/data','--entrypoint','python',image,'-m','app.auth_admin','revoke-credentials')
        offline(recovered,manifest)
        restored=start(recovered,'-restored');docker('exec',restored,'python','-c',ready)
        verify="""
import httpx,json,sys
v=json.load(sys.stdin)
with httpx.Client(base_url='http://localhost:8099',trust_env=False) as c:
 assert c.get('/api/products',headers={'Cookie':'vorrat_session='+v['cookie']}).status_code==401
 assert c.get('/api/products',headers={'Authorization':'Bearer '+v['token']}).status_code==401
 assert c.post('/api/auth/login',json={'username':'runtime-admin','password':v['password']}).status_code==200
 assert c.get('/api/auth/preferences').json()['language']=='de'
 stock=c.get('/api/stock').json()[0]
 assert stock['batch_uuid']==v['batch_uuid'] and stock['product_uuid']==v['product_uuid'] and stock['amount']==1.5
 assert c.get(v['photo']['url']).status_code==200
 assert c.get(v['photo']['thumbnail_url']).status_code==200
"""
        docker('exec','-i',restored,'python','-c',verify,stdin=json.dumps(credentials|{'password':password}).encode())
        docker('stop','-t','30',restored)
        assert offline(capture,manifest)==before
        print('PASS: LOCAL nonroot UID/GID, read-only root, no capabilities/no-new-privileges, private identity/journals, media/OCR and ownership-preserving cold recovery/revocation; physical Synology acceptance remains outstanding')
    finally:
        for name in containers:docker('rm','-f',name,check=False)
        for volume in volumes:docker('volume','rm',volume,check=False)

if __name__=='__main__':run(sys.argv[1])
