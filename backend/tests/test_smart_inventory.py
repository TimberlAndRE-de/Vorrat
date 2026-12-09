from datetime import date,timedelta
from concurrent.futures import ThreadPoolExecutor
import json
import subprocess
import time
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import select,event,func,create_engine
from sqlalchemy.orm import Session,sessionmaker

from app import auth,ocr,notifications
from app.date_candidates import parse_dates
from app.gs1 import interpret
from app.models import NotificationEvent,NotificationState,NotificationReceipt,StockEntry,Product,AppSettings
from app.db import Base,get_db
from app.main import app
from test_batch_photos import stock,upload,PNG_BYTES
from test_family_activity import member,login


@pytest.mark.parametrize('text,expected',[
    ('MHD 29.02.2028','2028-02-29'),('Best before 31.12.28','2028-12-31'),
    ('2028-05-04','2028-05-04'),('MHD 4. März 2028','2028-03-04'),
    ('Best before May 12, 2028','2028-05-12'),('Best before 12 December 2028','2028-12-12'),
    ('Use by 12/31/2028','2028-12-31'),('Mindestens haltbar 1.1.28','2028-01-01'),
])
def test_german_and_english_dates(text,expected):
    assert expected in {row['date'] for row in parse_dates(text)}


@pytest.mark.parametrize('text',['31.02.2028','29.02.2027','00.12.2028','12.13.2028','2028-02-30','LOT 12345678901234'])
def test_invalid_dates_do_not_become_candidates(text):
    assert parse_dates(text)==[]


@pytest.mark.parametrize('text',['MHD 02/2028','Best before March 2028','2028-02'])
def test_month_precision_never_invents_a_day(text):
    rows=parse_dates(text);assert rows and all(row['day'] is None and row['date'] is None and row['precision']=='month' for row in rows)


def test_ambiguous_dates_and_label_semantics():
    rows=parse_dates('MFG 01.01.2028\nMHD 02/03/2028\nUse by 10.04.2028\nLOT 12.05.2028\nEXP 12.06.2028')
    assert any(r['kind']=='production' and not r['selectable'] for r in rows)
    assert {r['date'] for r in rows if r['ambiguous']}=={'2028-03-02','2028-02-03'}
    assert any(r['kind']=='use_by' for r in rows) and any(r['kind']=='expiration' for r in rows)
    assert any(r['kind']=='lot' and not r['selectable'] for r in rows)


@pytest.mark.parametrize('code',['(01)04006381333931(15)280229(10)LOT-1',']d201040063813339311528022910LOT-1',']C1010400638133393115280229\x1d10LOT-1'])
def test_explicit_gs1_dates_and_lot(code):
    parsed=interpret(code);assert parsed['structured'] and parsed['barcode']=='4006381333931'
    assert parsed['lot']=='LOT-1' and parsed['candidates'][0]['date']=='2028-02-29'


@pytest.mark.parametrize('code',['4006381333931','012345678905','https://example.invalid/2028-02-29','random QR data'])
def test_ordinary_barcodes_and_qr_never_imply_expiry(code):
    assert interpret(code)=={'structured':False,'barcode':code,'candidates':[],'lot':None}


def test_gs1_month_precision_production_and_invalid_structures():
    result=interpret('(01)04006381333931(11)280101(17)280200')
    assert result['candidates'][0]['kind']=='production' and not result['candidates'][0]['selectable']
    assert result['candidates'][1]['date'] is None and result['candidates'][1]['kind']=='expiration'
    for code in ('(01)04006381333932(15)280229','(01)04006381333931(15)270229','(01)04006381333931(99)anything'):
        with pytest.raises(HTTPException):interpret(code)


def test_gs1_local_aliases_and_ambiguity(client):
    original=client.post('/api/products',json={'name':'UPC equivalent','barcode':'4006381333931'}).json()
    response=client.post('/api/barcode/interpret',json={'code':'(01)04006381333931(15)280229'})
    assert response.status_code==200 and response.json()['barcode']==original['barcode']
    client.post('/api/products',json={'name':'Ambiguous GTIN','barcode':'04006381333931'})
    assert client.post('/api/barcode/interpret',json={'code':'(01)04006381333931(15)280229'}).status_code==409


def confirm_body(entry,**updates):
    return {'batch_uuid':entry['batch_uuid'],'previous_date':entry['best_before_date'],
        'previous_kind':entry['expiry_kind'],'date':'2028-02-29','date_kind':'use_by','source':'ocr','confirmed':True,**updates}


