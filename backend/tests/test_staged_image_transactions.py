import json
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import pytest
from sqlalchemy import create_engine,select
from sqlalchemy.orm import Session,sessionmaker
from app.db import Base,get_db
from app.main import app
from app.models import Product,StockEntry
from app.routers import products
from test_inventory_integrity import pin
from test_product_barcodes_and_image import PNG_BYTES

@contextmanager
def isolated(client,tmp_path):
    engine=create_engine('sqlite:///'+str(tmp_path/'staged.db'),connect_args={'check_same_thread':False,'timeout':2})
    Base.metadata.create_all(engine);factory=sessionmaker(bind=engine,autoflush=False)
    def dependency():
        with factory() as db:yield db
    previous=app.dependency_overrides[get_db];app.dependency_overrides[get_db]=dependency;client.auto_preconditions=False
    try:yield engine,factory
    finally:app.dependency_overrides[get_db]=previous;engine.dispose()


def test_delayed_image_does_not_block_another_household_writer(client,tmp_path,monkeypatch):
    started=threading.Event();release=threading.Event()
    def delayed(url):started.set();assert release.wait(5);return PNG_BYTES,'.png'
    monkeypatch.setattr(products,'_stage_remote_image',delayed)
    with isolated(client,tmp_path):
        p=client.post('/api/products',json={'name':'Synthetic'}).json()
        stock=client.post('/api/stock',json={'product_id':p['id'],'product_uuid':p['product_uuid'],'product_revision':p['revision'],'amount':2}).json()
        with ThreadPoolExecutor(1) as pool:
            task=pool.submit(client.patch,'/api/products/'+str(p['id']),json={'image_url':'https://images.openfoodfacts.org/synthetic.png'},headers=pin('product',p))
            try:
                assert started.wait(3)
                changed=client.patch('/api/stock/'+str(stock['id']),json={'amount':1},headers=pin('stock',stock))
                assert changed.status_code==200,changed.text
            finally:release.set()
            result=task.result(5);assert result.status_code==200,result.text
        assert client.get('/api/stock').json()[0]['amount']==1
        assert (tmp_path/'uploads'/result.json()['image_url'].split('/')[-1]).read_bytes()==PNG_BYTES


@pytest.mark.parametrize('mutation',['rename','delete','merge','replace'])
def test_staged_bytes_never_publish_after_target_changed(client,tmp_path,monkeypatch,mutation):
    started=threading.Event();release=threading.Event()
    def delayed(url):started.set();assert release.wait(5);return PNG_BYTES,'.png'
    monkeypatch.setattr(products,'_stage_remote_image',delayed)
    with isolated(client,tmp_path) as (engine,factory):
        p=client.post('/api/products',json={'name':'Synthetic'}).json()
        keeper=client.post('/api/products',json={'name':'Keeper'}).json()
        with ThreadPoolExecutor(1) as pool:
            task=pool.submit(client.patch,'/api/products/'+str(p['id']),json={'image_url':'https://images.openfoodfacts.org/synthetic.png'},headers=pin('product',p))
            try:
                assert started.wait(3)
                if mutation=='rename':assert client.patch('/api/products/'+str(p['id']),json={'name':'Changed'},headers=pin('product',p)).status_code==200
                elif mutation=='delete':assert client.delete('/api/products/'+str(p['id']),headers=pin('product',p)).status_code==204
                elif mutation=='merge':assert client.post('/api/products/'+str(p['id'])+'/merge',json={'into_product_id':keeper['id'],'into_product_uuid':keeper['product_uuid'],'into_revision':keeper['revision']},headers=pin('product',p)).status_code==200
                else:
                    with factory() as db:row=db.get(Product,p['id']);row.product_uuid=__import__('uuid').uuid4().hex;db.commit()
            finally:release.set()
            assert task.result(5).status_code==409
        assert list((tmp_path/'uploads').glob('*'))==[]


