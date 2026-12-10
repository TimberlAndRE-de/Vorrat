import json
from concurrent.futures import ThreadPoolExecutor
import json
import time

import pytest
from sqlalchemy import create_engine, event, select, func, text
from sqlalchemy.orm import sessionmaker

from app import auth
from app.db import Base, get_db
from app.main import app
from app.models import HouseholdActivity, Product, StockEntry
from conftest import TEST_PASSWORD


def login(client, name='administrator'):
    client.cookies.clear()
    result = client.post('/api/auth/login', json={'username': name, 'password': TEST_PASSWORD})
    assert result.status_code == 200, result.text
    client.headers['X-CSRF-Token'] = result.json()['csrf_token']
    return result.json()['user']


def member(client, name='housemate'):
    response = client.post('/api/auth/users', json={'username': name, 'password': TEST_PASSWORD})
    assert response.status_code == 201
    return response.json()


def seed(client, amount=4):
    product = client.post('/api/products', json={'name': 'Family milk', 'quantity_unit': 'l'}).json()
    stock = client.post('/api/stock', json={'product_id': product['id'], 'amount': amount}).json()
    return product, stock


def activities(client, **params):
    response = client.get('/api/activity', params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_shared_inventory_and_distinct_server_derived_actors(client):
    person = member(client)
    product, entry = seed(client)
    admin_events = activities(client, kind='stock_added')['items']
    assert admin_events[0]['actor_name'] == 'administrator'
    login(client, person['username'])
    assert client.get('/api/stock').json()[0]['id'] == entry['id']
    result = client.post(f"/api/stock/{entry['id']}/consume", json={'amount': 0.5, 'actor_id': 'forged', 'actor_name': 'forged'})
    # Unknown actor fields are ignored for compatibility; attribution comes
    # solely from the validated session, never those supplied values.
    assert result.status_code == 200
    consumed = activities(client, kind='stock_consumed')['items'][0]
    assert consumed['actor_id'] == person['account_id'] and consumed['actor_name'] == person['username']
    assert consumed['quantity'] == 0.5 and consumed['unit'] == 'l'
    assert consumed['before']['amount'] == 4 and consumed['after']['amount'] == 3.5
    login(client)
    assert client.get('/api/stock').json()[0]['amount'] == 3.5


def test_corrections_expiry_moves_bulk_csv_and_undo_are_audited(client):
    product, entry = seed(client)
    location = client.post('/api/locations', json={'name': 'Cellar'}).json()
    assert client.patch(f"/api/stock/{entry['id']}", json={'amount': 3, 'best_before_date': '2030-01-02', 'location_id': location['id']}).status_code == 200
    for kind in ('stock_corrected', 'stock_expiry_changed', 'stock_moved'):
        event = activities(client, kind=kind)['items'][0]
        assert event['before']['amount'] == 4 and event['after']['location_name'] == 'Cellar'
    result = client.post(f"/api/stock/{entry['id']}/consume", json={'amount': 1, 'reason': 'spoiled'})
    assert result.status_code == 200
    log_id = result.json()['consumption_log_id']
    assert activities(client, kind='stock_discarded')['items'][0]['quantity'] == 1
    assert client.post(f'/api/stock/undo/{log_id}').status_code == 201
    restored = activities(client, kind='stock_restored')['items'][0]
    assert restored['before']['undo_activity_id'] is not None
    replay=client.post(f'/api/stock/undo/{log_id}')
    assert replay.status_code == 201
    assert len(activities(client,kind='stock_restored')['items'])==1
    imported = client.post('/api/stock/import.csv', content='product_name,amount\nCSV rice,2\nInvalid,0\n', headers={'Content-Type': 'text/csv'})
    assert imported.status_code == 200 and imported.json()['imported'] == 1
    assert any(e['source'] == 'csv' for e in activities(client, kind='stock_added')['items'])
    ids = [row['id'] for row in client.get('/api/stock').json()]
    assert client.post('/api/stock/bulk/delete', json={'entry_ids': ids}).status_code == 200
    assert all(e['source'] == 'bulk' for e in activities(client, kind='stock_deleted')['items'])


def test_failed_mutations_and_activity_failure_roll_back_together(client, db_engine):
    _, entry = seed(client)
    original = activities(client)['items']
    assert client.post(f"/api/stock/{entry['id']}/consume", json={'amount': 100}).status_code == 422
    assert client.post('/api/stock/bulk/delete', json={'entry_ids': [entry['id'], 99999]}).status_code == 404
    assert activities(client)['items'] == original
    def reject(connection, cursor, statement, params, context, many):
        if statement.startswith('INSERT INTO household_activity'):
            raise RuntimeError('synthetic audit storage failure')
    event.listen(db_engine, 'before_cursor_execute', reject)
    try:
        with pytest.raises(RuntimeError, match='synthetic audit'):
            client.patch(f"/api/stock/{entry['id']}", json={'amount': 1})
    finally:
        event.remove(db_engine, 'before_cursor_execute', reject)
    assert client.get('/api/stock').json()[0]['amount'] == 4
    assert activities(client)['items'] == original


def test_shopping_shared_completion_removal_and_noop_semantics(client):
    person = member(client)
    product, _ = seed(client)
    item = client.post('/api/shopping-list', json={'product_id': product['id'], 'amount': 2}).json()
    login(client, person['username'])
    assert client.get('/api/shopping-list').json()[0]['id'] == item['id']
    assert client.patch(f"/api/shopping-list/{item['id']}", json={'done': True}).status_code == 200
    assert client.patch(f"/api/shopping-list/{item['id']}", json={'done': True}).status_code == 200
    assert len(activities(client, kind='shopping_completed')['items']) == 1
    assert client.delete('/api/shopping-list/done').json()['deleted'] == 1
    assert activities(client, kind='shopping_removed')['items'][0]['actor_id'] == person['account_id']


def test_stable_account_reference_survives_rename_and_cannot_be_reused_with_preferences(client):
    person = member(client)
    _, entry = seed(client)
    login(client, person['username'])
    assert client.patch('/api/auth/preferences', json={'language': 'de'}).status_code == 200
    assert client.post(f"/api/stock/{entry['id']}/consume", json={'amount': 1}).status_code == 200
    login(client)
    renamed = client.patch(f"/api/auth/users/{person['id']}", json={'username': 'renamed-member'})
    assert renamed.status_code == 200 and renamed.json()['account_id'] == person['account_id']
    login(client, 'renamed-member')
    assert client.get('/api/auth/preferences').json()['language'] == 'de'
    assert client.post(f"/api/stock/{entry['id']}/consume", json={'amount': 1}).status_code == 200
    names = {e['actor_name'] for e in activities(client, actor_id=person['account_id'])['items']}
    assert names == {'housemate', 'renamed-member'}
    actors = client.get('/api/activity/actors').json()
    assert len([a for a in actors if a['id'] == person['account_id']]) == 1
    login(client)
    assert client.delete(f"/api/auth/users/{person['id']}").status_code == 204
    replacement = member(client, 'replacement-member')
    assert replacement['id'] == person['id']  # Exercise SQLite integer reuse.
    assert replacement['account_id'] != person['account_id']
    login(client, replacement['username'])
    assert client.get('/api/auth/preferences').json()['language'] == 'system'
    assert len(activities(client, actor_id=person['account_id'])['items']) == 2
    with auth.AuthSession() as db:
        assert db.get(auth.PersonalPreferences, person['account_id']) is None


def test_deleted_batch_product_does_not_remove_snapshot_history(client):
    product, entry = seed(client)
    assert client.post(f"/api/stock/{entry['id']}/consume", json={'amount': 4}).status_code == 200
    assert client.delete(f"/api/products/{product['id']}").status_code == 204
    consumed = activities(client, kind='stock_consumed')['items'][0]
    assert consumed['product_name'] == 'Family milk' and consumed['batch_id'] == entry['id']
    assert client.get('/api/activity/products').json()[0]['name'] == 'Family milk'


def test_deterministic_pagination_filters_validation_and_no_background_session_renewal(client):
    product, _ = seed(client)
    for _ in range(5):
        client.post('/api/stock', json={'product_id': product['id'], 'amount': 1})
    with auth.AuthSession() as db:
        session = db.scalar(select(auth.Session))
        before = (session.last_seen, session.expires_at)
    all_ids, cursor = [], None
    for _ in range(10):
        page = activities(client, limit=2, **({'cursor': cursor} if cursor else {}))
        all_ids.extend(item['id'] for item in page['items'])
        cursor = page['next_cursor']
        if cursor is None: break
    assert all_ids == [e['id'] for e in activities(client)['items']]
    assert len(set(all_ids)) == len(all_ids)
    assert all(e['product_id'] == product['id'] for e in activities(client, product_uuid=product['product_uuid'])['items'])
    for params in ({'limit': 101}, {'limit': 0}, {'cursor': 'bad'}, {'kind': 'invalid'}, {'actor_id': '2'}):
        assert client.get('/api/activity', params=params).status_code == 422
    with auth.AuthSession() as db:
        session = db.scalar(select(auth.Session))
        assert (session.last_seen, session.expires_at) == before


@pytest.mark.parametrize('path,method', [('/api/activity', 'GET'), ('/api/activity/actors', 'GET'),
    ('/api/activity/products', 'GET'), ('/api/auth/preferences', 'GET'), ('/api/auth/preferences', 'PATCH'), ('/api/auth/preferences', 'DELETE')])
def test_new_endpoints_reject_anonymous_and_tokens(client, path, method):
    token = client.post('/api/auth/tokens', json={'name': 'read only', 'scopes': ['inventory:read'], 'expires_at': int(time.time()) + 3600}).json()['secret']
    client.cookies.clear()
    assert client.request(method, path, json={}).status_code == 401
    response = client.request(method, path, json={}, headers={'Authorization': 'Bearer ' + token})
    assert response.status_code == 403


def test_preferences_defaults_isolation_devices_reset_and_security(client):
    person = member(client)
    assert client.patch('/api/auth/preferences', json={'sort': 'name', 'appearance': 'dark', 'language': 'de'}).status_code == 200
    login(client, person['username'])
    assert client.get('/api/auth/preferences').json() == {'sort': 'bestBeforeDate', 'view': 'flat', 'language': 'system', 'appearance': 'system'}
    assert client.patch('/api/auth/preferences', json={'view': 'grouped'}).status_code == 200
    login(client, person['username'])
    assert client.get('/api/auth/preferences').json()['view'] == 'grouped'
    for payload in ({'actor_id': 'spoof'}, {'language': 'xx'}, {'sort': None}, {'appearance': 'bright'}, {'password': TEST_PASSWORD}):
        assert client.patch('/api/auth/preferences', json=payload).status_code == 422
    assert client.patch('/api/auth/preferences', json={'sort': 'name'}, headers={'X-CSRF-Token': ''}).status_code == 403
    assert client.patch('/api/auth/preferences', json={'sort': 'name'}, headers={'Origin': 'https://evil.invalid'}).status_code == 403
    assert client.patch('/api/auth/preferences', content=b'x' * 1025).status_code == 413
    assert client.get('/api/auth/preferences/' + person['account_id']).status_code == 403
    assert client.delete('/api/auth/preferences').json()['view'] == 'flat'
    login(client)
    assert client.get('/api/auth/preferences').json()['language'] == 'de'


def test_simultaneous_household_consumption_is_serialized_and_attributed(client, tmp_path):
    other = member(client)
    administrator = client.get('/api/auth/session').json()['user']
    first_cookie, first_csrf = client.cookies.get(auth.cookie_name()), client.headers['X-CSRF-Token']
    login(client, other['username'])
    second_cookie, second_csrf = client.cookies.get(auth.cookie_name()), client.headers['X-CSRF-Token']
    engine = create_engine(f"sqlite:///{tmp_path / 'concurrent.db'}", connect_args={'check_same_thread': False, 'timeout': 15})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        product = Product(name='Concurrent', quantity_unit='kg')
        db.add(product); db.flush()
        entry = StockEntry(product_id=product.id, amount=1)
        db.add(entry); db.commit(); entry_id = entry.id
        expected=json.dumps({f'stock:{entry_id}':[entry.batch_uuid,entry.revision]})
    def dependency():
        with factory() as db: yield db
    previous = app.dependency_overrides[get_db]
    app.dependency_overrides[get_db] = dependency
    try:
        def consume(credentials):
            cookie, csrf = credentials
            return client.post(f'/api/stock/{entry_id}/consume', json={'amount': 0.7}, headers={'Cookie': f'{auth.cookie_name()}={cookie}', 'X-CSRF-Token': csrf,'X-Vorrat-Objects':expected})
        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(consume, [(first_cookie, first_csrf), (second_cookie, second_csrf)]))
        assert sorted(r.status_code for r in responses) == [200, 409]
        with factory() as db:
            assert db.get(StockEntry, entry_id).amount == pytest.approx(0.3)
            events = db.scalars(select(HouseholdActivity)).all()
            assert len(events) == 1 and events[0].quantity == 0.7
            winner = administrator if responses[0].status_code == 200 else other
            assert events[0].actor_id == winner['account_id'] and events[0].actor_name == winner['username']
    finally:
        app.dependency_overrides[get_db] = previous
        engine.dispose()


