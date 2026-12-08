"""Removed web archives stay unreachable; external recovery is tested in Docker."""
import pytest
from app.authorization import policy, token_scope
from app.main import app
from app import auth
from sqlalchemy import select


@pytest.mark.parametrize("method,path", [
    ("GET", "/api/backup"), ("HEAD", "/api/backup"),
    ("POST", "/api/backup/restore"), ("GET", "/api/backup/restore"),
    ("POST", "/api/backup"), ("DELETE", "/api/backup"),
])
def test_removed_archive_operations_have_no_route_or_permission(client, method, path):
    assert policy(path, method) is None
    assert token_scope(path, method) is None
    assert not any(p.startswith('/api/backup') for p in app.openapi()['paths'])
    response = client.request(method, path, content=b'not an archive')
    assert response.status_code == 403
    assert 'no-store' in response.headers['cache-control']
    client.cookies.clear()
    assert client.request(method, path).status_code == 401


@pytest.mark.parametrize("path", [
    '/api/backup/', '/api//backup', '/api/./backup', '/api/%62ackup',
    '/api/backup%2frestore', '/api/%2562ackup', '/api/Backup',
    '/api/backup.zip', '/backup', '/api/backup/restore/',
])
def test_alternative_archive_paths_never_reach_a_handler(client, path):
    # httpx normalizes dot segments; the resulting denied route is still safe.
    response = client.post(path, content=b'not an archive', follow_redirects=False)
    assert response.status_code in {400, 403}
    assert not response.has_redirect_location


def test_denied_restore_preserves_inventory_and_identity(client):
    product = client.post('/api/products', json={'name': 'Preserved rice'}).json()
    with auth.AuthSession() as db:
        users = [(u.id, u.username, u.password_hash, u.is_admin) for u in db.scalars(select(auth.User))]
        sessions = list(db.scalars(select(auth.Session.token_hash)))
    assert client.post('/api/backup/restore', content=b'forged identity and inventory').status_code == 403
    assert client.get(f"/api/products/{product['id']}").json()['name'] == 'Preserved rice'
    with auth.AuthSession() as db:
        assert [(u.id, u.username, u.password_hash, u.is_admin) for u in db.scalars(select(auth.User))] == users
        assert list(db.scalars(select(auth.Session.token_hash))) == sessions
    response = client.get('/api/stock/export.csv')
    assert response.status_code == 200
    assert 'stock.csv' in response.headers['content-disposition']


@pytest.mark.parametrize('legacy_format', ['db', 'zip'])
def test_legitimate_legacy_inventory_can_be_recovered_offline(tmp_path, legacy_format):
    # Operator procedure against a trusted synthetic archive, never app ingestion.
    # Intentionally use fixed destinations and explicitly selected ZIP members.
    import shutil
    import sqlite3
    import zipfile
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    from scripts.runtime_fixture import seed, snapshot

    source, recovered = tmp_path / 'source', tmp_path / 'recovered'
    source.mkdir()
    recovered.mkdir()
    config = Config(str(Path(__file__).parents[1] / 'alembic.ini'))
    config.set_main_option('script_location', str(Path(__file__).parents[1] / 'alembic'))
    config.attributes['db_url'] = f"sqlite:///{source / 'vorrat.db'}"
    command.upgrade(config, 'head')
    seed(source)
    expected = snapshot(source)
    if legacy_format == 'zip':
        archive = tmp_path / 'trusted-legacy.zip'
        with zipfile.ZipFile(archive, 'w') as z:
            z.write(source / 'vorrat.db', 'vorrat.db')
            z.write(source / 'uploads/fixture.png', 'uploads/fixture.png')
        with zipfile.ZipFile(archive) as z:
            assert z.namelist() == ['vorrat.db', 'uploads/fixture.png']
            (recovered / 'vorrat.db').write_bytes(z.read('vorrat.db'))
            (recovered / 'uploads').mkdir()
            (recovered / 'uploads/fixture.png').write_bytes(z.read('uploads/fixture.png'))
    else:
        shutil.copy2(source / 'vorrat.db', recovered / 'vorrat.db')
        # A legacy raw database has no photos: corresponding media is separate.
        shutil.copytree(source / 'uploads', recovered / 'uploads')
    config.attributes['db_url'] = f"sqlite:///{recovered / 'vorrat.db'}"
    command.upgrade(config, 'head')
    with sqlite3.connect(f"file:{recovered / 'vorrat.db'}?mode=rw", uri=True) as db:
        assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert not db.execute('PRAGMA foreign_key_check').fetchall()
    assert snapshot(recovered) == expected
    assert not (recovered / 'auth.db').exists()  # legacy exports never held identities
