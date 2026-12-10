"""Independent identity store and fail-closed request boundary.

Opaque session tokens never enter database rows. Only their
SHA-256 digests are stored. No JWT, URL credential or integration-token fallback.
SQLite write transactions serialize bootstrap, throttling and last-admin changes
across threads/processes; inventory ownership remains household-wide.
"""
from __future__ import annotations

import hashlib
import re
import secrets
import threading
import time
import uuid
from pathlib import Path

from argon2 import PasswordHasher, Type
from argon2.exceptions import VerificationError, InvalidHashError
from fastapi import HTTPException, Request
from sqlalchemy import Boolean, ForeignKey, Integer, String, Index, create_engine, delete, event, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from app.config import settings


class AuthBase(DeclarativeBase):
    pass


class User(AuthBase):
    __tablename__ = "users"
    __table_args__ = (Index("ix_users_account_id", "account_id", unique=True),)
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str] = mapped_column(String)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    account_id: Mapped[str] = mapped_column(String(36), default=lambda: str(uuid.uuid4()))


class PersonalPreferences(AuthBase):
    __tablename__ = "personal_preferences"
    account_id: Mapped[str] = mapped_column(ForeignKey("users.account_id", ondelete="CASCADE"), primary_key=True)
    values: Mapped[str] = mapped_column(String(512), default="{}")


class NotificationPreferences(AuthBase):
    __tablename__ = 'notification_preferences'
    account_id: Mapped[str] = mapped_column(ForeignKey('users.account_id', ondelete='CASCADE'), primary_key=True)
    values: Mapped[str] = mapped_column(String(256), default='{}')


class Session(AuthBase):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[int] = mapped_column(Integer)
    last_seen: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[int] = mapped_column(Integer, index=True)
    persistent: Mapped[bool] = mapped_column(Boolean, default=True, server_default="0")


class LoginBucket(AuthBase):
    __tablename__ = "login_buckets"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    started_at: Mapped[int] = mapped_column(Integer)
    attempts: Mapped[int] = mapped_column(Integer)


auth_engine = create_engine(settings.auth_database_url, connect_args={"check_same_thread": False, "timeout": 15})


@event.listens_for(auth_engine, "connect")
def _foreign_keys(connection, _):
    connection.execute("PRAGMA foreign_keys=ON")


AuthSession = sessionmaker(bind=auth_engine, expire_on_commit=False)
hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=1, type=Type.ID)
_hash_slots = threading.BoundedSemaphore(4)
_dummy_hash = hasher.hash(secrets.token_urlsafe(32))


def initialize() -> None:
    auth_url = make_url(settings.auth_database_url)
    inventory_url = make_url(settings.database_url)
    if auth_url.drivername != "sqlite" or not auth_url.database or auth_url.database == ":memory:":
        raise RuntimeError("AUTH_DATABASE_URL must name a persistent separate SQLite file")
    if inventory_url.database and Path(auth_url.database).resolve() == Path(inventory_url.database).resolve():
        raise RuntimeError("Identity and inventory databases must be separate")
    if Path(auth_url.database).resolve().is_relative_to(Path(settings.uploads_dir).resolve()):
        raise RuntimeError("Identity database must not be stored in the uploads directory")
    # Restrict the file before writing any password verifier, including during
    # first startup. Serialize schema creation across local CLI/server workers.
    path = Path(auth_url.database)
    path.touch(mode=0o600, exist_ok=True)
    path.chmod(0o600)
    with auth_engine.connect() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        # v1 was unversioned; v2 adds tokens; v3 marks legacy sessions without
        # changing their deadlines or touching identity/inventory data. Fail before any DDL
        # when opened by an older application against a future schema.
        from app import integrations  # noqa: F401 (register identity v2 tables)
        from sqlalchemy import inspect
        versioned = inspect(connection).has_table("auth_schema_version")
        version = connection.exec_driver_sql("SELECT version FROM auth_schema_version WHERE id=1").scalar() if versioned else 1
        if version not in {1, 2, 3, 4, 5}:
            raise RuntimeError("Unsupported identity schema version")
        if inspect(connection).has_table("users"):
            if "account_id" not in {column["name"] for column in inspect(connection).get_columns("users")}:
                connection.exec_driver_sql("ALTER TABLE users ADD COLUMN account_id VARCHAR(36)")
            for user_id in connection.exec_driver_sql("SELECT id FROM users WHERE account_id IS NULL").scalars().all():
                connection.exec_driver_sql("UPDATE users SET account_id=? WHERE id=?", (str(uuid.uuid4()), user_id))
            connection.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_account_id ON users(account_id)")
        AuthBase.metadata.create_all(connection)
        if "persistent" not in {column["name"] for column in inspect(connection).get_columns("sessions")}:
            connection.exec_driver_sql("ALTER TABLE sessions ADD COLUMN persistent BOOLEAN NOT NULL DEFAULT 0")
        connection.exec_driver_sql("CREATE TABLE IF NOT EXISTS auth_schema_version (id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL)")
        connection.exec_driver_sql("INSERT INTO auth_schema_version VALUES (1, 5) ON CONFLICT(id) DO UPDATE SET version=5")
        connection.commit()


def username(value: str) -> str:
    value = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{2,63}", value):
        raise HTTPException(422, "invalid_username")
    return value