def test_real_inventory_migration_preserves_legacy_consumption_without_fabricated_actors(tmp_path):
    import sqlite3
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    root = Path(__file__).resolve().parents[1]
    path = tmp_path / 'legacy.db'
    config = Config(str(root / 'alembic.ini'))
    config.attributes['db_url'] = 'sqlite:///' + str(path)
    command.upgrade(config, 'a52a8abe125b')
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO products(id,name,quantity_unit) VALUES(7,'Original product','kg')")
        db.execute("INSERT INTO stock_entries(product_id,amount) VALUES(7,3.5)")
        db.execute("INSERT INTO consumption_log(id,product_id,amount,reason,quantity_unit,price,created_at) VALUES(9,7,0.5,'used','kg',4.5,'2026-01-02 03:04:05.123456')")
        original_stock = db.execute('SELECT * FROM stock_entries').fetchall()
        original_consumption = db.execute('SELECT * FROM consumption_log').fetchall()
    command.upgrade(config, 'head')
    command.upgrade(config, 'head')
    with sqlite3.connect(path) as db:
        rows = db.execute('SELECT * FROM stock_entries').fetchall()
        assert [row[:len(original_stock[0])] for row in rows] == original_stock
        assert all(len(row[0]) == 36 for row in db.execute('SELECT batch_uuid FROM stock_entries'))
        assert [row[:len(original_consumption[0])] for row in db.execute('SELECT * FROM consumption_log')] == original_consumption
        row = db.execute('SELECT actor_id,actor_name,product_name,quantity,unit,source,"after" FROM household_activity').fetchone()
        assert row[:6] == (None, None, 'Original product', 0.5, 'kg', 'legacy')
        assert json.loads(row[6]) == {'price': 4.5, 'reason': 'used'}
        assert db.execute('SELECT activity_id FROM consumption_log').fetchone()[0] == 9
        assert db.execute('SELECT occurred_at FROM household_activity').fetchone()[0] == 1767323045123456
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'


