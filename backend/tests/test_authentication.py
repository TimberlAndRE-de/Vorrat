import time
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select

from app import auth
from app.config import settings
from conftest import TEST_PASSWORD


def login(client, name="administrator", password=TEST_PASSWORD):
    client.cookies.clear()
    result = client.post("/api/auth/login", json={"username": name, "password": password})
    if result.status_code == 200:
        client.headers["X-CSRF-Token"] = result.json()["csrf_token"]
    return result


def create(client, name="housemate", admin=False):
    result = client.post("/api/auth/users", json={"username": name, "password": TEST_PASSWORD, "is_admin": admin})
    assert result.status_code == 201, result.text
    return result.json()


@pytest.mark.parametrize("method,path", [
    ("GET", "/api/products"), ("POST", "/api/products"),
    ("PATCH", "/api/products/1"), ("DELETE", "/api/stock/1"),
    ("GET", "/api/settings"), ("GET", "/api/stats"),
    ("GET", "/api/shopping-list"), ("GET", "/api/consumption-log"),
    ("GET", "/api/barcode/3017620422003"), ("GET", "/api/backup"),
    ("POST", "/api/backup/restore"), ("GET", "/api/stock/export.csv"),
    ("GET", "/uploads/nonexistent.png"), ("GET", "/docs"),
    ("GET", "/openapi.json"), ("GET", "/api/new-future-route"),
    ("GET", "/api/auth/session"), ("POST", "/api/auth/logout"),
    ("POST", "/api/auth/register"), ("POST", "/api/auth/setup"),
])
def test_anonymous_boundary_is_closed(client, method, path):
    client.cookies.clear()
    result = client.request(method, path)
    assert result.status_code == 401
    assert "no-store" in result.headers["cache-control"]


def test_health_is_public_but_not_its_trailing_slash(client):
    client.cookies.clear()
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/health/").status_code == 400


def test_argon2id_salted_and_password_policy():
    first, second = auth.password_hash(TEST_PASSWORD), auth.password_hash(TEST_PASSWORD)
    assert first.startswith("$argon2id$v=19$m=65536,t=3,p=1$")
    assert first != second
    assert auth.verify_password(first, TEST_PASSWORD)
    assert not auth.verify_password(first, "wrong")
    assert not auth.verify_password("not-a-hash", TEST_PASSWORD)
    for password in ("short", "a" * 129):
        with pytest.raises(Exception):
            auth.password_hash(password)
    assert auth.verify_password(auth.password_hash("  long spaced password  "), "  long spaced password  ")


def test_session_cookie_rotation_and_digests(client):
    old = client.cookies.get(auth.cookie_name())
    result = client.post("/api/auth/login", json={"username": "Administrator", "password": TEST_PASSWORD})
    assert result.status_code == 200
    cookie = result.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Path=/" in cookie
    assert "Domain=" not in cookie
    with auth.AuthSession() as db:
        assert db.get(auth.Session, auth.digest(old)) is None
        record = db.scalar(select(auth.Session))
        assert record.token_hash not in cookie
        assert len(record.token_hash) == 64
    assert "password_hash" not in result.text


def test_secure_cookie_defaults(client, monkeypatch):
    monkeypatch.setattr(settings, "auth_cookie_secure", True)
    assert login(client).json()["detail"] == "https_required"
    result = client.post("https://testserver/api/auth/login", json={"username": "administrator", "password": TEST_PASSWORD})
    assert result.status_code == 200
    assert "__Host-vorrat_session=" in result.headers["set-cookie"]
    assert "Secure" in result.headers["set-cookie"]


@pytest.mark.parametrize("headers", [{"X-CSRF-Token": ""}, {"X-CSRF-Token": "wrong"}, {"Origin": "https://evil.invalid"}, {"Origin": "null"}, {"Sec-Fetch-Site": "cross-site"}])
def test_mutations_require_csrf_and_trusted_origin(client, headers):
    assert client.post("/api/products", json={"name": "blocked"}, headers=headers).status_code == 403
    assert client.get("/api/products").json() == []


def test_login_rejects_cross_origin_and_form_posts(client):
    assert client.post("/api/auth/login", json={"username": "administrator", "password": TEST_PASSWORD}, headers={"Origin": "https://evil.invalid"}).status_code == 403
    assert client.post("/api/auth/login", data={"username": "administrator", "password": TEST_PASSWORD}).status_code in {415, 422}
    assert client.options("/api/products", headers={"Origin": "https://evil.invalid", "Access-Control-Request-Method": "POST"}).status_code == 400