def password_hash(password: str) -> str:
    if not 15 <= len(password) <= 128:
        raise HTTPException(422, "password_length")
    with _hash_slots:
        return hasher.hash(password)


def verify_password(encoded: str, password: str) -> bool:
    with _hash_slots:
        try:
            return hasher.verify(encoded, password)
        except (VerificationError, InvalidHashError):
            return False


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def cookie_name() -> str:
    return "__Host-vorrat_session" if settings.auth_cookie_secure else "vorrat_session"


def public_user(user: User) -> dict:
    return {"id": user.id, "account_id": user.account_id, "username": user.username, "is_admin": user.is_admin, "is_active": user.is_active}


def begin_write(db) -> None:
    db.execute(text("BEGIN IMMEDIATE"))


def throttle(identity: str, address: str) -> None:
    now = int(time.time())
    with AuthSession() as db:
        begin_write(db)
        db.execute(delete(LoginBucket).where(LoginBucket.started_at <= now - 900))
        buckets = [("user:" + identity, 5), ("ip:" + address, 30), ("global", 100)]
        loaded = []
        for key, limit in buckets:
            bucket = db.get(LoginBucket, digest(key))
            if bucket and bucket.attempts >= limit:
                raise HTTPException(429, "login_rate_limited", headers={"Retry-After": str(max(1, bucket.started_at + 900 - now))})
            loaded.append((key, bucket))
        for key, bucket in loaded:
            if bucket:
                bucket.attempts += 1
            else:
                db.add(LoginBucket(key=digest(key), started_at=now, attempts=1))
        db.commit()


def check_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    allowed = {settings.public_origin or str(request.base_url).rstrip("/"), *settings.auth_allowed_origins}
    if origin is not None and origin not in allowed:
        raise HTTPException(403, "origin_rejected")
    if request.headers.get("sec-fetch-site") == "cross-site" and origin not in settings.auth_allowed_origins:
        raise HTTPException(403, "origin_rejected")


def session_expired(record, now):
    idle = settings.auth_session_idle_days * 86400 if record.persistent else (settings.auth_idle_minutes or 30) * 60
    absolute = settings.auth_session_absolute_days * 86400
    return (record.expires_at <= now or record.last_seen + idle <= now
            or bool(absolute and record.created_at + absolute <= now))


def set_session_cookie(response, token, record, now=None):
    from datetime import datetime, timezone
    now = int(time.time()) if now is None else now
    deadline = record.expires_at
    if settings.auth_session_absolute_days:
        deadline = min(deadline, record.created_at + settings.auth_session_absolute_days * 86400)
    response.set_cookie(cookie_name(), token, httponly=True, secure=settings.auth_cookie_secure,
                        samesite="strict", path="/", max_age=max(0, deadline - now),
                        expires=datetime.fromtimestamp(deadline, timezone.utc))


def authenticate(request: Request) -> dict:
    # Bearer API tokens get a separate scoped validator under issue #2.
    if request.headers.get("authorization"):
        raise HTTPException(401, "authentication_required")
    raw = request.cookies.get(cookie_name(), "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", raw):
        raise HTTPException(401, "authentication_required")
    if settings.auth_cookie_secure and request.url.scheme != "https":
        raise HTTPException(400, "https_required")
    now = int(time.time())
    with AuthSession() as db:
        record = db.get(Session, digest(raw))
        user = db.get(User, record.user_id) if record else None
        if not record or not user or not user.is_active or session_expired(record, now):
            if record and session_expired(record, now):
                db.execute(delete(Session).where(Session.token_hash == record.token_hash, Session.expires_at == record.expires_at,
                                                Session.last_seen == record.last_seen))
                db.commit()
            raise HTTPException(401, "authentication_required")
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            check_origin(request)
            supplied = request.headers.get("x-csrf-token", "")
            if not re.fullmatch(r"[a-f0-9]{64}", supplied) or not secrets.compare_digest(supplied, record.csrf_token):
                raise HTTPException(403, "csrf_rejected")
        result = {"user": public_user(user), "csrf_token": record.csrf_token, "session_hash": record.token_hash}
        return result


def new_session(db, user: User, old_cookie: str | None = None) -> tuple[str, Session]:
    now = int(time.time())
    db.execute(delete(Session).where(Session.expires_at <= now))
    if old_cookie:
        db.execute(delete(Session).where(Session.token_hash == digest(old_cookie)))
    # Bound stored credentials even for legitimate repeated sign-ins.
    ids = list(db.scalars(select(Session.token_hash).where(Session.user_id == user.id).order_by(Session.created_at.desc())))
    if len(ids) >= 10:
        db.execute(delete(Session).where(Session.token_hash.in_(ids[9:])))
    token = secrets.token_urlsafe(32)
    session = Session(token_hash=digest(token), user_id=user.id, csrf_token=secrets.token_hex(32),
                      created_at=now, last_seen=now, expires_at=now + settings.auth_session_idle_days * 86400,
                      persistent=True)
    db.add(session)
    return token, session


def bootstrap(name: str, password: str) -> None:
    name = username(name)
    encoded = password_hash(password)
    initialize()
    with AuthSession() as db:
        begin_write(db)
        if db.scalar(select(User.id).limit(1)) is not None:
            raise RuntimeError("Initial administrator already exists; use account management")
        db.add(User(username=name, password_hash=encoded, is_admin=True, is_active=True))
        db.commit()
