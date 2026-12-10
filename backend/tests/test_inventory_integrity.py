"""Raw API tests: no test fixture auto-pinning, no live UUID substitution."""
import json
from sqlalchemy.orm import Session
from sqlalchemy import select
import pytest
from app.models import Product,StockEntry,ConsumptionLog,HouseholdActivity,ShoppingListItem


def pin(kind,row):
    field={'stock':'batch_uuid','product':'product_uuid','shopping':'item_uuid'}[kind]
    return {'X-Vorrat-Objects':json.dumps({f"{kind}:{row['id']}":[row[field],row['revision']]})}


def seed(client,unit='kg'):
    client.auto_preconditions=False
    p=client.post('/api/products',json={'name':'Original','quantity_unit':unit}).json()
    r=client.post('/api/stock',json={'product_id':p['id'],'product_uuid':p['product_uuid'],'product_revision':p['revision'],'amount':4,'expiry_kind':'use_by','best_before_date':'2030-01-02','price':2.5})
    assert r.status_code==201,r.text
    return p,r.json()


@pytest.mark.parametrize('action',['patch','consume','delete','bulk/delete','bulk/consume','bulk/move'])
def test_recycled_stock_identity_never_targets_replacement(client,action):
    p,old=seed(client)
    assert client.delete(f"/api/stock/{old['id']}",headers=pin('stock',old)).status_code==204
    new=client.post('/api/stock',json={'product_id':p['id'],'product_uuid':p['product_uuid'],'product_revision':p['revision'],'amount':7}).json()
    assert new['id']==old['id'] and new['batch_uuid']!=old['batch_uuid']
    if action=='patch':r=client.patch(f"/api/stock/{old['id']}",json={'amount':99},headers=pin('stock',old))
    elif action=='consume':r=client.post(f"/api/stock/{old['id']}/consume",json={'amount':1},headers=pin('stock',old))
    elif action=='delete':r=client.delete(f"/api/stock/{old['id']}",headers=pin('stock',old))
    else:
        location=client.post('/api/locations',json={'name':'Cellar'}).json()
        r=client.post('/api/stock/'+action,json={'entry_ids':[old['id']],'targets':{str(old['id']):[old['batch_uuid'],old['revision']]},'location_id':location['id']},headers={'X-Vorrat-Objects':json.dumps({f"location:{location['id']}":location['location_uuid']})})
    assert r.status_code==409,r.text
    assert client.get('/api/stock').json()[0]['amount']==7


@pytest.mark.parametrize('method,suffix,body',[('PATCH','',{'amount':8}),('POST','/consume',{'amount':1}),('DELETE','',None)])
def test_mutations_require_captured_assertion(client,method,suffix,body):
    _,row=seed(client)
    assert client.request(method,f"/api/stock/{row['id']}"+suffix,json=body).status_code==428
    assert client.get('/api/stock').json()[0]['amount']==4


def test_stale_absolute_edit_and_concurrent_corrections(client):
    _,row=seed(client)
    assert client.post(f"/api/stock/{row['id']}/consume",json={'amount':1},headers=pin('stock',row)).status_code==200
    for payload in [{'amount':10},{'location_id':None}]:
        assert client.patch(f"/api/stock/{row['id']}",json=payload,headers=pin('stock',row)).status_code==409
    current=client.get('/api/stock').json()[0]
    assert current['amount']==3 and current['revision']>row['revision']
    assert client.patch(f"/api/stock/{row['id']}",json={'amount':8},headers=pin('stock',current)).status_code==200
    assert client.patch(f"/api/stock/{row['id']}",json={'amount':9},headers=pin('stock',current)).status_code==409


def test_mixed_bulk_is_atomic_including_activity(client):
    p,one=seed(client)
    two=client.post('/api/stock',json={'product_id':p['id'],'product_uuid':p['product_uuid'],'product_revision':p['revision'],'amount':3}).json()
    assert client.patch(f"/api/stock/{two['id']}",json={'amount':2},headers=pin('stock',two)).status_code==200
    before=client.get('/api/activity').json()
    r=client.post('/api/stock/bulk/delete',json={'entry_ids':[one['id'],two['id']],'targets':{str(x['id']):[x['batch_uuid'],x['revision']] for x in [one,two]}})
    assert r.status_code==409
    assert len(client.get('/api/stock').json())==2
    assert client.get('/api/activity').json()==before


