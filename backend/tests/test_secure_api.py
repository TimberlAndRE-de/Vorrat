import io
import json
import sqlite3
import time

import anyio
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select
from starlette.responses import JSONResponse

from app import auth, integrations
from app.authorization import SCOPES
from app.config import Settings, settings
from app.main import app
from app.request_security import RequestSecurity
from conftest import TEST_PASSWORD
from test_product_barcodes_and_image import PNG_BYTES


def create_token(client, scopes=None, **changes):
    response = client.post('/api/auth/tokens', json={
        'name': 'n8n expiry monitor', 'scopes': scopes or ['expiry:read'],
        'expires_at': int(time.time()) + 86400, **changes,
    })
    assert response.status_code == 201, response.text
    return response.json()


def bearer(client, token):
    client.cookies.clear()
    return {'Authorization': 'Bearer ' + token['secret']}


def test_token_secret_is_random_hashed_once_and_metadata_only(client):
    first, second = create_token(client), create_token(client)
    assert first['secret'] != second['secret'] and first['secret'].startswith('vrt_')
    assert first['last_used_at'] is None and first['revoked_at'] is None
    listing = client.get('/api/auth/tokens')
    assert first['secret'] not in listing.text and 'secret_hash' not in listing.text
    with auth.AuthSession() as db:
        row = db.get(integrations.IntegrationToken, first['id'])
        assert row.secret_hash == auth.digest(first['secret'])
        assert row.secret_hash != first['secret']
    headers = bearer(client, first)
    assert client.get('/api/expiry', headers=headers).status_code == 200
    with auth.AuthSession() as db:
        assert db.get(integrations.IntegrationToken, first['id']).last_used_at >= first['created_at']


@pytest.mark.parametrize('scope,allowed', [
    ('inventory:read', ['/api/products', '/api/stock', '/api/categories', '/api/locations']),
    ('statistics:read', ['/api/stats']), ('expiry:read', ['/api/expiry']),
])
def test_scopes_are_independent(client, scope, allowed):
    token = create_token(client, [scope])
    headers = bearer(client, token)
    for path in ['/api/products', '/api/stock', '/api/categories', '/api/locations', '/api/stats', '/api/expiry']:
        result = client.get(path, headers=headers)
        assert result.status_code == (200 if path in allowed else 403), (scope, path, result.text)
    assert client.get('/api/expiry', headers=headers).headers['cache-control'] == 'private, no-store, max-age=0'


@pytest.mark.parametrize('method,path', [
    ('GET', '/api/auth/users'), ('POST', '/api/auth/users'), ('PATCH', '/api/auth/users/1'),
    ('DELETE', '/api/auth/users/1'), ('GET', '/api/auth/tokens'), ('POST', '/api/auth/tokens'),
    ('DELETE', '/api/auth/tokens/1'), ('GET', '/api/auth/session'), ('POST', '/api/auth/login'),
    ('POST', '/api/auth/password'), ('POST', '/api/auth/logout'), ('GET', '/api/backup'),
    ('POST', '/api/backup/restore'), ('GET', '/docs'), ('GET', '/openapi.json'),
    ('GET', '/uploads/photo.png'), ('HEAD', '/uploads/photo.png'), ('GET', '/api/settings'),
    ('GET', '/api/barcode/111'), ('GET', '/api/stock/export.csv'), ('POST', '/api/products'),
    ('PATCH', '/api/stock/1'), ('DELETE', '/api/stock/1'), ('GET', '/api/future-route'),
])
def test_tokens_never_gain_browser_admin_media_or_write_permissions(client, method, path):
    headers = bearer(client, create_token(client, sorted(SCOPES)))
    assert client.request(method, path, headers=headers).status_code == 403


def test_cookie_and_bearer_are_never_combined(client):
    token = create_token(client, ['inventory:read'])
    assert client.get('/api/products', headers={'Authorization': 'Bearer ' + token['secret']}).status_code == 401
    client.cookies.clear()
    client.cookies.set('__Host-vorrat_session', 'expired-cookie')
    assert client.get('/api/products', headers={'Authorization': 'Bearer ' + token['secret']}).status_code == 401


