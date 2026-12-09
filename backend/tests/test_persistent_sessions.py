from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
import time

import pytest
from pydantic import ValidationError
from sqlalchemy import event, select, text

from app import auth
from app.config import Settings, settings
from conftest import TEST_PASSWORD

DAY = 86400


def clock(client, monkeypatch):
    raw = client.cookies.get(auth.cookie_name())
    with auth.AuthSession() as db:
        start = db.get(auth.Session, auth.digest(raw)).last_seen
    now = [start]
    monkeypatch.setattr(auth.time, 'time', lambda: now[0])
    # Force delivery even past cookie expiry to exercise the server boundary.
    client.headers['Cookie'] = f'{auth.cookie_name()}={raw}'
    return now, raw


def test_persistent_cookie_and_no_short_absolute_limit(client, monkeypatch):
    fixed = int(time.time())
    monkeypatch.setattr(auth.time, 'time', lambda: fixed)
    client.cookies.clear()
    result = client.post('/api/auth/login', json={'username': 'administrator', 'password': TEST_PASSWORD})
    assert result.status_code == 200
    cookie = result.headers['set-cookie']
    assert 'Max-Age=2592000' in cookie and 'expires=' in cookie.lower()
    assert 'HttpOnly' in cookie and 'SameSite=strict' in cookie and 'Domain=' not in cookie
    now, raw = clock(client, monkeypatch)
    now[0] += 13 * 3600
    assert client.get('/api/auth/session').status_code == 200
    with auth.AuthSession() as db:
        record = db.get(auth.Session, auth.digest(raw))
        assert record.persistent and record.expires_at == record.created_at + 30 * DAY


def test_only_foreground_activity_renews_and_background_is_read_only(client, monkeypatch):
    now, raw = clock(client, monkeypatch)
    start = now[0]
    now[0] += 29 * DAY
    writes = []
    def observe(connection, cursor, statement, parameters, context, many):
        if statement.upper().startswith(('UPDATE', 'INSERT', 'DELETE')):
            writes.append(statement)
    event.listen(auth.auth_engine, 'before_cursor_execute', observe)
    try:
        for path in ('/api/auth/session', '/api/products', '/api/stats', '/api/health', '/', '/manifest.json'):
            response = client.get(path)
            assert response.status_code in {200, 404}
            assert 'set-cookie' not in response.headers
        assert writes == []
        response = client.post('/api/auth/activity')
        assert response.status_code == 204
        assert 'Max-Age=2592000' in response.headers['set-cookie']
        with auth.AuthSession() as db:
            record = db.get(auth.Session, auth.digest(raw))
            assert record.last_seen == now[0] and record.expires_at == start + 59 * DAY
        assert sum(statement.upper().startswith('UPDATE') for statement in writes) == 1
        now[0] = start + 31 * DAY
        assert client.get('/api/auth/session').status_code == 200
        now[0] = start + 59 * DAY
        assert client.post('/api/auth/activity').status_code == 401
        assert client.get('/api/auth/session').status_code == 401
        with auth.AuthSession() as db:
            assert db.get(auth.Session, auth.digest(raw)) is None
    finally:
        event.remove(auth.auth_engine, 'before_cursor_execute', observe)


@pytest.mark.parametrize('offset,status', [(30 * DAY - 1, 200), (30 * DAY, 401), (30 * DAY + 1, 401)])
def test_inactivity_exact_boundary(client, monkeypatch, offset, status):
    now, _ = clock(client, monkeypatch)
    now[0] += offset
    assert client.get('/api/auth/session').status_code == status


def test_renewal_coalesces_concurrent_requests_and_never_resurrects_logout(client, monkeypatch):
    now, raw = clock(client, monkeypatch)
    now[0] += 120
    with ThreadPoolExecutor(6) as pool:
        responses = list(pool.map(lambda _: client.post('/api/auth/activity'), range(12)))
    assert all(r.status_code == 204 for r in responses)
    assert sum('set-cookie' in r.headers for r in responses) == 1
    now[0] += 120
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda path: client.post(path), ['/api/auth/activity', '/api/auth/logout']))
    assert responses[1].status_code == 204
    assert client.post('/api/auth/activity').status_code == 401
    with auth.AuthSession() as db:
        assert db.get(auth.Session, auth.digest(raw)) is None