def test_undo_lost_response_replay_and_original_operation_identity(client,db_engine):
    _,row=seed(client)
    result=client.post(f"/api/stock/{row['id']}/consume",json={'amount':4},headers=pin('stock',row)).json()
    path=f"/api/stock/undo/{result['consumption_log_id']}"
    assert client.post(path).status_code==428
    assert client.post(path,headers={'X-Vorrat-Operation':'other'}).status_code==409
    h={'X-Vorrat-Operation':result['operation_uuid']}
    restored=client.post(path,headers=h)
    assert restored.status_code==201,restored.text
    for _ in range(3):assert client.post(path,headers=h).json()==restored.json()
    stock=client.get('/api/stock').json()
    assert len(stock)==1 and stock[0]['amount']==4 and stock[0]['expiry_kind']=='use_by' and stock[0]['price']==2.5
    current=stock[0]
    second=client.post(f"/api/stock/{current['id']}/consume",json={'amount':1},headers=pin('stock',current)).json()
    assert second['consumption_log_id']!=result['consumption_log_id'] and second['operation_uuid']!=result['operation_uuid']
    assert client.post(f"/api/stock/undo/{second['consumption_log_id']}",headers=h).status_code==409
    assert client.get('/api/stock').json()[0]['amount']==3
    with Session(db_engine) as db:
        assert db.get(ConsumptionLog,result['consumption_log_id']).undone
        assert len(db.scalars(select(HouseholdActivity).where(HouseholdActivity.kind=='stock_restored')).all())==1


@pytest.mark.parametrize('target_unit',['pcs','l','g'])
def test_merge_incompatible_units_is_atomic(client,target_unit):
    p,row=seed(client)
    other=client.post('/api/products',json={'name':'Other','quantity_unit':target_unit}).json()
    before=client.get('/api/activity').json()
    r=client.post(f"/api/products/{p['id']}/merge",json={'into_product_id':other['id'],'into_product_uuid':other['product_uuid'],'into_revision':other['revision']},headers=pin('product',p))
    assert r.status_code==409 and r.json()['detail']=='incompatible_units'
    assert client.get('/api/activity').json()==before
    assert client.get('/api/stock').json()[0]['product_id']==p['id']


def test_history_survives_rename_merge_delete_and_undo_rejects_tombstone(client):
    p,row=seed(client)
    used=client.post(f"/api/stock/{row['id']}/consume",json={'amount':4,'reason':'spoiled'},headers=pin('stock',row)).json()
    changed=client.patch(f"/api/products/{p['id']}",json={'name':'Renamed'},headers=pin('product',p)).json()
    assert client.patch(f"/api/products/{p['id']}",json={'quantity_unit':'pcs'},headers=pin('product',changed)).status_code==409
    keeper=client.post('/api/products',json={'name':'Keeper','quantity_unit':'kg'}).json()
    assert client.post(f"/api/products/{p['id']}/merge",json={'into_product_id':keeper['id'],'into_product_uuid':keeper['product_uuid'],'into_revision':keeper['revision']},headers=pin('product',changed)).status_code==200
    assert client.get('/api/consumption-log').json()[0]['product_name']=='Original'
    assert client.post(f"/api/stock/undo/{used['consumption_log_id']}",headers={'X-Vorrat-Operation':used['operation_uuid']}).status_code==409
    assert client.get('/api/products').json()[0]['id']==keeper['id']
    events=client.get('/api/activity',params={'product_uuid':p['product_uuid']}).json()['items']
    assert events and all(e['product_uuid']==p['product_uuid'] for e in events)
    assert client.get('/api/activity',params={'product_id':p['id']}).status_code==428