def test_expiration_and_individual_revocation(client):
    first, second = create_token(client), create_token(client)
    assert client.delete(f"/api/auth/tokens/{first['id']}").status_code == 204
    assert client.delete(f"/api/auth/tokens/{first['id']}").status_code == 204
    headers = bearer(client, first)
    assert client.get('/api/expiry', headers=headers).status_code == 401
    headers = bearer(client, second)
    assert client.get('/api/expiry', headers=headers).status_code == 200
    with auth.AuthSession() as db:
        db.get(integrations.IntegrationToken, second['id']).expires_at = int(time.time()) - 1
        db.commit()
    assert client.get('/api/expiry', headers=headers).status_code == 401


@pytest.mark.parametrize('changes', [
    {'scopes': []}, {'scopes': ['admin']}, {'scopes': ['inventory:write']},
    {'scopes': ['expiry:read', 'expiry:read']}, {'expires_at': 1},
    {'expires_at': 9999999999}, {'name': '   '}, {'name': 'x' * 101},
    {'secret': 'chosen-by-attacker'},
])
def test_creation_rejects_invalid_or_escalated_credentials(client, changes):
    response = client.post('/api/auth/tokens', json={
        'name': 'test', 'scopes': ['expiry:read'], 'expires_at': int(time.time()) + 86400, **changes})
    assert response.status_code == 422


def test_regular_user_cannot_manage_tokens(client):
    from test_authentication import create, login
    member = create(client)
    assert login(client, member['username']).status_code == 200
    for method, path in [('GET', '/api/auth/tokens'), ('POST', '/api/auth/tokens'), ('DELETE', '/api/auth/tokens/1')]:
        assert client.request(method, path).status_code == 403


def test_issuer_demotion_permanently_revokes_tokens(client):
    from test_authentication import create, login
    issuer = create(client, 'issuer-admin', True)
    login(client, issuer['username'])
    token = create_token(client)
    login(client)
    assert client.patch(f"/api/auth/users/{issuer['id']}", json={'is_admin': False}).status_code == 200
    assert client.patch(f"/api/auth/users/{issuer['id']}", json={'is_admin': True}).status_code == 200
    headers = bearer(client, token)
    assert client.get('/api/expiry', headers=headers).status_code == 401


def test_expiry_scope_exposes_only_expiry_fields(client):
    from datetime import date, timedelta
    product = client.post('/api/products', json={'name': 'Milk', 'default_open_shelf_life_days': 1}).json()
    stock = client.post('/api/stock', json={'product_id': product['id'], 'amount': 2, 'price': 9.99}).json()
    client.patch(f"/api/stock/{stock['id']}", json={'opened_at': str(date.today() - timedelta(days=2))})
    shelf = client.post('/api/products', json={'name': 'Shelf stable', 'does_not_spoil': True}).json()
    client.post('/api/stock', json={'product_id': shelf['id'], 'amount': 1, 'best_before_date': '2020-01-01'})
    headers = bearer(client, create_token(client))
    result = client.get('/api/expiry', headers=headers)
    assert result.status_code == 200
    assert len(result.json()) == 1
    assert set(result.json()[0]) == {'stock_id', 'product_id', 'product_name', 'effective_expiry_date', 'status'}
    assert result.json()[0]['status'] == 'expired'


def raw_request(path, raw, headers=None, method='GET'):
    messages = []
    async def run():
        scope = {'type': 'http', 'asgi': {'version': '3.0', 'spec_version': '2.4'}, 'http_version': '1.1',
                 'method': method, 'path': path, 'raw_path': raw, 'query_string': b'', 'root_path': '',
                 'scheme': 'http', 'server': ('testserver', 80), 'client': ('127.0.0.1', 123),
                 'headers': headers or [(b'host', b'testserver')]}
        async def receive():
            return {'type': 'http.request', 'body': b'', 'more_body': False}
        async def send(message):
            messages.append(message)
        await app(scope, receive, send)
    anyio.run(run)
    return next(m['status'] for m in messages if m['type'] == 'http.response.start')


