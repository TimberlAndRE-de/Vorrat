"""Disposable infrastructure-level recovery regression, never a backup service.

Run with Python/httpx and Docker: python scripts/external_recovery_test.py IMAGE
Only generated synthetic volumes are mounted. No host paths or production data.
"""
import json
import secrets
import sys

from proxy_smoke_test import docker


def run(image):
    tag = "vorrat-recovery-test-" + secrets.token_hex(6)
    source, captured, recovered = [tag + suffix for suffix in ("-source", "-capture", "-recovered")]
    containers = []
    volumes = [source, captured, recovered]

    def offline(volume, code, *extra):
        return docker("run", "--rm", "--network", "none", "-v", volume + ":/data",
                      *extra, "--entrypoint", "python", image, "-c", code)

    def check_integrity(volume):
        offline(volume, """
import sqlite3
for name in ('vorrat.db', 'auth.db'):
    with sqlite3.connect('file:/data/'+name+'?mode=ro', uri=True) as db:
        assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
print('OK: both databases pass integrity and foreign-key checks')
""")

    # Exact content hashes include identity tables, uploads and extra state.
    manifest = """
import hashlib,json
from pathlib import Path
print(json.dumps({str(p.relative_to('/data')): hashlib.sha256(p.read_bytes()).hexdigest()
    for p in sorted(Path('/data').rglob('*')) if p.is_file()}, sort_keys=True))
"""
    try:
        for volume in volumes:
            docker("volume", "create", volume)
        # Seed the original v1.2 inventory schema fixture without a web process.
        docker("run", "--rm", "--network", "none", "-v", source + ":/data",
               "--entrypoint", "sh", image, "-c",
               "alembic upgrade head && python -m scripts.runtime_fixture seed /data")
        password = secrets.token_urlsafe(32)
        docker("run", "--rm", "-i", "--network", "none", "-v", source + ":/data",
               "--entrypoint", "python", image, "-m", "app.auth_admin", "bootstrap",
               stdin=f"recovery-admin\n{password}\n{password}\n".encode())
        # Establish real HTTP credentials in the isolated container's loopback.
        container = tag + "-original"
        containers.append(container)
        docker("run", "-d", "--name", container, "--network", "none", "-e", "AUTH_COOKIE_SECURE=false",
               "-v", source + ":/data", image)
        setup = """
import httpx,json,sys,time,hashlib
from pathlib import Path
password=json.load(sys.stdin)['password']
with httpx.Client(base_url='http://localhost:8099',trust_env=False,timeout=30) as c:
    for _ in range(60):
        try:
            if c.get('/api/health').status_code==200: break
        except httpx.HTTPError: pass
        time.sleep(1)
    else: raise RuntimeError('not ready')
    r=c.post('/api/auth/login',json={'username':'recovery-admin','password':password}); assert r.status_code==200
    c.headers['X-CSRF-Token']=r.json()['csrf_token']
    r=c.post('/api/auth/users',json={'username':'recovery-member','password':password,'is_admin':False}); assert r.status_code==201
    r=c.post('/api/auth/tokens',json={'name':'Recovery n8n','scopes':['inventory:read','expiry:read','notifications:read','notifications:ack'],'expires_at':int(time.time())+86400}); assert r.status_code==201
    token=r.json()['secret']
    with httpx.Client(base_url='http://localhost:8099',trust_env=False,timeout=30) as integration:
        assert integration.get('/api/products',headers={'Authorization':'Bearer '+token}).status_code==200
    assert c.get('/uploads/fixture.png').status_code==200
    assert c.get('/api/stock/export.csv').status_code==200
    assert c.post('/api/shopping-list',json={'name':'Recovery activity fixture','amount':2}).status_code==201
    assert c.patch('/api/auth/preferences',json={'language':'de','view':'grouped'}).status_code==200
    assert c.patch('/api/auth/notification-preferences',json={'enabled':True}).status_code==200
    first=c.get('/api/stock').json()[0]
    parent=c.get('/api/products/'+str(first['product_id'])).json()
    second=c.post('/api/stock',json={'product_id':parent['id'],'product_uuid':parent['product_uuid'],'product_revision':parent['revision'],'amount':1}).json()
    photo_cases=[]
    for batch in (first,second):
        r=c.post('/api/stock/'+str(batch['id'])+'/photos',files={'file':('fixture.png',Path('/data/uploads/fixture.png').read_bytes(),'image/png')},data={'purpose':'expiry','caption':'Synthetic recovery label'},headers={'X-Vorrat-Batch':batch['batch_uuid']})
        assert r.status_code==201
        photo=r.json()
        photo_cases.append({'stock_id':batch['id'],'photo':photo,'digest':hashlib.sha256(c.get(photo['url']).content).hexdigest(),'thumbnail_digest':hashlib.sha256(c.get(photo['thumbnail_url']).content).hexdigest()})
    historical=c.post('/api/products',json={'name':'Historical recovery fixture','quantity_unit':'kg'}).json()
    r=c.post('/api/stock',json={'product_id':historical['id'],'product_uuid':historical['product_uuid'],'product_revision':historical['revision'],'amount':2,'expiry_kind':'use_by','best_before_date':'2032-02-29'})
    assert r.status_code==201
    original=r.json()
    headers={'X-Vorrat-Objects':json.dumps({'stock:'+str(original['id']):[original['batch_uuid'],original['revision']]})}
    consumed=c.post('/api/stock/'+str(original['id'])+'/consume',json={'amount':2},headers=headers).json()
    operation_headers={'X-Vorrat-Operation':consumed['operation_uuid']}
    undo_path='/api/stock/undo/'+str(consumed['consumption_log_id'])
    restored=c.post(undo_path,headers=operation_headers);assert restored.status_code==201
    assert c.post(undo_path,headers=operation_headers).json()==restored.json()
    Path('/data/integrity-receipt.json').write_text(json.dumps({'operation':consumed,'restored':restored.json()}))
    activities=c.get('/api/activity').json()['items']
    assert activities and activities[0]['actor_name']=='recovery-admin'
    notifications=c.get('/api/notification-events').json()['items']
    assert len(notifications)==1 and notifications[0]['kind']=='low_stock'
    notification_id=notifications[0]['event_id']
    assert c.post('/api/notification-events/'+notification_id+'/ack').status_code==204
    assert c.get('/api/notification-events').json()['items']==[]
    Path('/data/operator-state.txt').write_text('Synthetic additional persistent state')
    print(json.dumps({'cookie':c.cookies.get('vorrat_session'),'token':token,'photo_cases':photo_cases,'notification_id':notification_id}))
"""
        credentials = json.loads(docker("exec", "-i", container, "python", "-c", setup,
                                       stdin=json.dumps({"password": password}).encode()))
        docker("stop", "-t", "30", container)
        state = json.loads(docker("inspect", container))[0]["State"]
        assert state["Status"] == "exited" and state["ExitCode"] == 0
        # Capture the intentional HTTP mutations as the exact expected state;
        # the original fixture preservation check still covers every row/byte.
        offline(source, """
from scripts.runtime_fixture import snapshot
import json
from pathlib import Path
path=Path('/data/fixture.json')
original=json.loads(path.read_text())
current=json.loads(json.dumps(snapshot(Path('/data'))))
assert all(current['uploads'].get(name)==digest for name,digest in original['uploads'].items())
original_ids={row[0] for row in original['tables']['batch_photos']}
new_photos=[row for row in current['tables']['batch_photos'] if row[0] not in original_ids]
new_files={'uploads/batch-'+row[0]+suffix+'.jpg' for row in new_photos for suffix in ('','-thumb')}
assert set(current['uploads'])==set(original['uploads'])|new_files
for row in new_photos:
    assert current['uploads']['uploads/batch-'+row[0]+'.jpg']==row[7]
for table,rows in original['tables'].items():
    assert all(row in current['tables'][table] for row in rows), table
assert len(current['tables']['household_activity'])>len(original['tables']['household_activity'])
path.write_text(json.dumps(current,sort_keys=True))
""")
        before = offline(source, manifest)
        check_integrity(source)
        # This is an external cold copy of the WHOLE stopped volume, not SQLite
        # API backup or an application archive format. Source is read-only.
        copy = "import shutil; shutil.copytree('/source','/data',dirs_exist_ok=True,copy_function=shutil.copy2)"
        offline(captured, copy, "-v", source + ":/source:ro")
        assert offline(captured, manifest) == before
        # Issue #5: downtime ends at verified LOCAL capture, not after a long
        # remote upload. Resume new writes while the captured tree stays fixed.
        docker('start', container)
        resumed = """
import httpx,json,sys,time,hashlib
password=json.load(sys.stdin)['password']
with httpx.Client(base_url='http://localhost:8099',trust_env=False,timeout=30) as c:
    for _ in range(60):
        try:
            if c.get('/api/health').status_code==200: break
        except httpx.HTTPError: pass
        time.sleep(1)
    else: raise RuntimeError('resumed service not ready')
    r=c.post('/api/auth/login',json={'username':'recovery-admin','password':password}); assert r.status_code==200
    c.headers['X-CSRF-Token']=r.json()['csrf_token']
    assert c.post('/api/products',json={'name':'Post-capture live write'}).status_code==201
"""
        docker('exec', '-i', container, 'python', '-c', resumed,
               stdin=json.dumps({'password': password}).encode())
        assert offline(captured, manifest) == before
        docker('stop', '-t', '30', container)
        offline(recovered, copy, "-v", captured + ":/source:ro")
        assert offline(recovered, manifest) == before
        # A failed restore validation must never trigger exposure or mutate the
        # rollback capture. Simulate damage only in this disposable candidate.
        offline(recovered, "from pathlib import Path; Path('/data/vorrat.db').write_bytes(b'damaged synthetic recovery')")
        try:
            check_integrity(recovered)
        except RuntimeError:
            pass
        else:
            raise AssertionError("corrupt recovery was accepted")
        assert offline(captured, manifest) == before
        offline(recovered, copy, "-v", captured + ":/source:ro")
        assert offline(recovered, manifest) == before
        check_integrity(recovered)
        offline(recovered, "from scripts.runtime_fixture import snapshot; import json; from pathlib import Path; assert json.loads(json.dumps(snapshot(Path('/data')))) == json.loads(Path('/data/fixture.json').read_text())")
        identity = """
import sqlite3,json
with sqlite3.connect('/data/auth.db') as d:
    print(json.dumps({'users':d.execute('SELECT * FROM users ORDER BY id').fetchall(),
        'preferences':d.execute('SELECT * FROM personal_preferences ORDER BY account_id').fetchall(),
        'notification_preferences':d.execute('SELECT * FROM notification_preferences ORDER BY account_id').fetchall(),
        'tokens':d.execute('SELECT id,name,secret_hash,creator_id,scopes,created_at,expires_at,last_used_at FROM integration_tokens ORDER BY id').fetchall()}))
"""
        identities = offline(recovered, identity)
        docker("run", "--rm", "--network", "none", "-v", recovered + ":/data",
               "--entrypoint", "python", image, "-m", "app.auth_admin", "revoke-credentials")
        assert offline(recovered, identity) == identities
        offline(recovered, "import sqlite3; d=sqlite3.connect('/data/auth.db'); assert d.execute('SELECT count(*) FROM sessions').fetchone()[0]==0; assert d.execute('SELECT count(*) FROM integration_tokens WHERE revoked_at IS NULL').fetchone()[0]==0")
        restored = tag + "-validated"
        containers.append(restored)
        docker("run", "-d", "--name", restored, "--network", "none", "-e", "AUTH_COOKIE_SECURE=false",
               "-v", recovered + ":/data", image)
        verify = """
import httpx,json,sys,time,hashlib
v=json.load(sys.stdin)
with httpx.Client(base_url='http://localhost:8099',trust_env=False,timeout=30) as c:
    for _ in range(60):
        try:
            if c.get('/api/health').status_code==200: break
        except httpx.HTTPError: pass
        time.sleep(1)
    else: raise RuntimeError('not ready')
    assert c.get('/api/products',headers={'Cookie':'vorrat_session='+v['cookie']}).status_code==401
    assert c.get('/api/products',headers={'Authorization':'Bearer '+v['token']}).status_code==401
    r=c.post('/api/auth/login',json={'username':'recovery-admin','password':v['password']}); assert r.status_code==200
    login_user=r.json()['user']
    assert c.get('/api/products').json()[0]['name']=='Fixture rice'
    assert c.get('/uploads/fixture.png').status_code==200
    assert c.get('/api/settings').json()['currency']=='GBP'
    assert c.get('/api/stock/export.csv').status_code==200
    from pathlib import Path
    receipt=json.loads(Path('/data/integrity-receipt.json').read_text())
    c.headers['X-CSRF-Token']=r.json()['csrf_token']
    replay=c.post('/api/stock/undo/'+str(receipt['operation']['consumption_log_id']),headers={'X-Vorrat-Operation':receipt['operation']['operation_uuid']})
    assert replay.status_code==201 and replay.json()==receipt['restored']
    assert len(c.get('/api/auth/users').json())==2
    assert c.get('/api/auth/tokens').json()[0]['revoked_at'] is not None
    historical=c.post('/api/products',json={'name':'Historical recovery fixture','quantity_unit':'kg'}).json()
    r=c.post('/api/stock',json={'product_id':historical['id'],'product_uuid':historical['product_uuid'],'product_revision':historical['revision'],'amount':2,'expiry_kind':'use_by','best_before_date':'2032-02-29'})
    assert r.status_code==201
    original=r.json()
    headers={'X-Vorrat-Objects':json.dumps({'stock:'+str(original['id']):[original['batch_uuid'],original['revision']]})}
    consumed=c.post('/api/stock/'+str(original['id'])+'/consume',json={'amount':2},headers=headers).json()
    operation_headers={'X-Vorrat-Operation':consumed['operation_uuid']}
    undo_path='/api/stock/undo/'+str(consumed['consumption_log_id'])
    restored=c.post(undo_path,headers=operation_headers);assert restored.status_code==201
    assert c.post(undo_path,headers=operation_headers).json()==restored.json()
    Path('/data/integrity-receipt.json').write_text(json.dumps({'operation':consumed,'restored':restored.json()}))
    activities=c.get('/api/activity').json()['items']
    assert activities and activities[0]['actor_name']=='recovery-admin'
    assert activities[0]['actor_id']==login_user['account_id']
    preferences=c.get('/api/auth/preferences').json()
    assert preferences['language']=='de' and preferences['view']=='grouped'
    assert c.get('/api/auth/notification-preferences').json()['enabled'] is True
    assert c.get('/api/notification-events').json()['items']==[]
    assert any(item['kind']=='low_stock' for item in c.get('/api/notification-summary').json()['items'])
    for case in v['photo_cases']:
        photos=c.get('/api/stock/'+str(case['stock_id'])+'/photos').json()
        assert len(photos)==1 and photos[0]['id']==case['photo']['id']
        assert photos[0]['purpose']=='expiry' and photos[0]['caption']=='Synthetic recovery label'
        assert hashlib.sha256(c.get(photos[0]['url']).content).hexdigest()==case['digest']
        assert hashlib.sha256(c.get(photos[0]['thumbnail_url']).content).hexdigest()==case['thumbnail_digest']
    assert c.get('/api/backup').status_code==403
    c.cookies.clear()
    assert c.post('/api/auth/login',json={'username':'recovery-member','password':v['password']}).status_code==200
    assert c.get('/api/products').status_code==200
    assert c.get('/api/auth/preferences').json()['language']=='system'
    assert c.get('/api/activity').json()['items']==activities
    assert c.get('/api/auth/users').status_code==403
"""
        docker("exec", "-i", restored, "python", "-c", verify,
               stdin=json.dumps(credentials | {"password": password}).encode())
        docker("stop", "-t", "30", restored)
        # Untouched capture remains a valid rollback source after recovery.
        assert offline(captured, manifest) == before
        print("PASS: cold whole-volume capture/recovery, exact data/identity/media preservation, integrity, offline credential revocation, HTTP access and untouched rollback source")
    finally:
        for container in containers:
            docker("rm", "-f", container, check=False)
        for volume in reversed(volumes):
            docker("volume", "rm", volume, check=False)


if __name__ == "__main__":
    run(sys.argv[1])