def test_identity_v3_upgrade_preserves_sessions_passwords_and_tokens(client):
    from app.integrations import IntegrationToken
    token = client.post('/api/auth/tokens', json={'name': 'preserve', 'scopes': ['inventory:read'], 'expires_at': int(time.time()) + 3600})
    assert token.status_code == 201
    with auth.AuthSession() as db:
        user = db.scalar(select(auth.User))
        before_user = (user.id, user.username, user.password_hash, user.is_admin, user.is_active)
        sessions = [(s.token_hash, s.last_seen, s.expires_at, s.persistent) for s in db.scalars(select(auth.Session))]
        secrets = [(t.secret_hash, t.expires_at, t.scopes) for t in db.scalars(select(IntegrationToken))]
    with auth.auth_engine.begin() as connection:
        connection.exec_driver_sql('DROP TABLE personal_preferences')
        connection.exec_driver_sql('DROP TABLE notification_preferences')
        connection.exec_driver_sql('DROP INDEX ix_users_account_id')
        connection.exec_driver_sql('ALTER TABLE users DROP COLUMN account_id')
        connection.exec_driver_sql('UPDATE auth_schema_version SET version=3')
    auth.initialize()
    with auth.AuthSession() as db:
        user = db.scalar(select(auth.User))
        assert before_user == (user.id, user.username, user.password_hash, user.is_admin, user.is_active)
        assert len(user.account_id) == 36
        assert sessions == [(s.token_hash, s.last_seen, s.expires_at, s.persistent) for s in db.scalars(select(auth.Session))]
        assert secrets == [(t.secret_hash, t.expires_at, t.scopes) for t in db.scalars(select(IntegrationToken))]
    assert client.get('/api/auth/session').status_code == 200