@pytest.mark.parametrize('path,raw', [
    ('/api/products', b'/api/%70roducts'), ('/api/products/', b'/api/products/'),
    ('//api/products', b'//api/products'), ('/api/x/../products', b'/api/x/../products'),
    ('/api/backup/restore', b'/api%2fbackup/restore'), ('/api/backup', b'/api/%62ackup'),
    ('/uploads/../auth.db', b'/uploads/%2e%2e/auth.db'), ('/uploads/../../auth.db', b'/uploads/../../auth.db'),
    ('/api/%2fbackup', b'/api/%252fbackup'), ('/api\\backup', b'/api%5cbackup'),
])
def test_alternate_wire_spellings_fail_before_routing(client, path, raw):
    assert raw_request(path, raw) == 400


def test_duplicate_credential_and_host_headers_are_rejected(client):
    for key in [b'host', b'authorization', b'cookie', b'x-csrf-token']:
        headers = [(b'host', b'testserver')]
        if key == b'host': headers.append((key, b'evil.invalid'))
        else: headers.extend([(key, b'one'), (key, b'two')])
        assert raw_request('/api/health', b'/api/health', headers) == 400


def test_future_unclassified_route_fails_closed_even_for_admin(client):
    assert client.get('/api/not-registered').status_code == 403
    assert client.get('/private-future-route').status_code == 403
    client.cookies.clear()
    assert client.get('/api/not-registered').status_code == 401


@pytest.mark.parametrize('value', [['*'], ['0.0.0.0/0'], ['::/0'], ['nas.example']])
def test_proxy_trust_cannot_be_wildcard_or_dns(value):
    with pytest.raises(ValueError):
        Settings(trusted_proxy_ips=value)


def test_untrusted_forwarded_headers_and_hosts_are_rejected(client):
    for headers in [{'Host': 'evil.invalid'}, {'X-Forwarded-For': '1.2.3.4'}, {'X-Forwarded-Proto': 'https'}, {'Forwarded': 'for=1.2.3.4'}, {'X-Real-IP': '1.2.3.4'}]:
        assert client.get('/api/health', headers=headers).status_code == 400


def test_trusted_proxy_chain_uses_rightmost_untrusted_address(client, monkeypatch):
    monkeypatch.setattr(settings, 'trusted_proxy_ips', ['10.0.0.5/32'])
    monkeypatch.setattr(settings, 'trusted_hosts', ['inventory.example'])
    async def echo(scope, receive, send):
        if scope['type'] == 'lifespan':
            while True:
                message = await receive()
                if message['type'] == 'lifespan.startup':
                    await send({'type': 'lifespan.startup.complete'})
                else:
                    await send({'type': 'lifespan.shutdown.complete'})
                    return
        await JSONResponse({'client': scope['client'][0], 'scheme': scope['scheme']})(scope, receive, send)
    with TestClient(RequestSecurity(echo), base_url='http://inventory.example', client=('10.0.0.5', 123)) as proxy:
        result = proxy.get('/', headers={'X-Forwarded-For': '1.2.3.4, 203.0.113.9', 'X-Forwarded-Proto': 'https', 'X-Forwarded-Host': 'evil.invalid'})
        assert result.json() == {'client': '203.0.113.9', 'scheme': 'https'}
        assert proxy.get('/', headers={'X-Forwarded-For': 'bad-address', 'X-Forwarded-Proto': 'https'}).status_code == 400
        assert proxy.get('/', headers={'X-Forwarded-For': '1.2.3.4', 'X-Forwarded-Proto': 'https,http'}).status_code == 400


