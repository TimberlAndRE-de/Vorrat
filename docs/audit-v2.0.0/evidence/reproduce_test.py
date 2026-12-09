"""Audit probes assert baseline defects, NOT desired application behavior.
Run with existing synthetic fixtures: PYTHONPATH=/src:/src/tests pytest -p conftest ...
Never run these against production. No application files are patched.
"""
import asyncio
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter

import httpx
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app import off_client
from app.db import Base
from app.models import Product
from app.routers import products
from app.schemas import ProductCreate
from test_batch_photos import stock
from test_batch_photos import upload
from test_family_activity import member, login
from test_smart_inventory import enable


def evidence(case, **data):
    with Path(os.environ['AUDIT_OUTPUT']).open('a') as stream:
        stream.write(json.dumps({'case': case, **data}, sort_keys=True) + '\n')


@pytest.mark.parametrize('operation', ['patch', 'consume', 'delete'])
def test_stale_batch_id_targets_replacement(client, operation):
    first, old = stock(client)
    assert client.post(f"/api/stock/{old['id']}/consume", json={'amount': 2}).status_code == 200
    second, new = stock(client)
    assert old['id'] == new['id'] and old['batch_uuid'] != new['batch_uuid']
    headers = {'X-Vorrat-Batch': old['batch_uuid']}
    endpoint = f"/api/stock/{old['id']}"
    if operation == 'patch':
        response = client.patch(endpoint, json={'amount': 9}, headers=headers)
    elif operation == 'consume':
        response = client.post(endpoint + '/consume', json={'amount': 1}, headers=headers)
    else:
        response = client.delete(endpoint, headers=headers)
    assert response.status_code in {200, 204}
    remaining = client.get('/api/stock').json()
    evidence('stale_batch_' + operation, same_numeric_id=True, different_uuid=True,
             stale_uuid_header_ignored=True, status=response.status_code,
             replacement_amount=remaining[0]['amount'] if remaining else None)


def test_stale_undo_id_undoes_different_consumption(client):
    _, entry = stock(client)
    old = client.post(f"/api/stock/{entry['id']}/consume", json={'amount': 1}).json()['consumption_log_id']
    restored = client.post('/api/stock/undo/' + str(old)).json()
    new = client.post(f"/api/stock/{restored['id']}/consume", json={'amount': 1}).json()['consumption_log_id']
    assert old == new
    replay = client.post('/api/stock/undo/' + str(old))
    assert replay.status_code == 201
    evidence('stale_undo', log_id_reused=True, stale_retry_status=201)


def test_stale_quantity_overwrites_consumption(client):
    _, entry = stock(client)
    assert client.post(f"/api/stock/{entry['id']}/consume", json={'amount': 1}).status_code == 200
    result = client.patch(f"/api/stock/{entry['id']}", json={'amount': entry['amount'], 'price': 2})
    assert result.status_code == 200 and result.json()['amount'] == 2
    evidence('lost_update', original=2, after_other_member_consumed=1, stale_form_saved=2)


def test_merge_silently_combines_incompatible_units(client):
    source = client.post('/api/products', json={'name': 'Synthetic bulk', 'quantity_unit': 'kg'}).json()
    target = client.post('/api/products', json={'name': 'Synthetic packs', 'quantity_unit': 'pcs'}).json()
    client.post('/api/stock', json={'product_id': source['id'], 'amount': 2})
    client.post('/api/stock', json={'product_id': target['id'], 'amount': 3})
    result = client.post(f"/api/products/{source['id']}/merge", json={'into_product_id': target['id']})
    assert result.status_code == 200
    rows = client.get('/api/stock').json()
    assert sum(row['amount'] for row in rows) == 5 and all(row['product_quantity_unit'] == 'pcs' for row in rows)
    evidence('merge_units', input='2 kg + 3 pcs', result='5 pcs', conversion_or_warning=False)


def test_csv_roundtrip_loses_use_by_semantics(client):
    _, entry = stock(client)
    client.patch(f"/api/stock/{entry['id']}", json={'expiry_kind': 'use_by', 'best_before_date': '2028-02-29'})
    export = client.get('/api/stock/export.csv').text
    assert 'expiry_kind' not in export.splitlines()[0]
    result = client.post('/api/stock/import.csv', content=export, headers={'Content-Type': 'text/csv'})
    assert result.status_code == 200 and result.json()['imported'] == 1
    rows = client.get('/api/stock').json()
    assert {row['expiry_kind'] for row in rows} == {'use_by', 'best_before'}
    evidence('csv_date_kind', original='use_by', imported='best_before', date_preserved=True)


def test_unit_edit_reinterprets_live_stock_and_undo(client):
    product=client.post('/api/products',json={'name':'Synthetic bulk','quantity_unit':'kg'}).json()
    entry=client.post('/api/stock',json={'product_id':product['id'],'amount':2}).json()
    log=client.post(f"/api/stock/{entry['id']}/consume",json={'amount':1}).json()['consumption_log_id']
    assert client.patch(f"/api/products/{product['id']}",json={'quantity_unit':'pcs'}).status_code==200
    assert client.post('/api/stock/undo/'+str(log)).status_code==201
    rows=client.get('/api/stock').json()
    assert sum(row['amount'] for row in rows)==2 and all(row['product_quantity_unit']=='pcs' for row in rows)
    evidence('unit_edit_and_undo',original='2 kg',after_unit_edit_and_undo='2 pcs',conversion_or_warning=False)


def test_product_delete_erases_consumption_report(client):
    product,entry=stock(client)
    client.post(f"/api/stock/{entry['id']}/consume",json={'amount':2,'reason':'spoiled'})
    before=client.get('/api/consumption-log').json()
    assert len(before)==1
    assert client.delete(f"/api/products/{product['id']}").status_code==204
    assert client.get('/api/consumption-log').json()==[]
    evidence('product_delete_history',consumption_rows_before=1,consumption_rows_after=0,
             household_activity_still_exists=bool(client.get('/api/activity').json()['items']),
             confirmation_mentions_history_loss=False)


