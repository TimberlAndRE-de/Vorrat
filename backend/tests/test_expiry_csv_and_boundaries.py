import csv
import io
from datetime import date
import pytest
from app import notifications
from test_smart_inventory import enable


@pytest.mark.parametrize('kind',['best_before','use_by','expiration','unknown'])
def test_csv_round_trip_preserves_kind_opened_lifetime_and_quantities(client,kind):
    p=client.post('/api/products',json={'name':'Round trip','quantity_unit':'kg','default_open_shelf_life_days':3}).json()
    r=client.post('/api/stock',json={'product_id':p['id'],'amount':1.23456789,'expiry_kind':kind,'best_before_date':'2032-02-29','opened_at':'2032-02-25','price':0.125})
    assert r.status_code==201
    original=client.get('/api/stock').json()[0]
    exported=client.get('/api/stock/export.csv').text
    row=list(csv.DictReader(io.StringIO(exported)))[0]
    assert row['expiry_kind']==kind and row['default_open_shelf_life_days']=='3'
    assert client.delete('/api/stock/'+str(original['id'])).status_code==204
    # Remove from the active catalog, then import as a new lifetime to prove
    # shelf-life semantics survive without relying on an existing product.
    assert client.delete('/api/products/'+str(p['id'])).status_code==204
    imported=client.post('/api/stock/import.csv',content=exported,headers={'content-type':'text/csv'})
    assert imported.json()=={'imported':1,'errors':[]}
    restored=client.get('/api/stock').json()[0]
    for key in ['amount','price','best_before_date','expiry_kind','opened_at','effective_expiry_date','product_quantity_unit']:
        assert restored[key]==original[key],key
    assert restored['product_uuid']!=original['product_uuid']


def test_csv_unknown_kind_and_invalid_date_fail_before_row_writes(client):
    r=client.post('/api/stock/import.csv',content='product_name,location,amount,expiry_kind,best_before_date\nBad,Shelf,1,unsafe,2032-02-29\nLeap,Shelf,1,use_by,2031-02-29\nGood,Shelf,2,unknown,2032-02-29\n',headers={'content-type':'text/csv'})
    assert r.status_code==200
    assert r.json()['imported']==1 and [e['row'] for e in r.json()['errors']]==[1,2]
    assert [p['name'] for p in client.get('/api/products').json()]==['Good']
    assert client.get('/api/stock').json()[0]['expiry_kind']=='unknown'


def test_csv_legacy_missing_kind_defaults_only_new_rows_to_best_before(client):
    r=client.post('/api/stock/import.csv',content='product_name,amount,best_before_date\nLegacy,1,2020-02-29\n',headers={'content-type':'text/csv'})
    assert r.json()=={'imported':1,'errors':[]}
    assert client.get('/api/stock').json()[0]['expiry_kind']=='best_before'


@pytest.mark.parametrize('amount,low',[(0,True),(1,True),(1.5,True),(2,False),("split_decimal",True)])
def test_low_stock_boundary_agrees_for_feeds_statistics_shopping_and_n8n(client,monkeypatch,amount,low):
    monkeypatch.setattr(notifications,'today',lambda:date(2028,1,1))
    p=client.post('/api/products',json={'name':'Boundary','low_stock_threshold':0.3 if amount=='split_decimal' else 1.5}).json()
    if amount=='split_decimal':
        for part in [0.1,0.2]:assert client.post('/api/stock',json={'product_id':p['id'],'amount':part}).status_code==201
    elif amount:assert client.post('/api/stock',json={'product_id':p['id'],'amount':amount}).status_code==201
    enable(client)
    assert client.get('/api/stats').json()['low_stock_products']==int(low)
    feed=client.get('/api/notification-events').json()['items']
    summary=client.get('/api/notification-summary').json()['items']
    assert any(e['kind']=='low_stock' for e in feed)==low
    assert any(e['kind']=='low_stock' for e in summary)==low
    assert len(client.post('/api/shopping-list/add-low-stock').json())==int(low)
    token=client.post('/api/auth/tokens',json={'name':'n8n boundary','scopes':['statistics:read','notifications:read'],'expires_at':__import__('time').time().__int__()+3600}).json()['secret']
    client.cookies.clear()  # Browser and integration credentials stay separate.
    h={'Authorization':'Bearer '+token}
    assert client.get('/api/stats',headers=h).json()['low_stock_products']==int(low)
    assert any(e['kind']=='low_stock' for e in client.get('/api/notification-events',headers=h).json()['items'])==low


def test_equality_acknowledgement_is_stable_and_consumption_does_not_rearm(client,monkeypatch):
    monkeypatch.setattr(notifications,'today',lambda:date(2028,1,1))
    p=client.post('/api/products',json={'name':'Equal','low_stock_threshold':1.5}).json()
    batch=client.post('/api/stock',json={'product_id':p['id'],'amount':1.5}).json()
    enable(client)
    original=client.get('/api/notification-events').json()['items'][0]['event_id']
    for _ in range(2):assert client.post('/api/notification-events/'+original+'/ack').status_code==204
    assert client.post(f"/api/stock/{batch['id']}/consume",json={'amount':0.5}).status_code==200
    assert client.get('/api/notification-events').json()['items']==[]
    assert client.patch(f"/api/stock/{batch['id']}",json={'amount':1.5}).status_code==200
    current=client.get('/api/notification-events').json()['items']
    assert len(current)==1 and current[0]['event_id']!=original
    assert client.post('/api/notification-events/'+original+'/ack').status_code==204
    assert client.get('/api/notification-events').json()['items']==current


@pytest.mark.parametrize('field,value',[('amount',0),('amount',-1),('amount',1e100),('price',-0.1),('price',1e100)])
def test_numeric_api_bounds_remain_authoritative(client,field,value):
    p=client.post('/api/products',json={'name':'Bounds'}).json()
    assert client.post('/api/stock',json={'product_id':p['id'],'amount':1,field:value}).status_code==422
    assert client.get('/api/stock').json()==[]


def test_derived_opened_date_handles_maximum_supported_printed_dates():
    from app.routers.stock import _effective_expiry
    assert _effective_expiry(None,date(9999,12,31),3)==date.max
    assert _effective_expiry(date(9999,12,30),date(9999,12,31),3)==date(9999,12,30)
