"""Between-pull restocking regressions: no clock sleeps or intermediate feed."""
from datetime import date

import pytest
from sqlalchemy import event, select, func
from sqlalchemy.orm import Session

from app import notifications
from app.models import NotificationEvent, NotificationReceipt, NotificationRevision
from test_batch_photos import stock
from test_smart_inventory import confirm_body, enable


def pending(client):
    response = client.get('/api/notification-events')
    assert response.status_code == 200
    return response.json()['items']


def ack(client, identifier):
    for _ in range(2):
        assert client.post('/api/notification-events/' + identifier + '/ack').status_code == 204


def revision(engine, product):
    with Session(engine) as db:
        return db.get(NotificationRevision, 'restock:' + product['product_uuid']).revision


@pytest.mark.parametrize('path', ['patch', 'confirmation', 'add', 'csv', 'undo', 'merge'])
def test_all_restock_paths_rearm_after_unobserved_replenishment(client, db_engine, monkeypatch, path):
    monkeypatch.setattr(notifications, 'today', lambda: date(2028, 1, 1))
    product, entry = stock(client)
    endpoint = f"/api/stock/{entry['id']}"
    assert client.patch(f"/api/products/{product['id']}", json={'low_stock_threshold': 3}).status_code == 200
    if path == 'undo':
        assert client.patch(endpoint, json={'amount': 4}).status_code == 200
        result = client.post(endpoint + '/consume', json={'amount': 2})
        assert result.status_code == 200
        undo = result.json()['consumption_log_id']
    if path == 'merge':
        duplicate, reassigned = stock(client)
    enable(client)
    original = pending(client)
    assert len(original) == 1 and original[0]['kind'] == 'low_stock'
    old_id = original[0]['event_id']
    ack(client, old_id)
    assert pending(client) == []
    old_revision = revision(db_engine, product)

    # Do NOT pull the feed between replenishment and depletion. In every case
    # the observed total is exactly 2 before and after the hidden changes.
    if path in {'patch', 'confirmation'}:
        if path == 'patch':
            increased = client.patch(endpoint, json={'amount': 4})
        else:
            increased = client.patch(endpoint + '/expiry-confirmation',
                json=confirm_body(entry, date='2099-01-01', updates={'amount': 4}),
                headers={'X-Vorrat-Batch': entry['batch_uuid']})
        assert increased.status_code == 200
        assert client.patch(endpoint, json={'amount': 2}).status_code == 200
    else:
        if path == 'add':
            result = client.post('/api/stock', json={'product_id': product['id'], 'amount': 2})
            assert result.status_code == 201
            extra = result.json()
        elif path == 'csv':
            result = client.post('/api/stock/import.csv', content='product_name,amount\nPhoto milk,2\n',
                headers={'Content-Type': 'text/csv'})
            assert result.status_code == 200 and result.json() == {'imported': 1, 'errors': []}
            extra = next(row for row in client.get('/api/stock').json() if row['id'] != entry['id'])
        elif path == 'undo':
            result = client.post('/api/stock/undo/' + str(undo))
            assert result.status_code == 201
            extra = result.json()
        else:
            result = client.post(f"/api/products/{duplicate['id']}/merge", json={'into_product_id': product['id']})
            assert result.status_code == 200
            extra = reassigned
        assert client.post(f"/api/stock/{extra['id']}/consume", json={'amount': 2}).status_code == 200

    assert sum(row['amount'] for row in client.get('/api/stock').json()) == 2
    assert revision(db_engine, product) > old_revision
    rearmed = pending(client)
    assert len(rearmed) == 1 and rearmed[0]['kind'] == 'low_stock'
    new_id = rearmed[0]['event_id']
    assert new_id != old_id and rearmed[0]['snapshot']['product_uuid'] == product['product_uuid']
    assert rearmed[0]['snapshot']['quantity'] == 2
    ack(client, old_id)  # A retry for an old delivery must never ack its successor.
    assert pending(client) == rearmed
    assert pending(client) == rearmed
    ack(client, new_id)
    assert pending(client) == []
    with Session(db_engine) as db:
        assert db.scalar(select(func.count()).select_from(NotificationEvent)) == 2
        assert db.scalar(select(func.count()).select_from(NotificationReceipt)) == 2