def test_threshold_equality_disagrees(client):
    product, entry = stock(client)
    client.patch(f"/api/products/{product['id']}", json={'low_stock_threshold': 2})
    enable(client)
    stats = client.get('/api/stats').json()['low_stock_products']
    events = client.get('/api/notification-events').json()['items']
    shopping = client.post('/api/shopping-list/add-low-stock').json()
    assert stats == 1 and events == [] and len(shopping) == 1
    evidence('threshold_equality', amount=2, threshold=2, stats_low=1, notification_count=0, shopping_added=1)


def test_explicit_null_bypasses_nonnullable_request_validation(client):
    _, entry = stock(client)
    with pytest.raises(IntegrityError):
        client.patch(f"/api/stock/{entry['id']}", json={'amount': None})
    assert client.get('/api/stock').json()[0]['amount'] == 2
    evidence('null_amount', schema_accepts_null=True, database_integrity_exception=True, transaction_rolled_back=True)


def test_activity_product_filter_conflates_lifetimes(client):
    old = client.post('/api/products', json={'name': 'Synthetic old lifetime'}).json()
    client.delete(f"/api/products/{old['id']}")
    new = client.post('/api/products', json={'name': 'Synthetic new lifetime'}).json()
    assert old['id'] == new['id'] and old['product_uuid'] != new['product_uuid']
    names = {row['product_name'] for row in client.get('/api/activity', params={'product_id': new['id']}).json()['items']}
    assert names == {'Synthetic old lifetime', 'Synthetic new lifetime'}
    evidence('activity_lifetime', filter_for_new_product_includes_old_lifetime=True, snapshots_preserved=True)


def test_off_response_has_no_size_or_shape_guard(monkeypatch):
    async def probe(payload):
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload))) as client:
            monkeypatch.setattr(off_client, '_client', client)
            return await off_client._fetch_off('synthetic-audit-code')
    result = asyncio.run(probe({'status': 1, 'product': {'product_name': 'x' * (2 * 1024 * 1024)}}))
    assert len(result['name']) == 2 * 1024 * 1024
    with pytest.raises(AttributeError):
        asyncio.run(probe([]))
    evidence('off_untrusted_response', accepted_name_bytes=2097152, nonobject_json_causes_attribute_error=True,
             network='httpx MockTransport only; no third-party requests')


def test_remote_image_fetch_holds_global_inventory_writer(client, tmp_path, monkeypatch):
    engine = create_engine('sqlite:///' + str(tmp_path / 'lock.db'), connect_args={'timeout': 0.1, 'check_same_thread': False})
    Base.metadata.create_all(engine)
    entered, release = threading.Event(), threading.Event()
    def fake_fetch(*_):
        entered.set()
        assert release.wait(5)
        return None
    monkeypatch.setattr(products, '_cache_remote_image', fake_fetch)
    def save():
        with Session(engine) as db:
            db.execute(text('BEGIN IMMEDIATE'))
            products.create_product(ProductCreate(name='Synthetic remote', image_url='https://images.openfoodfacts.org/a.jpg'), db)
    try:
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(save)
            assert entered.wait(5)
            started = perf_counter()
            try:
                with engine.connect() as second:
                    with pytest.raises(OperationalError, match='locked'):
                        second.exec_driver_sql('BEGIN IMMEDIATE')
            finally:
                release.set()
            future.result()
        evidence('remote_image_writer_lock', concurrent_writer_rejected=True, lock_probe_seconds=round(perf_counter()-started, 3),
                 network='controlled barrier; no external request')
    finally:
        release.set()
        engine.dispose()


@pytest.mark.parametrize('identity', ['anonymous', 'member', 'admin', 'token'])
def test_independent_authorization_matrix(client, identity):
    product, entry = stock(client)
    photo = upload(client, entry).json()
    if identity == 'member':
        account = member(client);login(client, account['username'])
    elif identity == 'token':
        import time
        token = client.post('/api/auth/tokens', json={'name':'Synthetic audit','scopes':[
            'inventory:read','statistics:read','expiry:read','notifications:read','notifications:ack'],
            'expires_at':int(time.time())+3600}).json()['secret']
        client.cookies.clear();client.headers['Authorization']='Bearer '+token
    elif identity == 'anonymous':
        client.cookies.clear()
    statuses={}
    for path in ('/api/products','/api/stock','/api/stats','/api/expiry','/api/activity',
                 '/api/auth/preferences','/api/auth/notification-preferences','/api/notification-events',
                 '/api/auth/users','/api/auth/tokens',photo['url'],photo['thumbnail_url']):
        actual=client.get(path).status_code
        private=path in {'/api/activity','/api/auth/preferences','/api/auth/notification-preferences',photo['url'],photo['thumbnail_url']}
        admin=path in {'/api/auth/users','/api/auth/tokens'}
        expected=401 if identity=='anonymous' else 403 if (identity=='token' and (private or admin)) or (identity=='member' and admin) else 200
        assert actual==expected,(identity,path,expected,actual)
        statuses[path.replace(photo['id'],'<synthetic-photo>')]=actual
    ocr=client.post('/api/ocr/expiry-label',files={'file':('label.png',b'invalid','image/png')}).status_code
    assert ocr==({'anonymous':401,'token':403}.get(identity,428))
    for path in ('/api/%73tock','/api/stock/','/api//stock'):
        assert client.get(path).status_code==400
    evidence('authorization_'+identity,statuses=statuses,ocr_without_precondition=ocr,noncanonical_rejected=True)