@pytest.mark.parametrize('field,value',[('low_stock_threshold',0.5),('target_stock_level',2),('default_consume_amount',1)])
def test_unit_edit_rejects_configured_amounts_without_stock(client,field,value):
    client.auto_preconditions=False
    p=client.post('/api/products',json={'name':'Configured',field:value}).json()
    assert client.patch(f"/api/products/{p['id']}",json={'quantity_unit':'kg'},headers=pin('product',p)).status_code==409


def test_shopping_identity_and_parent_are_explicit(client):
    p,_=seed(client)
    assert client.post('/api/shopping-list',json={'product_id':p['id']}).status_code in {400,428}
    body={'product_id':p['id'],'product_uuid':p['product_uuid'],'product_revision':p['revision']}
    item=client.post('/api/shopping-list',json=body).json()
    assert client.delete(f"/api/shopping-list/{item['id']}",headers=pin('shopping',item)).status_code==204
    new=client.post('/api/shopping-list',json=body).json()
    assert new['id']==item['id'] and new['item_uuid']!=item['item_uuid']
    assert client.patch(f"/api/shopping-list/{item['id']}",json={'done':True},headers=pin('shopping',item)).status_code==409
    assert not client.get('/api/shopping-list').json()[0]['done']


def test_undo_rejects_recycled_location_identity(client):
    p,row=seed(client)
    location=client.post('/api/locations',json={'name':'Old shelf'}).json()
    r=client.patch(f"/api/stock/{row['id']}",json={'location_id':location['id']},headers={'X-Vorrat-Objects':json.dumps({f"stock:{row['id']}":[row['batch_uuid'],row['revision']],f"location:{location['id']}":location['location_uuid']})});assert r.status_code==200
    current=client.get('/api/stock').json()[0]
    used=client.post(f"/api/stock/{row['id']}/consume",json={'amount':4},headers=pin('stock',current)).json()
    assert client.delete(f"/api/locations/{location['id']}",headers={'X-Vorrat-Objects':json.dumps({f"location:{location['id']}":location['location_uuid']})}).status_code==204
    replacement=client.post('/api/locations',json={'name':'Unrelated shelf'}).json()
    assert replacement['id']==location['id']
    r=client.post(f"/api/stock/undo/{used['consumption_log_id']}",headers={'X-Vorrat-Operation':used['operation_uuid']})
    assert r.status_code==409 and r.json()['detail']=='undo_location_changed'
    assert client.get('/api/stock').json()==[]


def test_deleted_history_and_archived_photo_survive(client):
    import base64
    p,row=seed(client)
    image=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAEUlEQVR4nGP4z8AARwgWXg4ArpMP8aaUSCMAAAAASUVORK5CYII=')
    photo=client.post(f"/api/stock/{row['id']}/photos",headers={'X-Vorrat-Batch':row['batch_uuid']},files={'file':('fixture.png',image,'image/png')}).json()
    used=client.post(f"/api/stock/{row['id']}/consume",json={'amount':4,'reason':'spoiled'},headers=pin('stock',row)).json()
    assert client.delete(f"/api/products/{p['id']}",headers=pin('product',p)).status_code==204
    history=client.get('/api/consumption-log').json()
    assert len(history)==1 and history[0]['product_name']=='Original' and history[0]['quantity_unit']=='kg'
    assert client.get(photo['url']).status_code==200
    assert client.get(photo['thumbnail_url']).status_code==200
    assert client.get('/api/consumption-log/export.csv').text.count('Original')==1
    assert client.post(f"/api/stock/undo/{used['consumption_log_id']}",headers={'X-Vorrat-Operation':used['operation_uuid']}).status_code==409


def test_stale_ocr_confirmation_preserves_all_current_fields(client):
    _,old=seed(client)
    assert client.patch(f"/api/stock/{old['id']}",json={'amount':3},headers=pin('stock',old)).status_code==200
    headers=pin('stock',old)|{'X-Vorrat-Batch':old['batch_uuid']}
    r=client.patch(f"/api/stock/{old['id']}/expiry-confirmation",headers=headers,json={'batch_uuid':old['batch_uuid'],'previous_date':'2030-01-02','previous_kind':'use_by','date':'2031-02-03','date_kind':'best_before','source':'ocr','confirmed':True,'updates':{'amount':4}})
    assert r.status_code==409,r.text
    current=client.get('/api/stock').json()[0]
    assert current['amount']==3 and current['best_before_date']=='2030-01-02' and current['expiry_kind']=='use_by'