def test_ocr_is_private_read_only_and_requires_confirmation(client,monkeypatch):
    _,entry=stock(client)
    monkeypatch.setattr(ocr,'recognize',lambda *_:{'candidates':parse_dates('Use by 29.02.2028')})
    path=f"/api/stock/{entry['id']}"
    history=client.get('/api/activity').json()['items']
    result=client.post(path+'/ocr',files={'file':('label.png',PNG_BYTES,'image/png')},headers={'X-Vorrat-Batch':entry['batch_uuid']})
    assert result.status_code==200 and result.json()['candidates'][0]['date']=='2028-02-29'
    assert client.get('/api/stock').json()[0]['best_before_date'] is None
    assert client.get('/api/activity').json()['items']==history
    assert client.post(path+'/ocr',files={'file':('label.png',PNG_BYTES,'image/png')}).status_code==428
    assert client.post(path+'/ocr',files={'file':('label.png',PNG_BYTES,'image/png')},headers={'X-Vorrat-Batch':str(uuid.uuid4())}).status_code==409
    assert client.patch(path+'/expiry-confirmation',json=confirm_body(entry,confirmed=False),headers={'X-Vorrat-Batch':entry['batch_uuid']}).status_code==422
    confirmed=client.patch(path+'/expiry-confirmation',json=confirm_body(entry,updates={'amount':3}),headers={'X-Vorrat-Batch':entry['batch_uuid']})
    assert confirmed.status_code==200
    current=client.get('/api/stock').json()[0];assert current['amount']==3 and current['expiry_kind']=='use_by'
    event=client.get('/api/activity',params={'kind':'stock_expiry_changed'}).json()['items'][0]
    assert event['source']=='ocr_confirmed' and event['actor_name']=='administrator'
    assert client.patch(path+'/expiry-confirmation',json=confirm_body(entry,date='2029-01-01'),headers={'X-Vorrat-Batch':entry['batch_uuid']}).status_code==409
    consumed=client.post(path+'/consume',json={'amount':3}).json()
    restored=client.post('/api/stock/undo/'+str(consumed['consumption_log_id'])).json()
    assert restored['expiry_kind']=='use_by' and restored['best_before_date']=='2028-02-29'


def test_draft_ocr_does_not_store_images_or_mutate_inventory(client,monkeypatch,tmp_path):
    monkeypatch.setattr(ocr,'recognize',lambda *_:{'candidates':parse_dates('MHD 02/2028')})
    user=client.get('/api/auth/session').json()['user'];draft=uuid.uuid4().hex
    headers={'X-Vorrat-Account':user['account_id'],'X-Vorrat-Draft':draft}
    result=client.post('/api/ocr/expiry-label',files={'file':('private.png',PNG_BYTES,'image/png')},headers=headers)
    assert result.status_code==200 and result.json()['draft_uuid']==draft
    assert result.json()['candidates'][0]['date'] is None
    assert client.get('/api/stock').json()==[] and not list((tmp_path/'uploads').iterdir())
    assert client.post('/api/ocr/expiry-label',files={'file':('x.png',PNG_BYTES,'image/png')},headers=headers|{'X-Vorrat-Account':str(uuid.uuid4())}).status_code==409


def test_photo_ocr_cannot_read_another_batch_and_confirm_failure_rolls_back(client,monkeypatch,db_engine):
    product,entry=stock(client);_,other=stock(client,product);photo=upload(client,entry).json()
    monkeypatch.setattr(ocr,'recognize',lambda *_:{'candidates':[]})
    assert client.post(f"/api/stock/{other['id']}/photos/{photo['id']}/ocr",headers={'X-Vorrat-Batch':other['batch_uuid']}).status_code==404
    def reject(connection,cursor,statement,params,context,many):
        if statement.startswith('INSERT INTO household_activity'):raise RuntimeError('audit failed')
    event.listen(db_engine,'before_cursor_execute',reject)
    try:
        with pytest.raises(RuntimeError,match='audit failed'):
            client.patch(f"/api/stock/{entry['id']}/expiry-confirmation",json=confirm_body(entry),headers={'X-Vorrat-Batch':entry['batch_uuid']})
    finally:event.remove(db_engine,'before_cursor_execute',reject)
    assert all(row['best_before_date'] is None for row in client.get('/api/stock').json())


