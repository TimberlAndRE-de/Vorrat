"""Guarded synthetic fixture for upgrade_chain_test; never a recovery engine."""
import base64,hashlib,json,os,runpy,sqlite3,sys,time,uuid
from pathlib import Path
from sqlalchemy import select,text
from sqlalchemy.orm import Session
ROOT=Path('/data')
if not (ROOT/'.synthetic-upgrade-test').is_file():raise RuntimeError('requires generated synthetic test volume marker')

def snapshot():
 result={}
 for filename in ['vorrat.db','auth.db']:
  with sqlite3.connect('file:/data/'+filename+'?mode=ro',uri=True) as db:
   assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
   assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
   result[filename]={table:[dict(zip([c[0] for c in cursor.description],row)) for row in cursor.fetchall()] for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name NOT IN ('alembic_version','auth_schema_version')").fetchall() for cursor in [db.execute('SELECT * FROM "'+table+'"')]}
 result['uploads']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'uploads').rglob('*') if p.is_file()}
 return result

def preserve(expected):
 actual=snapshot()
 for filename in ['vorrat.db','auth.db']:
  for table,rows in expected[filename].items():
   for row in rows:
    def matches(candidate):
     for key,value in row.items():
      if filename=='vorrat.db' and table=='products' and key=='image_url' and value:
       if candidate[key] is None:continue  # Retained legacy provenance checked below.
      if candidate.get(key)!=value:return False
     return True
    assert any(matches(candidate) for candidate in actual[filename][table]),(filename,table)
 assert all(actual['uploads'].get(name)==digest for name,digest in expected['uploads'].items())
 with sqlite3.connect('/data/vorrat.db') as db:
  for row in expected['vorrat.db'].get('products',[]):
   if row.get('image_url'):
    assert db.execute('SELECT count(*) FROM legacy_product_images WHERE reference=?',(row['image_url'],)).fetchone()[0]>=1
 return actual

phase=sys.argv[1]
if phase in {'original','intermediate'}:
 import app
 assert Path(app.__file__).is_relative_to('/source/app')
 from alembic import command
 from alembic.config import Config
 command.upgrade(Config('/source/alembic.ini'),'head')
 from app import auth
 auth.initialize()

if phase=='original':
 password=json.load(sys.stdin)['password']
 runpy.run_path('/app/scripts/runtime_fixture.py')['seed'](ROOT)
 auth.bootstrap('upgrade-admin',password)
 from app.integrations import create
 with auth.AuthSession() as db:
  user=db.scalar(select(auth.User));cookie,_=auth.new_session(db,user)
  token,secret=create(db,user,'Legacy upgrade token',['inventory:read'],int(time.time())+86400);db.commit()
  credentials={'cookie':cookie,'token':secret,'password':password}
 with os.fdopen(os.open(ROOT/'.synthetic-credentials.json',os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as stream:json.dump(credentials,stream)
 (ROOT/'.original-state.json').write_text(json.dumps(snapshot()))
 print('PASS: original v1.3.1 schema/identity fixture seeded from pinned source')

elif phase=='intermediate':
 preserve(json.loads((ROOT/'.original-state.json').read_text()))
 from app.db import engine
 from app.models import Product,StockEntry,AppSettings,NotificationEvent,NotificationReceipt
 from app import batch_photos,notifications
 from app.routers.stock import _consume_entry
 with auth.AuthSession() as db:
  user=db.scalar(select(auth.User));account=user.account_id;name=user.username
  db.add(auth.PersonalPreferences(account_id=account,values=json.dumps({'language':'de','view':'grouped','sort':'amount'})))
  db.add(auth.NotificationPreferences(account_id=account,values=json.dumps({'enabled':True})));db.commit()
 with Session(engine,autoflush=False) as db:
  db.execute(text('BEGIN IMMEDIATE'))
  p=db.scalar(select(Product));p.low_stock_threshold=4
  settings=db.get(AppSettings,1);settings.notifications_enabled=True
  entry=StockEntry(product_id=p.id,amount=0.75,expiry_kind='use_by');db.add(entry);db.flush()
  identifier=entry.id
  db.info.update(actor=(account,name),source='maintenance',operation_id=str(uuid.uuid4()))
  batch_photos.create(db,entry,(ROOT/'uploads/fixture.png').read_bytes(),'image/png','Synthetic archive','expiry')
  db.execute(text('BEGIN IMMEDIATE'));entry=db.get(StockEntry,identifier)
  _consume_entry(db,entry,0.75,'spoiled',undoable=True);db.commit()
 with Session(engine,autoflush=False) as db:notifications.synchronize(db)
 with Session(engine,autoflush=False) as db:
  event=db.scalar(select(NotificationEvent).where(NotificationEvent.active.is_(True)))
  assert event is not None
  db.add(NotificationReceipt(consumer='user:'+account,event_id=event.event_id,acknowledged_at=int(time.time())));db.commit()
 (ROOT/'.intermediate-state.json').write_text(json.dumps(snapshot()))
 print('PASS: baseline features, private preferences, stable lifetimes, activity, archived photo/thumb and acknowledged event seeded')

elif phase=='verify':
 actual=preserve(json.loads((ROOT/'.intermediate-state.json').read_text()))
 from app import auth,notifications
 from app.db import engine
 from app.models import ConsumptionLog,Product,StockEntry
 with Session(engine,autoflush=False) as db:
  notifications.synchronize(db)
  assert all(row.operation_uuid and len(row.operation_uuid)==36 for row in db.scalars(select(ConsumptionLog)))
  assert all(row.revision==1 for row in db.scalars(select(StockEntry)))
  assert all(row.revision==1 for row in db.scalars(select(Product)))
 preserve(json.loads((ROOT/'.intermediate-state.json').read_text()))
 credentials=json.loads((ROOT/'.synthetic-credentials.json').read_text())
 import httpx
 with httpx.Client(base_url='http://localhost:8099',trust_env=False) as c:
  assert c.get('/api/products',headers={'Cookie':'vorrat_session='+credentials['cookie']}).status_code==200
  assert c.get('/api/products',headers={'Authorization':'Bearer '+credentials['token']}).status_code==200
  assert c.post('/api/auth/login',json={'username':'upgrade-admin','password':credentials['password']}).status_code==200
  assert c.get('/api/auth/preferences').json()['language']=='de'
  assert c.get('/api/auth/preferences').json()['view']=='grouped'
  assert c.get('/api/consumption-log').json()
  assert c.get('/api/activity').json()['items']
  with sqlite3.connect('/data/vorrat.db') as db:
   for (identifier,) in db.execute('SELECT id FROM batch_photos'):
    assert c.get('/api/batch-photos/'+identifier+'/image').status_code==200
    assert c.get('/api/batch-photos/'+identifier+'/thumbnail').status_code==200
  assert c.get('/api/stock/export.csv').status_code==200
 print('PASS: full release-to-baseline-to-candidate migration, identity/session/token preservation, preferences, lifetime/revision/history/media/provenance and notification receipts')
else:raise RuntimeError('unknown synthetic phase')