def test_migration_failure_does_not_leave_half_applied_ddl(tmp_path):
    import sqlite3
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    path = tmp_path / 'broken.db'
    config = Config(str(Path(__file__).resolve().parents[1] / 'alembic.ini'))
    config.attributes['db_url'] = 'sqlite:///' + str(path)
    command.upgrade(config, 'a52a8abe125b')
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO products(id,name,quantity_unit) VALUES(1,'Kept','pcs')")
        db.execute("INSERT INTO consumption_log(product_id,amount,reason,created_at) VALUES(1,1,'used','invalid')")
    with pytest.raises(Exception):
        command.upgrade(config, 'head')
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT name FROM sqlite_master WHERE name='household_activity'").fetchone() is None
        assert 'activity_id' not in [row[1] for row in db.execute('PRAGMA table_info(consumption_log)')]
        assert db.execute('SELECT version_num FROM alembic_version').fetchone()[0] == 'a52a8abe125b'


def test_preference_account_assertion_rejects_replayed_intent(client):
    original = client.get('/api/auth/session').json()['user']
    person = member(client)
    assert client.patch('/api/auth/preferences', json={'language': 'de'},
                        headers={'X-Vorrat-Account': original['account_id']}).status_code == 200
    login(client, person['username'])
    for method in ('PATCH', 'DELETE'):
        assert client.request(method, '/api/auth/preferences', json={'language': 'en'},
                              headers={'X-Vorrat-Account': original['account_id']}).status_code == 409
    assert client.get('/api/auth/preferences').json()['language'] == 'system'
    login(client)
    assert client.get('/api/auth/preferences').json()['language'] == 'de'