def test_ocr_unavailable_limits_busy_timeout_and_malformed_worker_result(monkeypatch,tmp_path):
    monkeypatch.setattr(ocr.shutil,'which',lambda _:None)
    with pytest.raises(HTTPException) as unavailable:ocr.recognize(PNG_BYTES,'image/png')
    assert unavailable.value.status_code==503
    with pytest.raises(HTTPException) as too_large:ocr.recognize(b'x'*(10*1024*1024+1),'image/png')
    assert too_large.value.status_code==413
    monkeypatch.setattr(ocr.shutil,'which',lambda _:'/usr/bin/tesseract')
    class Process:
        killed=False
        def wait(self,timeout=None):
            if timeout:raise subprocess.TimeoutExpired('private-input',timeout)
            return -9
        def kill(self):self.killed=True
    process=Process();monkeypatch.setattr(ocr.subprocess,'Popen',lambda *_,**__:process)
    with pytest.raises(HTTPException) as timeout:ocr.recognize(PNG_BYTES,'image/png')
    assert timeout.value.status_code==408 and process.killed
    assert ocr._slots.acquire(False)
    try:
        with pytest.raises(HTTPException) as busy:ocr.recognize(PNG_BYTES,'image/png')
        assert busy.value.status_code==429
    finally:ocr._slots.release()


def enable(client):
    assert client.patch('/api/settings',json={'notifications_enabled':True}).status_code==200
    assert client.patch('/api/auth/notification-preferences',json={'enabled':True}).status_code==200


def test_new_endpoints_require_identity_and_keep_tokens_separate(client):
    client.cookies.clear()
    for path in ('/api/notification-events','/api/notification-summary','/api/auth/notification-preferences'):
        assert client.get(path).status_code==401
    assert client.post('/api/ocr/expiry-label',files={'file':('x.png',PNG_BYTES,'image/png')}).status_code==401
    assert client.post('/api/barcode/interpret',json={'code':'4006381333931'}).status_code==401


def test_ocr_missing_output_is_safe_unavailable(monkeypatch):
    monkeypatch.setattr(ocr.shutil,'which',lambda _: '/usr/bin/tesseract')
    class Process:
        def wait(self,**_):return 0
    monkeypatch.setattr(ocr.subprocess,'Popen',lambda *_,**__:Process())
    with pytest.raises(HTTPException) as unavailable:ocr.recognize(PNG_BYTES,'image/png')
    assert unavailable.value.status_code==503


def test_n8n_example_separates_credentials_and_acknowledges_after_delivery():
    from pathlib import Path
    workflow=json.loads((Path(__file__).parents[2]/'docs/examples/n8n-notification-events.json').read_text())
    assert workflow['active'] is False
    nodes={node['id']:node for node in workflow['nodes']}
    assert 'credentials' not in nodes['deliver']
    assert nodes['feed']['credentials']==nodes['ack']['credentials']
    assert workflow['connections'][nodes['deliver']['name']]['main'][0][0]['node']==nodes['ack']['name']
    for key in ('feed','deliver','ack'):
        assert nodes[key]['parameters']['options']['redirect']['redirect']['followRedirects'] is False
        assert not nodes[key].get('continueOnFail',False)
    assert 'Idempotency-Key' in json.dumps(nodes['deliver'])


def test_notification_episodes_deduplicate_rearm_and_preserve_receipts(client,db_engine,monkeypatch):
    monkeypatch.setattr(notifications,'today',lambda:date(2028,2,20))
    product,entry=stock(client)
    client.patch(f"/api/products/{product['id']}",json={'low_stock_threshold':3})
    client.patch(f"/api/stock/{entry['id']}",json={'best_before_date':'2028-02-22'})
    assert client.get('/api/notification-events').json()['items']==[]
    enable(client)
    items=client.get('/api/notification-events').json()['items'];assert {row['kind'] for row in items}=={'expiring','low_stock'}
    ids={row['event_id'] for row in items}
    assert {row['event_id'] for row in client.get('/api/notification-events').json()['items']}==ids
    with Session(db_engine) as db:assert db.scalar(select(func.count()).select_from(NotificationEvent))==2
    for identifier in ids:
        assert client.post('/api/notification-events/'+identifier+'/ack').status_code==204
        assert client.post('/api/notification-events/'+identifier+'/ack').status_code==204
    assert client.get('/api/notification-events').json()['items']==[]
    # A restock is meaningful even if intermediate inventory changes happen
    # between scheduled pulls. It rearms low-stock once, never on a restart.
    client.post('/api/stock',json={'product_id':product['id'],'amount':1})
    client.post(f"/api/stock/{entry['id']}/consume",json={'amount':0.5})
    rearmed=client.get('/api/notification-events').json()['items'];assert len(rearmed)==1 and rearmed[0]['kind']=='low_stock'
    assert rearmed[0]['event_id'] not in ids
    monkeypatch.setattr(notifications,'today',lambda:date(2028,2,23))
    expired=client.get('/api/notification-events').json()['items'];assert any(row['kind']=='expired' for row in expired)
    summary=client.get('/api/notification-summary').json();assert summary['timezone']=='UTC' and summary['date']=='2028-02-23'
    assert any(row['kind']=='expired' and row['date']=='2028-02-22' for row in summary['items'])


