"""Captured destination/target intent. Deliberately disable automatic test pinning."""
import json
import sqlite3
import pytest
from alembic import command
from alembic.config import Config
from pathlib import Path


def headers(*pairs):
    return {'X-Vorrat-Objects': json.dumps(dict(pairs))}


def named(kind, row):
    return f"{kind}:{row['id']}", row[f'{kind}_uuid']


def stock(row):
    return f"stock:{row['id']}", [row['batch_uuid'], row['revision']]


def setup(client):
    client.auto_preconditions = False
    p = client.post('/api/products', json={'name':'Original'}).json()
    body = {'product_id':p['id'], 'product_uuid':p['product_uuid'], 'product_revision':p['revision'], 'amount':2}
    one = client.post('/api/stock', json=body).json()
    two = client.post('/api/stock', json=body).json()
    return p, body, one, two


def replace(client, kind):
    path = '/api/locations' if kind == 'location' else '/api/categories'
    old = client.post(path, json={'name':'Old'}).json()
    assert client.delete(f"{path}/{old['id']}", headers=headers(named(kind,old))).status_code == 204
    new = client.post(path, json={'name':'Replacement'}).json()
    assert new['id'] == old['id'] and new[f'{kind}_uuid'] != old[f'{kind}_uuid']
    return old, new


@pytest.mark.parametrize('operation', ['create','patch','bulk','ocr'])
def test_stale_destination_rejects_without_any_partial_mutation(client, operation):
    p, body, one, two = setup(client)
    old, new = replace(client,'location')
    before = client.get('/api/stock').json()
    activity = client.get('/api/activity').json()
    intent = headers(stock(one), named('location',old))
    if operation == 'create':
        r = client.post('/api/stock', json=body|{'location_id':old['id']}, headers=intent)
    elif operation == 'patch':
        r = client.patch(f"/api/stock/{one['id']}", json={'location_id':old['id'],'amount':99}, headers=intent)
    elif operation == 'bulk':
        r = client.post('/api/stock/bulk/move', json={'entry_ids':[one['id'],two['id']], 'targets':{str(x['id']):[x['batch_uuid'],x['revision']] for x in [one,two]}, 'location_id':old['id']}, headers=intent)
    else:
        r = client.patch(f"/api/stock/{one['id']}/expiry-confirmation", json={'batch_uuid':one['batch_uuid'],'previous_date':None,'previous_kind':'best_before','date':'2032-02-20','date_kind':'use_by','source':'ocr','confirmed':True,'updates':{'location_id':old['id'],'amount':99}}, headers=intent|{'X-Vorrat-Batch':one['batch_uuid']})
    assert r.status_code == 409 and r.json()['detail'] == 'object_lifetime_changed', r.text
    assert client.get('/api/stock').json() == before
    assert client.get('/api/activity').json() == activity
    assert client.get('/api/locations').json() == [new]


@pytest.mark.parametrize('operation', ['create','patch','bulk'])
@pytest.mark.parametrize('assertion,status', [(None,428),([],400),(123,400),('wrong',409)])
def test_missing_or_invalid_destination_is_controlled(client,operation,assertion,status):
    _, body, one, two = setup(client)
    dest=client.post('/api/locations',json={'name':'Destination'}).json()
    pairs=[stock(one)]
    if assertion is not None:pairs.append((f"location:{dest['id']}",assertion))
    intent=headers(*pairs)
    before=client.get('/api/stock').json()
    if operation=='create':r=client.post('/api/stock',json=body|{'location_id':dest['id']},headers=intent)
    elif operation=='patch':r=client.patch(f"/api/stock/{one['id']}",json={'location_id':dest['id'],'amount':99},headers=intent)
    else:r=client.post('/api/stock/bulk/move',json={'entry_ids':[one['id'],two['id']],'targets':{str(x['id']):[x['batch_uuid'],x['revision']] for x in [one,two]},'location_id':dest['id']},headers=intent)
    assert r.status_code==status,r.text
    assert client.get('/api/stock').json()==before


def test_fresh_destinations_null_omission_rename_and_atomic_source_failure(client):
    _, body, one, two=setup(client)
    dest=client.post('/api/locations',json={'name':'Fresh'}).json()
    intent=headers(named('location',dest))
    renamed=client.patch(f"/api/locations/{dest['id']}",json={'name':'Renamed'},headers=intent)
    assert renamed.status_code==200 and renamed.json()['location_uuid']==dest['location_uuid']
    r=client.post('/api/stock',json=body|{'location_id':dest['id']},headers=intent)
    assert r.status_code==201 and r.json()['location_uuid']==dest['location_uuid']
    payload={'entry_ids':[one['id'],two['id']], 'targets':{str(x['id']):[x['batch_uuid'],x['revision']] for x in [one,two]},'location_id':dest['id']}
    invalid=payload|{'targets':payload['targets']|{str(two['id']):[two['batch_uuid'],99]}}
    before=client.get('/api/stock').json(); activity=client.get('/api/activity').json()
    assert client.post('/api/stock/bulk/move',json=invalid,headers=intent).status_code==409
    assert client.get('/api/stock').json()==before and client.get('/api/activity').json()==activity
    r=client.post('/api/stock/bulk/move',json=payload,headers=intent)
    assert r.status_code==200 and r.json()['moved']==2
    for current in r.json()['entries']:
        assert current['location_uuid']==dest['location_uuid']
        unchanged=client.patch(f"/api/stock/{current['id']}",json={'amount':3},headers=headers(stock(current)))
        assert unchanged.status_code==200 and unchanged.json()['location_id']==dest['id']
        cleared=client.patch(f"/api/stock/{current['id']}",json={'location_id':None},headers=headers(stock(unchanged.json())))
        assert cleared.status_code==200 and cleared.json()['location_uuid'] is None
    assert client.post('/api/stock',json=body|{'location_id':None}).status_code==201
    assert client.delete(f"/api/locations/{dest['id']}",headers=intent).status_code==409