def test_logout_and_logout_all_revoke_server_side(client):
    token = client.cookies.get(auth.cookie_name())
    assert client.post("/api/auth/logout").status_code == 204
    client.cookies.set(auth.cookie_name(), token)
    assert client.get("/api/products").status_code == 401
    assert login(client).status_code == 200
    first = client.cookies.get(auth.cookie_name())
    assert login(client).status_code == 200
    assert client.post("/api/auth/logout-all").status_code == 204
    client.cookies.set(auth.cookie_name(), first)
    assert client.get("/api/auth/session").status_code == 401


@pytest.mark.parametrize("field", ["expires_at", "last_seen"])
def test_expiration_is_enforced_server_side(client, field):
    with auth.AuthSession() as db:
        record = db.scalar(select(auth.Session))
        setattr(record, field, int(time.time()) - 86400)
        db.commit()
    assert client.get("/api/products").status_code == 401


@pytest.mark.parametrize("name", ["administrator", "missing-user"])
def test_account_throttle_is_persistent_and_generic(client, name):
    for _ in range(5):
        result = login(client, name, "incorrect")
        assert result.status_code == 401
        assert result.json()["detail"] == "invalid_credentials"
    result = login(client, name, TEST_PASSWORD)
    assert result.status_code == 429
    assert 1 <= int(result.headers["retry-after"]) <= 900
    with auth.AuthSession() as db:
        assert len(list(db.scalars(select(auth.LoginBucket)))) == 3


def test_ip_throttle_prevents_username_rotation(client):
    for i in range(30):
        assert login(client, f"unknown-{i}", "incorrect").status_code == 401
    assert login(client, "another-user", "incorrect").status_code == 429


def test_regular_user_has_shared_inventory_but_no_administration(client):
    product = client.post("/api/products", json={"name": "Shared rice"}).json()
    member = create(client)
    assert login(client, member["username"]).status_code == 200
    assert client.get("/api/products").json()[0]["id"] == product["id"]
    assert client.patch(f"/api/products/{product['id']}", json={"name": "Shared pasta"}).status_code == 200
    for method, path in [("GET", "/api/auth/users"), ("POST", "/api/auth/users"), ("PATCH", "/api/auth/users/1"), ("DELETE", "/api/auth/users/1"), ("GET", "/api/backup"), ("POST", "/api/backup/restore")]:
        assert client.request(method, path, json={"username": "intruder", "password": TEST_PASSWORD}).status_code == 403
    assert client.get("/api/health").status_code == 200


@pytest.mark.parametrize("method,payload", [("PATCH", {"is_admin": False}), ("PATCH", {"is_active": False}), ("DELETE", None)])
def test_last_active_admin_cannot_be_removed(client, method, payload):
    assert client.request(method, "/api/auth/users/1", json=payload).status_code == 409
    assert client.get("/api/auth/session").json()["user"]["is_admin"] is True


def test_password_change_requires_old_password_and_revokes_all(client):
    token = client.cookies.get(auth.cookie_name())
    assert client.post("/api/auth/password", json={"current_password": "wrong", "new_password": "changed-password-long"}).status_code == 400
    assert client.post("/api/auth/password", json={"current_password": TEST_PASSWORD, "new_password": "changed-password-long"}).status_code == 204
    client.cookies.set(auth.cookie_name(), token)
    assert client.get("/api/auth/session").status_code == 401
    assert login(client).status_code == 401
    assert login(client, password="changed-password-long").status_code == 200


@pytest.mark.parametrize("change", [{"is_active": False}, {"is_admin": True}, {"password": "reset-password-long-enough"}])
def test_admin_changes_revoke_target_sessions(client, change):
    user = create(client)
    login(client, user["username"])
    token = client.cookies.get(auth.cookie_name())
    login(client)
    assert client.patch(f"/api/auth/users/{user['id']}", json=change).status_code == 200
    client.cookies.clear()
    client.cookies.set(auth.cookie_name(), token)
    assert client.get("/api/auth/session").status_code == 401


def test_normalized_unique_username_and_user_delete(client):
    user = create(client)
    assert client.post("/api/auth/users", json={"username": "HouseMate", "password": TEST_PASSWORD}).status_code == 409
    assert client.post("/api/auth/users", json={"username": "../bad", "password": TEST_PASSWORD}).status_code == 422
    assert client.delete(f"/api/auth/users/{user['id']}").status_code == 204


def test_concurrent_last_admin_protection(client):
    second = create(client, "second-admin", True)
    first_cookie = client.cookies.get(auth.cookie_name())
    first_csrf = client.headers["X-CSRF-Token"]
    login(client, second["username"])
    second_cookie = client.cookies.get(auth.cookie_name())
    second_csrf = client.headers["X-CSRF-Token"]
    def demote(args):
        uid, cookie, csrf = args
        return client.patch(f"/api/auth/users/{uid}", json={"is_admin": False}, headers={"Cookie": f"{auth.cookie_name()}={cookie}", "X-CSRF-Token": csrf}).status_code
    with ThreadPoolExecutor(2) as pool:
        statuses = list(pool.map(demote, [(1, first_cookie, first_csrf), (second["id"], second_cookie, second_csrf)]))
    assert sorted(statuses) == [200, 409]