def test_uncertain_commit_preserves_potentially_referenced_master_file(client,tmp_path,monkeypatch):
    monkeypatch.setattr(products,'_stage_remote_image',lambda url:(PNG_BYTES,'.png'))
    with isolated(client,tmp_path) as (engine,factory):
        p=client.post('/api/products',json={'name':'Synthetic'}).json()
        original=Session.commit
        def uncertain(db):
            original(db)
            if db.get_bind() is engine:raise RuntimeError('simulated lost commit response')
        with monkeypatch.context() as changes:
            changes.setattr(Session,'commit',uncertain)
            with pytest.raises(RuntimeError,match='lost commit'):client.patch('/api/products/'+str(p['id']),json={'image_url':'https://images.openfoodfacts.org/synthetic.png'},headers=pin('product',p))
        with factory() as db:url=db.get(Product,p['id']).image_url
        assert url.startswith('/uploads/') and (tmp_path/'uploads'/url.split('/')[-1]).read_bytes()==PNG_BYTES


def test_fetch_deadline_has_bounded_workers_and_never_publishes_files(monkeypatch,tmp_path):
    release=threading.Event();pool=ThreadPoolExecutor(1)
    monkeypatch.setattr(products,'_IMAGE_FETCH_POOL',pool);monkeypatch.setattr(products,'_IMAGE_FETCH_SLOTS',threading.BoundedSemaphore(1));monkeypatch.setattr(products,'_IMAGE_FETCH_SECONDS',0.02)
    def blocked(url,deadline):release.wait(3);return PNG_BYTES,'.png'
    monkeypatch.setattr(products,'_download_remote_image',blocked)
    try:
        assert products._stage_remote_image('https://images.openfoodfacts.org/synthetic.png') is None
        assert products._stage_remote_image('https://images.openfoodfacts.org/other.png') is None
        assert list(tmp_path.iterdir())==[]
    finally:release.set();pool.shutdown(wait=True)


def test_off_refresh_has_no_writer_reservation_and_rechecks_snapshot(client,tmp_path,monkeypatch):
    import asyncio
    started=threading.Event();release=threading.Event()
    async def delayed(barcode):
        started.set();assert await asyncio.to_thread(release.wait,5);return {'name':'External synthetic'}
    monkeypatch.setattr(products,'lookup_off',delayed)
    with isolated(client,tmp_path):
        p=client.post('/api/products',json={'name':'Synthetic','barcode':'123'}).json()
        with ThreadPoolExecutor(1) as pool:
            task=pool.submit(client.post,'/api/products/'+str(p['id'])+'/refresh-from-off',headers=pin('product',p))
            try:
                assert started.wait(3)
                assert client.patch('/api/products/'+str(p['id']),json={'name':'Current'},headers=pin('product',p)).status_code==200
            finally:release.set()
            assert task.result(5).status_code==409


@pytest.mark.parametrize('operation',['create','patch'])
@pytest.mark.parametrize('kind',['location','category'])
def test_destination_replaced_during_image_staging_is_revalidated(client,tmp_path,monkeypatch,operation,kind):
    started=threading.Event();release=threading.Event()
    def delayed(url):started.set();assert release.wait(5);return PNG_BYTES,'.png'
    monkeypatch.setattr(products,'_stage_remote_image',delayed)
    with isolated(client,tmp_path):
        path='/api/locations' if kind=='location' else '/api/categories'
        field='default_location_id' if kind=='location' else 'category_id'
        old=client.post(path,json={'name':'Original destination'}).json()
        p=client.post('/api/products',json={'name':'Existing'}).json()
        objects={f"{kind}:{old['id']}":old[kind+'_uuid']}
        if operation=='patch':objects.update(json.loads(pin('product',p)['X-Vorrat-Objects']))
        payload={'image_url':'https://images.openfoodfacts.org/synthetic.png',field:old['id']}
        if operation=='create':payload['name']='Stale create'
        with ThreadPoolExecutor(1) as pool:
            task=pool.submit(client.request,'POST' if operation=='create' else 'PATCH',
                '/api/products' if operation=='create' else f"/api/products/{p['id']}",
                json=payload,headers={'X-Vorrat-Objects':json.dumps(objects)})
            try:
                assert started.wait(3)
                r=client.delete(f"{path}/{old['id']}",headers={'X-Vorrat-Objects':json.dumps({f"{kind}:{old['id']}":old[kind+'_uuid']})})
                assert r.status_code==204,r.text
                new=client.post(path,json={'name':'Replacement destination'}).json()
                assert new['id']==old['id'] and new[kind+'_uuid']!=old[kind+'_uuid']
            finally:release.set()
            result=task.result(5)
        assert result.status_code==409 and result.json()['detail']=='object_lifetime_changed',result.text
        assert client.get('/api/products').json()==[p]
        assert not list((tmp_path/'uploads').glob('product-*'))