@pytest.mark.parametrize('kind',['location','category'])
@pytest.mark.parametrize('method',['PATCH','DELETE'])
def test_named_edit_delete_cannot_target_replacement(client,kind,method):
    setup(client);old,new=replace(client,kind)
    path=f"/api/{'locations' if kind=='location' else 'categories'}/{old['id']}"
    for intent,status in [(headers(),428),(headers(named(kind,old)),409)]:
        r=client.request(method,path,headers=intent,**({'json':{'name':'Corrupted'}} if method=='PATCH' else {}))
        assert r.status_code==status,r.text
    r=client.request(method,path,headers=headers(named(kind,new)),**({'json':{'name':'Fresh edit'}} if method=='PATCH' else {}))
    assert r.status_code==(200 if method=='PATCH' else 204),r.text


@pytest.mark.parametrize('kind',['location','category'])
def test_product_and_shopping_references_pin_directly_related_targets(client,kind):
    p,_,_,_=setup(client);old,new=replace(client,kind)
    field='default_location_id' if kind=='location' else 'category_id'
    product_intent=(f"product:{p['id']}",[p['product_uuid'],p['revision']])
    for intent,status in [(headers(),428),(headers(named(kind,old)),409),(headers(named(kind,new)),201)]:
        r=client.post('/api/products',json={'name':'New product',field:new['id']},headers=intent)
        assert r.status_code==status,r.text
    for dest,status in [(old,409),(new,200)]:
        r=client.patch(f"/api/products/{p['id']}",json={field:dest['id']},headers=headers(product_intent,named(kind,dest)))
        assert r.status_code==status,r.text
    if kind=='category':
        item=client.post('/api/shopping-list',json={'name':'Free text'}).json()
        for dest,status in [(old,409),(new,201)]:
            assert client.post('/api/shopping-list',json={'name':'Other','category_id':dest['id']},headers=headers(named(kind,dest))).status_code==status
        item_intent=(f"shopping:{item['id']}",[item['item_uuid'],item['revision']])
        for dest,status in [(old,409),(new,200)]:
            r=client.patch(f"/api/shopping-list/{item['id']}",json={'category_id':dest['id']},headers=headers(item_intent,named(kind,dest)))
            assert r.status_code==status,r.text


def test_csv_resolves_names_transactionally_without_browser_reference_assertions(client):
    setup(client)
    old,new=replace(client,'location')
    r=client.post('/api/stock/import.csv',content='product_name,amount,location\nCSV product,2,Replacement\nSecond,3,CSV new shelf\n',headers={'Content-Type':'text/csv'})
    assert r.status_code==200,r.text
    assert r.json()['imported']==2,r.text
    rows=client.get('/api/stock').json()
    assert next(x for x in rows if x['product_name']=='CSV product')['location_uuid']==new['location_uuid']
    assert 'CSV new shelf' in {x['name'] for x in client.get('/api/locations').json()}


def test_category_uuid_upgrade_from_package_a_is_additive_and_repeatable(tmp_path):
    path=tmp_path/'package-a.db';cfg=Config(str(Path(__file__).resolve().parents[1]/'alembic.ini'));cfg.attributes['db_url']='sqlite:///'+str(path)
    command.upgrade(cfg,'e020260001')
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO categories(id,name) VALUES(7,'Existing')")
        db.execute("INSERT INTO products(id,name,quantity_unit,category_id) VALUES(8,'Kept','pcs',7)")
        before=db.execute('SELECT * FROM products').fetchall()
    command.upgrade(cfg,'head')
    with sqlite3.connect(path) as db:
        identity=db.execute('SELECT category_uuid FROM categories WHERE id=7').fetchone()[0]
        assert len(identity)==36 and db.execute('SELECT * FROM products').fetchall()==before
        assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok' and db.execute('PRAGMA foreign_key_check').fetchall()==[]
    command.upgrade(cfg,'head')
    with sqlite3.connect(path) as db:assert db.execute('SELECT category_uuid FROM categories WHERE id=7').fetchone()[0]==identity