@pytest.mark.parametrize('action',['patch','delete','merge','stock','shopping'])
def test_product_numeric_replacement_cannot_accept_stale_intent(client,db_engine,action):
    p,_=seed(client)
    # Model an externally replaced numeric row. Supported catalog deletion
    # retains tombstones, but assertions must remain safe even with ID reuse.
    import uuid
    with Session(db_engine) as db:
        product=db.get(Product,p['id']);product.product_uuid=str(uuid.uuid4());product.name='Replacement';db.commit()
    if action=='patch':r=client.patch(f"/api/products/{p['id']}",json={'name':'Wrong'},headers=pin('product',p))
    elif action=='delete':r=client.delete(f"/api/products/{p['id']}",headers=pin('product',p))
    elif action=='merge':
        target=client.post('/api/products',json={'name':'Target','quantity_unit':'kg'}).json()
        r=client.post(f"/api/products/{p['id']}/merge",json={'into_product_id':target['id'],'into_product_uuid':target['product_uuid'],'into_revision':target['revision']},headers=pin('product',p))
    else:
        path='/api/stock' if action=='stock' else '/api/shopping-list'
        r=client.post(path,json={'product_id':p['id'],'product_uuid':p['product_uuid'],'product_revision':p['revision'],'amount':1})
    assert r.status_code==409,r.text
    assert client.get(f"/api/products/{p['id']}").json()['name']=='Replacement'


def test_original_v131_upgrade_preserves_rows_and_marks_legacy_provenance_unknown(tmp_path):
    import sqlite3
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    path=tmp_path/'v131.db';cfg=Config(str(Path(__file__).resolve().parents[1]/'alembic.ini'));cfg.attributes['db_url']='sqlite:///'+str(path)
    command.upgrade(cfg,'a52a8abe125b')
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO products(id,name,quantity_unit) VALUES(1,'Kept','kg')")
        db.execute("INSERT INTO locations(id,name) VALUES(1,'Kept shelf')")
        db.execute("INSERT INTO stock_entries(product_id,location_id,amount) VALUES(1,1,1.5)")
        db.execute("INSERT INTO shopping_list_items(product_id,amount,done) VALUES(1,2.5,0)")
        db.execute("INSERT INTO consumption_log(product_id,amount,reason,quantity_unit,created_at) VALUES(1,0.5,'used','kg','2026-01-02 03:04:05')")
        before={table:db.execute('SELECT * FROM '+table).fetchall() for table in ('products','locations','stock_entries','shopping_list_items','consumption_log')}
    command.upgrade(cfg,'head')
    with sqlite3.connect(path) as db:
        for table,rows in before.items():
            migrated=db.execute('SELECT * FROM '+table).fetchall()
            assert [r[:len(rows[0])] for r in migrated]==rows
        identities=db.execute('SELECT operation_uuid,product_uuid,product_name_snapshot,undone,restored_batch_uuid,undo_location_uuid FROM consumption_log').fetchall()
        assert len(identities[0][0])==36 and identities[0][1:]==(None,None,0,None,None)
        assert db.execute('SELECT product_uuid FROM household_activity').fetchall()==[(None,)]
        assert len(db.execute('SELECT location_uuid FROM locations').fetchone()[0])==36
        assert len(db.execute('SELECT item_uuid FROM shopping_list_items').fetchone()[0])==36
        assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
    command.upgrade(cfg,'head')
    with sqlite3.connect(path) as db:assert db.execute('SELECT operation_uuid,product_uuid,product_name_snapshot,undone,restored_batch_uuid,undo_location_uuid FROM consumption_log').fetchall()==identities
