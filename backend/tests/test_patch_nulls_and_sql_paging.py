import itertools
from datetime import date
import pytest
from sqlalchemy import event,create_engine
from sqlalchemy.orm import Session
from app.db import Base
from app.models import Product,StockEntry,AppSettings
from app.routers.stock import _query_stock,_effective_expiry

@pytest.mark.parametrize('kind,field',[(kind,field) for kind,fields in {
    'products':['name','quantity_unit','does_not_spoil'],
    'stock':['amount','expiry_kind'],'settings':['currency','expiring_soon_days','notifications_enabled'],
    'shopping-list':['amount','done']}.items() for field in fields])
def test_explicit_null_rejected_omission_preserved_and_clearable_fields_work(client,kind,field):
    p=client.post('/api/products',json={'name':'Null fixture'}).json()
    entry=client.post('/api/stock',json={'product_id':p['id'],'amount':2,'price':3}).json()
    item=client.post('/api/shopping-list',json={'name':'Synthetic','amount':2}).json()
    path='/api/settings' if kind=='settings' else '/api/'+kind+'/'+str({'products':p,'stock':entry,'shopping-list':item}[kind]['id'])
    assert client.patch(path,json={}).status_code==200
    before=client.get('/api/activity').json()
    r=client.patch(path,json={field:None})
    assert r.status_code==422 and 'IntegrityError' not in r.text
    assert client.get('/api/activity').json()==before
    assert client.patch('/api/stock/'+str(entry['id']),json={'price':None,'best_before_date':None,'location_id':None}).status_code==200


def test_sql_filter_order_and_page_match_python_reference_at_calendar_boundaries():
    engine=create_engine('sqlite://');Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(AppSettings(id=1));db.flush()
        for shelf in [None,-3,0,3,36500]:
            p=Product(name='Synthetic',default_open_shelf_life_days=shelf);db.add(p);db.flush()
            for printed,opened in itertools.product([None,date(1,1,1),date(2020,2,29),date(2032,2,29),date.max],repeat=2):
                db.add(StockEntry(product_id=p.id,amount=1,best_before_date=printed,opened_at=opened))
        db.commit()
    with Session(engine) as db:
        rows=db.query(StockEntry).all()
        expected=sorted(rows,key=lambda r:((e:=_effective_expiry(r.best_before_date,r.opened_at,r.product.default_open_shelf_life_days)) is None,e or date.max,r.id))
        expected_ids=[r.id for r in expected]
        cutoff=__import__('datetime').timedelta(days=3)+date.today()
        filtered=[r.id for r in expected if (e:=_effective_expiry(r.best_before_date,r.opened_at,r.product.default_open_shelf_life_days)) is not None and e<=cutoff]
    for offset in [0,20,120]:
        with Session(engine) as db:assert [r.id for r in _query_stock(db,limit=25,offset=offset)]==expected_ids[offset:offset+25]
    with Session(engine) as db:assert [r.id for r in _query_stock(db,expiring_within_days=3)]==filtered
    engine.dispose()


def test_limited_stock_read_does_not_materialize_entire_inventory(db_engine):
    Base.metadata.create_all(db_engine)
    with Session(db_engine) as db:
        p=Product(name='Synthetic');db.add(p);db.flush()
        db.add_all([StockEntry(product_id=p.id,amount=1) for _ in range(5000)]);db.add(AppSettings(id=1));db.commit()
    loaded=[]
    def on_load(item,context):loaded.append(item.id)
    event.listen(StockEntry,'load',on_load)
    try:
        with Session(db_engine) as db:assert len(_query_stock(db,limit=25))==25
        assert len(loaded)==25
    finally:event.remove(StockEntry,'load',on_load)


def test_notification_rearming_queries_stay_bounded_instead_of_one_lookup_per_event(db_engine):
    from app import notifications
    Base.metadata.create_all(db_engine)
    with Session(db_engine,autoflush=False) as db:
        db.add(AppSettings(id=1,notifications_enabled=True));p=Product(name='Synthetic',low_stock_threshold=3000);db.add(p);db.flush()
        from datetime import timedelta
        db.add_all([StockEntry(product_id=p.id,amount=1,best_before_date=notifications.today()+timedelta(days=2)) for _ in range(1000)]);db.commit()
    with Session(db_engine,autoflush=False) as db:notifications.synchronize(db)
    with Session(db_engine,autoflush=False) as db:db.get(AppSettings,1).expiring_soon_days=4;db.commit()
    statements=[]
    def count(conn,cursor,stmt,params,context,many):statements.append(stmt)
    event.listen(db_engine,'before_cursor_execute',count)
    try:
        with Session(db_engine,autoflush=False) as db:notifications.synchronize(db)
        assert len(statements)<30
        with Session(db_engine) as db:
            from app.models import NotificationEvent
            assert db.query(NotificationEvent).filter(NotificationEvent.active.is_(True)).count()==1001
    finally:event.remove(db_engine,'before_cursor_execute',count)


def test_index_upgrade_is_transactional_and_preserves_data_on_failure(tmp_path):
    import sqlite3
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    from sqlalchemy.engine import Engine
    path=tmp_path/'atomic-index.db';cfg=Config(str(Path(__file__).resolve().parents[1]/'alembic.ini'));cfg.attributes['db_url']='sqlite:///'+str(path)
    command.upgrade(cfg,'e020260001_refs')
    with sqlite3.connect(path) as db:db.execute("INSERT INTO products(name,quantity_unit,product_uuid,revision,is_deleted) VALUES('Kept','kg','synthetic',1,0)")
    def failure(conn,cursor,stmt,params,context,many):
        if 'CREATE INDEX ix_notification_states_active' in stmt:raise RuntimeError('controlled DDL failure')
    event.listen(Engine,'before_cursor_execute',failure)
    try:
        with pytest.raises(RuntimeError,match='controlled DDL'):command.upgrade(cfg,'head')
    finally:event.remove(Engine,'before_cursor_execute',failure)
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT name FROM products').fetchall()==[('Kept',)]
        assert db.execute('SELECT version_num FROM alembic_version').fetchone()[0]=='e020260001_refs'
        assert db.execute("SELECT name FROM sqlite_master WHERE name IN ('ix_stock_entries_product_id','ix_notification_states_active','ix_activity_product_lifetime_time')").fetchall()==[]
    command.upgrade(cfg,'head')
    with sqlite3.connect(path) as db:assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'


def test_optional_runtime_candidate_preserves_production_contract_and_fails_closed():
    from pathlib import Path
    import yaml
    value=yaml.safe_load((Path(__file__).resolve().parents[2]/'deploy/compose.hardening.candidate.yml').read_text())
    service=value['services']['vorrat']
    assert service['user'].count(':?')==2
    assert service['read_only'] and service['cap_drop']==['ALL']
    assert service['security_opt']==['no-new-privileges:true']
    assert service['volumes']==['/volume1/docker/vorrat2:/data']
    assert service['restart']=='no' and service['ports']==['127.0.0.1:8099:8099']
    assert service['environment']['AUTH_COOKIE_SECURE']=='true'
    assert 'noexec' in service['tmpfs'][0] and 'nosuid' in service['tmpfs'][0]
    assert not service.get('privileged',False) and 'docker.sock' not in str(value)