def test_image_and_barcode_mutations_have_private_atomic_activity(client, db_engine):
    from test_product_barcodes_and_image import PNG_BYTES
    product, _ = seed(client)
    path = f"/api/products/{product['id']}"
    assert client.post(path+'/image', files={'file': ('private-name.png', PNG_BYTES, 'image/png')}).status_code == 403
    entry = client.get('/api/stock').json()[0]
    photo_path = f"/api/stock/{entry['id']}/photos"
    assert client.post(photo_path, files={'file': ('private-name.png', PNG_BYTES, 'image/png')}).status_code == 201
    snapshot = activities(client, kind='photo_added')['items'][0]
    assert snapshot['after']['purpose'] == 'general'
    assert '/uploads/' not in json.dumps(snapshot) and 'private-name' not in json.dumps(snapshot)
    assert client.post(path+'/barcodes', json={'code': '333'}).status_code == 201
    assert activities(client, kind='product_updated')['items'][0]['after'] == {'alternate_barcode': '333'}
    assert client.delete(path+'/barcodes/333').status_code == 200
    assert activities(client, kind='product_updated')['items'][0]['before'] == {'alternate_barcode': '333'}
    original = activities(client)['items']
    def reject(connection, cursor, statement, params, context, many):
        if statement.startswith('INSERT INTO household_activity'):
            raise RuntimeError('synthetic media audit failure')
    event_listener = reject
    event.listen(db_engine, 'before_cursor_execute', event_listener)
    try:
        with pytest.raises(RuntimeError, match='synthetic media'):
            client.post(path+'/barcodes', json={'code': '444'})
        with pytest.raises(RuntimeError, match='synthetic media'):
            client.post(photo_path, files={'file': ('retry.png', PNG_BYTES, 'image/png')})
    finally:
        event.remove(db_engine, 'before_cursor_execute', event_listener)
    assert client.get(path).json()['extra_barcodes'] == []
    assert activities(client)['items'] == original