def test_activity_requires_csrf_origin_and_session_not_integration_token(client):
    for headers in ({'X-CSRF-Token': ''}, {'Origin': 'https://evil.invalid'}, {'Authorization': 'Bearer synthetic'}):
        assert client.post('/api/auth/activity', headers=headers).status_code in {401, 403}
    assert client.get('/api/auth/activity').status_code == 403
    client.cookies.clear()
    assert client.post('/api/auth/activity').status_code == 401


def test_optional_absolute_cap_limits_server_and_cookie_without_default_forced_reauthentication(client, monkeypatch):
    now, _ = clock(client, monkeypatch)
    start = now[0]
    monkeypatch.setattr(settings, 'auth_session_absolute_days', 45)
    now[0] = start + 29 * DAY
    response = client.post('/api/auth/activity')
    assert response.status_code == 204
    assert 'Max-Age=1382400' in response.headers['set-cookie']
    now[0] = start + 45 * DAY
    assert client.post('/api/auth/activity').status_code == 401


def test_devices_have_independent_inactivity_deadlines(client, monkeypatch):
    now, first = clock(client, monkeypatch)
    with auth.AuthSession() as db:
        user = db.scalar(select(auth.User))
        second, _ = auth.new_session(db, user)
        db.commit()
    now[0] += 29 * DAY
    assert client.post('/api/auth/activity').status_code == 204
    now[0] += 2 * DAY
    assert client.get('/api/auth/session').status_code == 200
    assert client.get('/api/auth/session', headers={'Cookie': f'{auth.cookie_name()}={second}'}).status_code == 401


def test_actual_v131_schema_upgrade_preserves_identity_tokens_and_valid_legacy_session(client, monkeypatch):
    from app.integrations import IntegrationToken, create, metadata
    now, raw = clock(client, monkeypatch)
    start = now[0]
    with auth.AuthSession() as db:
        user = db.scalar(select(auth.User))
        original = (user.id, user.username, user.password_hash, user.is_admin, user.is_active)
        token, secret = create(db, user, 'migration-token', ['inventory:read'], start + 90 * DAY)
        original_token = metadata(token) | {'secret_hash': token.secret_hash}
        record = db.get(auth.Session, auth.digest(raw))
        record.expires_at = start + 12 * 3600
        db.commit()
    with auth.auth_engine.begin() as connection:
        connection.exec_driver_sql('ALTER TABLE sessions DROP COLUMN persistent')
        connection.exec_driver_sql('UPDATE auth_schema_version SET version=2')
    auth.initialize()
    with auth.AuthSession() as db:
        user = db.scalar(select(auth.User))
        assert original == (user.id, user.username, user.password_hash, user.is_admin, user.is_active)
        assert db.scalar(text('SELECT version FROM auth_schema_version')) == 4
        token = db.scalar(select(IntegrationToken))
        assert metadata(token) | {'secret_hash': token.secret_hash} == original_token
        assert auth.digest(secret) == token.secret_hash
        assert not db.get(auth.Session, auth.digest(raw)).persistent
    now[0] += 60
    assert client.get('/api/auth/session').status_code == 200
    assert client.post('/api/auth/activity').status_code == 204
    with auth.AuthSession() as db:
        record = db.get(auth.Session, auth.digest(raw))
        assert record.persistent and record.expires_at == now[0] + 30 * DAY
    auth.initialize()  # Migration is idempotent and preserves the converted session.
    assert client.get('/api/auth/session').status_code == 200


def test_expired_legacy_session_is_not_promoted(client, monkeypatch):
    now, raw = clock(client, monkeypatch)
    with auth.AuthSession() as db:
        record = db.get(auth.Session, auth.digest(raw))
        record.persistent = False
        db.commit()
    now[0] += 30 * 60
    assert client.post('/api/auth/activity').status_code == 401


def test_legacy_production_overrides_require_explicit_migration(monkeypatch):
    for name in ('AUTH_SESSION_HOURS', 'AUTH_IDLE_MINUTES', 'AUTH_SESSION_IDLE_DAYS'):
        monkeypatch.delenv(name, raising=False)
    assert Settings().auth_session_idle_days == 30
    assert Settings().auth_session_absolute_days == 0
    monkeypatch.setenv('AUTH_SESSION_HOURS', '12')
    monkeypatch.setenv('AUTH_IDLE_MINUTES', '30')
    with pytest.raises(ValidationError, match='require migration'):
        Settings()
    monkeypatch.setenv('AUTH_SESSION_IDLE_DAYS', '30')
    with pytest.warns(UserWarning, match='Legacy session settings acknowledged'):
        assert Settings().auth_session_idle_days == 30