def test_proxy_https_login_and_source_ip_throttling(client, monkeypatch):
    monkeypatch.setattr(settings, 'trusted_proxy_ips', ['10.0.0.5'])
    monkeypatch.setattr(settings, 'trusted_hosts', ['inventory.example'])
    monkeypatch.setattr(settings, 'auth_cookie_secure', True)
    monkeypatch.setattr(settings, 'public_origin', 'https://inventory.example')
    headers = {'X-Forwarded-For': '198.51.100.4', 'X-Forwarded-Proto': 'https', 'Origin': 'https://inventory.example'}
    with TestClient(app, base_url='http://inventory.example', client=('10.0.0.5', 123)) as proxy:
        response = proxy.post('/api/auth/login', json={'username': 'administrator', 'password': TEST_PASSWORD}, headers=headers)
        assert response.status_code == 200
        assert 'Secure' in response.headers['set-cookie'] and '__Host-vorrat_session=' in response.headers['set-cookie']
        with auth.AuthSession() as db:
            bucket = db.get(auth.LoginBucket, auth.digest('ip:198.51.100.4'))
            assert bucket.attempts == 1
            bucket.attempts = 30
            db.commit()
        headers['X-Forwarded-For'] = '8.8.8.8, 198.51.100.4'
        assert proxy.post('/api/auth/login', json={'username': 'another-name', 'password': TEST_PASSWORD}, headers=headers).status_code == 429


def test_image_validation_limits_cache_and_symlinks(client, tmp_path):
    product = client.post('/api/products', json={'name': 'Photo'}).json()
    path = f"/api/products/{product['id']}/image"
    for body, mime in [(b'<html>active content</html>', 'image/png'), (PNG_BYTES, 'image/jpeg'), (PNG_BYTES[:24], 'image/png')]:
        assert client.post(path, files={'file': ('bad.png', body, mime)}).status_code == 415
    result = client.post(path, files={'file': ('photo.png', PNG_BYTES, 'image/png')})
    url = result.json()['image_url']
    photo = client.get(url)
    assert photo.content == PNG_BYTES and photo.headers['content-type'] == 'image/png'
    assert photo.headers['x-content-type-options'] == 'nosniff'
    assert 'sandbox' in photo.headers['content-security-policy']
    assert 'no-store' in photo.headers['cache-control']
    assert client.head(url).content == b''
    assert client.get(url, headers={'Range': 'bytes=0-8'}).content == PNG_BYTES
    canary = tmp_path / 'secret.png'
    canary.write_bytes(PNG_BYTES)
    link = tmp_path / 'uploads/link.png'
    try: link.symlink_to(canary)
    except OSError: pytest.skip('Symlink creation requires platform support')
    assert client.get('/uploads/link.png').status_code == 404


def test_decompression_and_animation_budgets(client, monkeypatch):
    from app import media
    product = client.post('/api/products', json={'name': 'Budget'}).json()
    monkeypatch.setattr(media, 'MAX_PIXELS', 3)
    assert client.post(f"/api/products/{product['id']}/image", files={'file': ('photo.png', PNG_BYTES, 'image/png')}).status_code == 415
    monkeypatch.setattr(media, 'MAX_PIXELS', 1000)
    monkeypatch.setattr(media, 'MAX_FRAMES', 1)
    stream = io.BytesIO()
    Image.new('RGB', (2, 2), 'red').save(stream, format='GIF', save_all=True, append_images=[Image.new('RGB', (2, 2), 'blue')])
    assert client.post(f"/api/products/{product['id']}/image", files={'file': ('photo.gif', stream.getvalue(), 'image/gif')}).status_code == 415


def test_request_limits_apply_before_parsing_even_without_content_length(client):
    response = client.post('/api/products', content=iter([b'{"name":"', b'x' * 65536, b'"}']), headers={'Content-Type': 'application/json'})
    assert response.status_code == 413
    assert client.post('/api/auth/tokens', content=b'x' * 9000, headers={'Content-Type': 'application/json'}).status_code == 413