def test_positive_correction_while_still_low_rearms_once(client, db_engine, monkeypatch):
    monkeypatch.setattr(notifications, 'today', lambda: date(2028, 1, 1))
    product, entry = stock(client)
    client.patch(f"/api/products/{product['id']}", json={'low_stock_threshold': 3})
    enable(client)
    original = pending(client)[0]['event_id']
    ack(client, original)
    endpoint = f"/api/stock/{entry['id']}"
    assert client.patch(endpoint, json={'amount': 2.5}).status_code == 200
    # Another positive correction collapses into the same next observed episode.
    assert client.patch(endpoint, json={'amount': 2.75}).status_code == 200
    rearmed = pending(client)
    assert len(rearmed) == 1 and rearmed[0]['event_id'] != original
    assert rearmed[0]['snapshot']['quantity'] == 2.75
    assert pending(client) == rearmed
    ack(client, rearmed[0]['event_id'])
    assert pending(client) == []


@pytest.mark.parametrize('change', ['decrease', 'unchanged', 'consume', 'discard', 'bulk_consume', 'bulk_delete', 'delete',
                                  'move', 'bulk_move', 'metadata', 'shopping_completion'])
def test_decreases_and_consumption_never_rearm_active_low_stock(client, db_engine, monkeypatch, change):
    monkeypatch.setattr(notifications, 'today', lambda: date(2028, 1, 1))
    product, entry = stock(client)
    client.patch(f"/api/products/{product['id']}", json={'low_stock_threshold': 3})
    enable(client)
    original = pending(client)[0]['event_id']
    old_revision = revision(db_engine, product)
    endpoint = f"/api/stock/{entry['id']}"
    if change in {'decrease', 'unchanged'}:
        result = client.patch(endpoint, json={'amount': 1 if change == 'decrease' else 2})
    elif change in {'consume', 'discard'}:
        result = client.post(endpoint + '/consume', json={'amount': 0.5, 'reason': 'used' if change == 'consume' else 'spoiled'})
    elif change in {'move', 'bulk_move'}:
        location = client.post('/api/locations', json={'name': 'Other pantry'}).json()
        result = (client.patch(endpoint, json={'location_id': location['id']}) if change == 'move' else
                  client.post('/api/stock/bulk/move', json={'entry_ids': [entry['id']], 'location_id': location['id']}))
    elif change == 'metadata':
        result = client.patch(endpoint, json={'price': 3})
    elif change == 'shopping_completion':
        item = client.post('/api/shopping-list', json={'product_id': product['id'], 'amount': 2}).json()
        result = client.patch(f"/api/shopping-list/{item['id']}", json={'done': True})
    elif change.startswith('bulk_'):
        result = client.post('/api/stock/bulk/' + change.removeprefix('bulk_'), json={'entry_ids': [entry['id']]})
    else:
        result = client.delete(endpoint)
    assert result.status_code in {200, 204}
    assert revision(db_engine, product) == old_revision
    assert pending(client)[0]['event_id'] == original
    ack(client, original)
    assert pending(client) == pending(client) == []
    with Session(db_engine) as db:
        assert db.scalar(select(func.count()).select_from(NotificationEvent)) == 1
        assert db.scalar(select(func.count()).select_from(NotificationReceipt)) == 1


def test_revision_failure_rolls_back_positive_correction_and_audit(client, db_engine, monkeypatch):
    monkeypatch.setattr(notifications, 'today', lambda: date(2028, 1, 1))
    product, entry = stock(client)
    client.patch(f"/api/products/{product['id']}", json={'low_stock_threshold': 3})
    enable(client)
    ack(client, pending(client)[0]['event_id'])
    old_revision = revision(db_engine, product)
    history = client.get('/api/activity').json()['items']
    def reject(connection, cursor, statement, params, context, many):
        if statement.startswith('UPDATE notification_revisions'):
            raise RuntimeError('revision write rejected')
    event.listen(db_engine, 'before_cursor_execute', reject)
    try:
        with pytest.raises(RuntimeError, match='revision write rejected'):
            client.patch(f"/api/stock/{entry['id']}", json={'amount': 4})
    finally:
        event.remove(db_engine, 'before_cursor_execute', reject)
    assert client.get('/api/stock').json()[0]['amount'] == 2
    assert revision(db_engine, product) == old_revision
    assert client.get('/api/activity').json()['items'] == history
    assert pending(client) == []