def test_no_bearer_or_url_token_fallback(client):
    assert client.get("/api/products", headers={"Authorization": "Bearer future-token"}).status_code == 401
    cookie = client.cookies.get(auth.cookie_name())
    client.cookies.clear()
    assert client.get(f"/api/products?token={cookie}").status_code == 401


def test_bootstrap_refuses_existing_users(client):
    with pytest.raises(RuntimeError, match="already exists"):
        auth.bootstrap("other-admin", TEST_PASSWORD)


def test_identity_database_cannot_equal_inventory(client, monkeypatch):
    monkeypatch.setattr(settings, "database_url", settings.auth_database_url)
    with pytest.raises(RuntimeError, match="separate"):
        auth.initialize()


def test_initial_bootstrap_is_one_time_and_fail_closed(client):
    client.cookies.clear()
    with auth.AuthSession() as db:
        db.execute(auth.delete(auth.Session))
        db.execute(auth.delete(auth.User))
        db.commit()
    assert client.get("/api/products").status_code == 401
    auth.bootstrap("first-admin", TEST_PASSWORD)
    assert login(client, "first-admin").status_code == 200
    assert client.get("/api/auth/session").json()["user"]["is_admin"] is True
    with pytest.raises(RuntimeError):
        auth.bootstrap("second-admin", TEST_PASSWORD)


def test_concurrent_bootstrap_creates_exactly_one_admin(client):
    client.cookies.clear()
    with auth.AuthSession() as db:
        db.execute(auth.delete(auth.Session))
        db.execute(auth.delete(auth.User))
        db.commit()
    def run(name):
        try:
            auth.bootstrap(name, TEST_PASSWORD)
            return True
        except RuntimeError:
            return False
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(run, ["first-admin", "other-admin"])) == [False, True]


def test_validation_never_echoes_password(client):
    secret = "sensitive-but-too-long" * 20
    result = client.post("/api/auth/users", json={"username": "test-user", "password": secret})
    assert result.status_code == 422
    assert secret not in result.text
    assert result.json()["detail"] == "password_length"


def test_session_and_media_are_private_and_not_cacheable(client, tmp_path):
    from test_product_barcodes_and_image import PNG_BYTES
    (tmp_path / "uploads" / "private.png").write_bytes(PNG_BYTES)
    result = client.get("/uploads/private.png")
    assert result.status_code == 200
    assert result.content == PNG_BYTES
    assert result.headers["cache-control"] == "private, no-store, max-age=0"
    assert "Cookie" in result.headers["vary"]
    client.cookies.clear()
    assert client.get("/uploads/private.png").status_code == 401


def test_legacy_or_forged_inventory_restore_cannot_replace_identity(client, tmp_path, monkeypatch):
    import sqlite3
    from sqlalchemy import create_engine
    from app.routers import backup
    from test_backup import _make_vorrat_sqlite_file
    target, old = tmp_path / "inventory.db", tmp_path / "legacy.db"
    _make_vorrat_sqlite_file(target, "current")
    _make_vorrat_sqlite_file(old, "legacy")
    # Even identity-shaped tables in a malicious inventory backup cannot
    # create accounts or revive sessions in the separate identity database.
    with sqlite3.connect(old) as db:
        db.execute("CREATE TABLE users (username TEXT, password_hash TEXT, is_admin INTEGER)")
        db.execute("INSERT INTO users VALUES ('attacker', 'forged', 1)")
        db.execute("CREATE TABLE sessions (token_hash TEXT)")
        db.execute("INSERT INTO sessions VALUES ('revoked')")
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{target}")
    engine = create_engine(f"sqlite:///{target}")
    monkeypatch.setattr(backup, "engine", engine)
    token = client.cookies.get(auth.cookie_name())
    assert client.post("/api/backup/restore", files={"file": ("legacy.db", old.read_bytes())}).status_code == 200
    assert client.get("/api/auth/session").json()["user"]["username"] == "administrator"
    with auth.AuthSession() as db:
        assert db.scalar(select(auth.User).where(auth.User.username == "attacker")) is None
        assert db.get(auth.Session, "revoked") is None
    assert client.post("/api/auth/logout").status_code == 204
    client.cookies.set(auth.cookie_name(), token)
    assert client.get("/api/auth/session").status_code == 401
    engine.dispose()