def test_notification_personal_isolation_threshold_changes_and_token_permissions(client,monkeypatch):
    monkeypatch.setattr(notifications,'today',lambda:date(2028,1,1))
    person=member(client);product,entry=stock(client)
    client.patch(f"/api/products/{product['id']}",json={'low_stock_threshold':3})
    enable(client)
    initial=client.get('/api/notification-events').json()['items'][0]
    token=client.post('/api/auth/tokens',json={'name':'n8n notifications','scopes':['notifications:read','notifications:ack'],'expires_at':int(time.time())+3600}).json()
    login(client,person['username'])
    assert client.get('/api/auth/notification-preferences').json()['enabled'] is False
    assert client.get('/api/notification-events').json()['items']==[]
    client.patch('/api/auth/notification-preferences',json={'enabled':True,'low_stock':False})
    assert client.get('/api/notification-events').json()['items']==[]
    client.patch('/api/auth/notification-preferences',json={'low_stock':True})
    assert client.get('/api/notification-events').json()['items'][0]['event_id']==initial['event_id']
    assert client.post('/api/notification-events/'+initial['event_id']+'/ack',headers={'X-CSRF-Token':''}).status_code==403
    client.cookies.clear();headers={'Authorization':'Bearer '+token['secret']}
    assert client.get('/api/notification-events',headers=headers).json()['items'][0]['event_id']==initial['event_id']
    assert client.post('/api/notification-events/'+initial['event_id']+'/ack',headers=headers).status_code==204
    assert client.get('/api/notification-events',headers=headers).json()['items']==[]
    for path in ('/api/auth/notification-preferences','/api/auth/preferences','/api/auth/users','/api/stock','/api/batch-photos/'+'a'*32+'/image'):
        assert client.get(path,headers=headers).status_code==403
    assert client.patch('/api/settings',json={'notifications_enabled':False},headers=headers).status_code==403
    login(client)
    assert client.get('/api/notification-events').json()['items'][0]['event_id']==initial['event_id']
    client.patch(f"/api/products/{product['id']}",json={'low_stock_threshold':4})
    changed=client.get('/api/notification-events').json()['items'][0];assert changed['event_id']!=initial['event_id']
    assert client.delete('/api/auth/tokens/'+str(token['id'])).status_code==204
    client.cookies.clear();assert client.get('/api/notification-events',headers=headers).status_code==401


def test_concurrent_event_materialization_and_restart_persistence(client,tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'notify.db'),connect_args={'check_same_thread':False,'timeout':15})
    Base.metadata.create_all(engine);factory=sessionmaker(bind=engine,expire_on_commit=False)
    with factory() as db:
        db.add(Product(name='Shared',low_stock_threshold=2));db.add(AppSettings(id=1,notifications_enabled=True));db.commit()
    client.patch('/api/auth/notification-preferences',json={'enabled':True})
    def dependency():
        with factory() as db:yield db
    previous=app.dependency_overrides[get_db];app.dependency_overrides[get_db]=dependency
    try:
        with ThreadPoolExecutor(2) as pool:responses=list(pool.map(lambda _:client.get('/api/notification-events'),range(2)))
        assert all(r.status_code==200 for r in responses)
        identifier=responses[0].json()['items'][0]['event_id'];assert responses[1].json()['items'][0]['event_id']==identifier
        assert client.post('/api/notification-events/'+identifier+'/ack').status_code==204
        engine.dispose()
        assert client.get('/api/notification-events').json()['items']==[]
        with factory() as db:assert db.scalar(select(func.count()).select_from(NotificationEvent))==1
    finally:app.dependency_overrides[get_db]=previous;engine.dispose()


def test_read_and_ack_scopes_are_independent(client):
    read=client.post('/api/auth/tokens',json={'name':'read','scopes':['notifications:read'],'expires_at':int(time.time())+3600}).json()['secret']
    ack=client.post('/api/auth/tokens',json={'name':'ack','scopes':['notifications:ack'],'expires_at':int(time.time())+3600}).json()['secret']
    client.cookies.clear()
    read_headers={'Authorization':'Bearer '+read};ack_headers={'Authorization':'Bearer '+ack}
    assert client.get('/api/notification-events',headers=read_headers).status_code==200
    assert client.post('/api/notification-events/'+'a'*32+'/ack',headers=read_headers).status_code==403
    assert client.get('/api/notification-events',headers=ack_headers).status_code==403
    assert client.post('/api/notification-events/'+'a'*32+'/ack',headers=ack_headers).status_code==404
    assert client.post('/api/ocr/expiry-label',files={'file':('x.png',PNG_BYTES,'image/png')},headers=read_headers).status_code==403