def test_identity_v1_upgrade_is_versioned_and_preserves_sessions(client):
    from sqlalchemy import text
    with auth.AuthSession() as db:
        users = [(u.id, u.username, u.password_hash) for u in db.scalars(select(auth.User))]
        sessions = list(db.scalars(select(auth.Session.token_hash)))
    with auth.auth_engine.begin() as connection:
        connection.exec_driver_sql('DROP TABLE integration_tokens')
        connection.exec_driver_sql('DROP TABLE auth_schema_version')
    auth.initialize()
    with auth.AuthSession() as db:
        assert users == [(u.id, u.username, u.password_hash) for u in db.scalars(select(auth.User))]
        assert sessions == list(db.scalars(select(auth.Session.token_hash)))
        assert db.scalar(text('SELECT version FROM auth_schema_version')) == 2
    assert client.get('/api/auth/session').status_code == 200
    with auth.auth_engine.begin() as connection:
        connection.exec_driver_sql('UPDATE auth_schema_version SET version=999')
    with pytest.raises(RuntimeError, match='schema'):
        auth.initialize()


def test_remote_image_pins_dns_and_never_uses_proxy_credentials(monkeypatch):
    from app.routers import products
    original = httpx.Client
    observed = []
    def handle(request):
        observed.append(request)
        return httpx.Response(200, headers={'content-type': 'image/png'}, content=PNG_BYTES)
    def client(**kwargs):
        assert kwargs['trust_env'] is False
        assert kwargs['follow_redirects'] is False
        return original(**kwargs, transport=httpx.MockTransport(handle))
    monkeypatch.setattr(products.httpx, 'Client', client)
    with products._stream_remote('https://cdn.example/photo.png', '1.1.1.1') as response:
        assert response.read() == PNG_BYTES
    request = observed[0]
    assert request.url.host == '1.1.1.1'
    assert request.headers['Host'] == 'cdn.example'
    assert request.extensions['sni_hostname'] == 'cdn.example'
    assert 'authorization' not in request.headers and 'cookie' not in request.headers


@pytest.mark.parametrize('url', ['http://user:password@1.1.1.1/image.png', 'file:///etc/passwd', 'http://224.0.0.1/image.png', 'http://[::ffff:127.0.0.1]/image.png', 'http://0.0.0.0/image.png'])
def test_remote_images_reject_credentials_and_nonpublic_targets(url):
    from app.routers.products import _assert_public_host, _UnsafeRedirectTargetError
    with pytest.raises(_UnsafeRedirectTargetError):
        _assert_public_host(url)


def test_remote_redirect_revalidates_and_cannot_downgrade_https(monkeypatch, tmp_path):
    from app.routers import products
    from test_products import _FakeStreamResponse
    monkeypatch.setattr(products, 'UPLOADS_DIR', tmp_path)
    monkeypatch.setattr(products, '_assert_public_host', lambda url: '1.1.1.1')
    calls = []
    def stream(url, address):
        calls.append(url)
        return _FakeStreamResponse('', [], is_redirect=True, headers={'location': 'http://cdn.example/insecure.png'})
    monkeypatch.setattr(products, '_stream_remote', stream)
    assert products._cache_remote_image('https://cdn.example/secure.png', 1) is None
    assert len(calls) == 1