def test_csrf_is_bound_to_each_session(client):
    first = client.headers["X-CSRF-Token"]
    assert login(client).status_code == 200
    assert client.post("/api/products", json={"name": "blocked"}, headers={"X-CSRF-Token": first}).status_code == 403
    assert client.post("/api/products", json={"name": "allowed"}).status_code == 201


def test_idle_timeout_slides_without_extending_absolute_expiry(client):
    with auth.AuthSession() as db:
        record = db.scalar(select(auth.Session))
        record.last_seen = int(time.time()) - 120
        expiry = record.expires_at
        db.commit()
    assert client.get("/api/products").status_code == 200
    with auth.AuthSession() as db:
        record = db.scalar(select(auth.Session))
        assert record.last_seen >= int(time.time()) - 5
        assert record.expires_at == expiry


def test_expired_login_limit_recovers_without_restart(client, monkeypatch):
    start = int(time.time())
    monkeypatch.setattr(auth.time, "time", lambda: start)
    for _ in range(5):
        assert login(client, "unknown", "wrong").status_code == 401
    assert login(client, "unknown", "wrong").status_code == 429
    monkeypatch.setattr(auth.time, "time", lambda: start + 901)
    assert login(client).status_code == 200


def test_concurrent_login_budget_is_atomic(client):
    def attempt(_):
        try:
            auth.throttle("same-user", "same-address")
            return 200
        except Exception as error:
            return error.status_code
    with ThreadPoolExecutor(8) as pool:
        statuses = list(pool.map(attempt, range(12)))
    assert statuses.count(200) == 5
    assert statuses.count(429) == 7


def test_global_budget_limits_rotating_users_and_addresses(client):
    with auth.AuthSession() as db:
        db.add(auth.LoginBucket(key=auth.digest("global"), started_at=int(time.time()), attempts=100))
        db.commit()
    with pytest.raises(Exception) as result:
        auth.throttle("new-user", "new-address")
    assert result.value.status_code == 429


@pytest.mark.parametrize("origins", [["*"], ["null"], ["https://example.com/path"], ["https://user:password@example.com"]])
def test_cors_configuration_requires_explicit_origins(origins):
    from app.config import Settings
    with pytest.raises(ValueError):
        Settings(auth_allowed_origins=origins)


def test_authentication_cannot_be_stored_under_public_media(client, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "auth_database_url", f"sqlite:///{tmp_path / 'uploads/auth.db'}")
    with pytest.raises(RuntimeError, match="uploads"):
        auth.initialize()


def test_inactive_account_cannot_log_in(client):
    user = create(client)
    assert client.patch(f"/api/auth/users/{user['id']}", json={"is_active": False}).status_code == 200
    result = login(client, user["username"])
    assert result.status_code == 401 and result.json()["detail"] == "invalid_credentials"


@pytest.mark.skipif(sys.platform == "win32", reason="Windows getpass uses its console; subprocess CLI is tested on Linux")
def test_local_cli_bootstrap_and_revoke_do_not_print_credentials(tmp_path):
    import os
    import sqlite3
    import subprocess
    import sys
    database = tmp_path / "cli-auth.db"
    env = {**os.environ, "AUTH_DATABASE_URL": f"sqlite:///{database}", "UPLOADS_DIR": str(tmp_path / "photos")}
    command = [sys.executable, "-m", "app.auth_admin", "bootstrap"]
    # Bytes prevent Windows newline translation from changing the password
    # when the local CLI is exercised through a Linux-style pipe.
    data = f"cli-admin\n{TEST_PASSWORD}\n{TEST_PASSWORD}\n".encode()
    result = subprocess.run(command, input=data, capture_output=True, env=env, timeout=30)
    assert result.returncode == 0, result.stderr
    assert TEST_PASSWORD.encode() not in result.stdout + result.stderr
    with sqlite3.connect(database) as db:
        encoded = db.execute("SELECT password_hash FROM users").fetchone()[0]
        assert auth.verify_password(encoded, TEST_PASSWORD)
        db.execute("INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?)", ("test-digest", 1, "csrf", 1, 1, 9999999999))
    again = subprocess.run(command, input=data, capture_output=True, env=env, timeout=30)
    assert again.returncode != 0
    result = subprocess.run([sys.executable, "-m", "app.auth_admin", "revoke-sessions"], capture_output=True, env=env, timeout=30)
    assert result.returncode == 0
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX identity file permissions")
def test_identity_file_is_private_before_credentials_are_written(client):
    from pathlib import Path
    from sqlalchemy.engine import make_url
    path = Path(make_url(settings.auth_database_url).database)
    assert path.stat().st_mode & 0o777 == 0o600