def test_inventory_restore_cannot_revive_token_state(client, tmp_path, monkeypatch):
    from app.routers import backup
    from test_backup import _make_vorrat_sqlite_file
    from sqlalchemy import create_engine
    token = create_token(client)
    assert client.delete(f"/api/auth/tokens/{token['id']}").status_code == 204
    target, old = tmp_path / 'inventory.db', tmp_path / 'forged.db'
    _make_vorrat_sqlite_file(target, 'current')
    _make_vorrat_sqlite_file(old, 'old')
    with sqlite3.connect(old) as db:
        db.execute('CREATE TABLE integration_tokens (secret_hash TEXT, revoked_at INTEGER)')
        db.execute('INSERT INTO integration_tokens VALUES (?, NULL)', (auth.digest(token['secret']),))
    monkeypatch.setattr(settings, 'database_url', f'sqlite:///{target}')
    engine = __import__('sqlalchemy').create_engine(f'sqlite:///{target}')
    monkeypatch.setattr(backup, 'engine', engine)
    assert client.post('/api/backup/restore', files={'file': ('forged.db', old.read_bytes())}).status_code == 200
    headers = bearer(client, token)
    assert client.get('/api/expiry', headers=headers).status_code == 401
    engine.dispose()


def test_every_existing_api_method_has_an_explicit_policy():
    from app.authorization import policy
    from fastapi.routing import APIRoute
    # FastAPI routers may defer inclusion; traverse the OpenAPI paths as the
    # application actually exposes them, replacing parameter placeholders.
    schema = app.openapi()
    for path, operations in schema['paths'].items():
        sample = path.replace('{product_id}', '1').replace('{entry_id}', '1').replace('{category_id}', '1').replace('{location_id}', '1').replace('{item_id}', '1').replace('{user_id}', '1').replace('{token_id}', '1').replace('{log_id}', '1').replace('{code}', '111').replace('{filename}', 'fixture.png')
        for method in operations:
            if method in {'get', 'post', 'patch', 'delete', 'head'}:
                assert policy(sample, method.upper()) is not None, (method, path)


def test_websocket_routes_have_no_implicit_session_bypass(client):
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect) as error:
        with client.websocket_connect('/api/future-stream'):
            pass
    assert error.value.code == 1008


def test_concurrent_use_and_revocation_cannot_resurrect_a_token(client):
    from concurrent.futures import ThreadPoolExecutor
    token = create_token(client)
    def use():
        return client.get('/api/expiry', headers={'Authorization': 'Bearer ' + token['secret'], 'Cookie': ''}).status_code
    def revoke():
        return client.delete(f"/api/auth/tokens/{token['id']}").status_code
    with ThreadPoolExecutor(2) as pool:
        read, revoked = pool.submit(use), pool.submit(revoke)
        assert read.result() in {200, 401}
        assert revoked.result() == 204
    assert use() == 401
    with auth.AuthSession() as db:
        assert db.get(integrations.IntegrationToken, token['id']).revoked_at is not None


def test_offline_recovery_revokes_all_credentials_but_legacy_command_is_session_only(client, monkeypatch):
    from app.auth_admin import main
    from test_authentication import login
    token = create_token(client)
    monkeypatch.setattr('sys.argv', ['auth_admin', 'revoke-sessions'])
    main()
    assert client.get('/api/auth/session').status_code == 401
    headers = {'Authorization': 'Bearer ' + token['secret'], 'Cookie': ''}
    assert client.get('/api/expiry', headers=headers).status_code == 200
    assert login(client).status_code == 200
    monkeypatch.setattr('sys.argv', ['auth_admin', 'revoke-credentials'])
    main()
    assert client.get('/api/auth/session').status_code == 401
    assert client.get('/api/expiry', headers=headers).status_code == 401
    with auth.AuthSession() as db:
        assert db.get(integrations.IntegrationToken, token['id']).revoked_at is not None
        assert db.get(auth.User, 1).is_active is True


def test_bearer_and_session_credentials_require_https_in_secure_mode(client, monkeypatch):
    token = create_token(client)
    session = client.cookies.get(auth.cookie_name())
    headers = bearer(client, token)
    monkeypatch.setattr(settings, 'auth_cookie_secure', True)
    assert client.get('/api/expiry', headers=headers).status_code == 400
    assert client.get('https://testserver/api/expiry', headers=headers).status_code == 200
    client.cookies.set('__Host-vorrat_session', session)
    assert client.get('/api/products').status_code == 400
    assert client.get('https://testserver/api/products').status_code == 200
