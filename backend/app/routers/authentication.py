import time

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app import auth, integrations
from app.config import settings

router = APIRouter(prefix="/api/auth", tags=["authentication"])


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=15, max_length=128)


class CreateUser(Credentials):
    password: str = Field(min_length=15, max_length=128)
    is_admin: bool = False


class UpdateUser(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_admin: bool | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=15, max_length=128)
    username: str | None = Field(default=None, min_length=3, max_length=64)


def _actor(db, request, *, admin=False):
    user = db.get(auth.User, request.state.identity["user"]["id"])
    # Re-check inside the write lock: a concurrent demotion cannot authorize
    # a later user-management write based on an earlier middleware snapshot.
    if not user or not user.is_active:
        raise HTTPException(401, "authentication_required")
    record = db.get(auth.Session, request.state.identity["session_hash"])
    if not record or auth.session_expired(record, int(time.time())):
        raise HTTPException(401, "authentication_required")
    if admin and not user.is_admin:
        raise HTTPException(403, "administrator_required")
    return user


@router.post("/login")
def login(body: Credentials, request: Request, response: Response):
    auth.check_origin(request)
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
        raise HTTPException(415, "json_required")
    if settings.auth_cookie_secure and request.url.scheme != "https":
        raise HTTPException(400, "https_required")
    name = body.username.strip().lower()
    # Malformed/nonexistent/inactive names have the same credential response.
    auth.throttle(name, request.client.host if request.client else "unknown")
    with auth.AuthSession() as db:
        user = db.scalar(select(auth.User).where(auth.User.username == name))
        encoded = user.password_hash if user else auth._dummy_hash
        valid = auth.verify_password(encoded, body.password)
        if not valid or not user or not user.is_active:
            raise HTTPException(401, "invalid_credentials")
        user_id = user.id
    with auth.AuthSession() as db:
        auth.begin_write(db)
        user = db.get(auth.User, user_id)
        if not user or not user.is_active or user.password_hash != encoded:
            raise HTTPException(401, "invalid_credentials")
        if auth.hasher.check_needs_rehash(encoded):
            user.password_hash = auth.password_hash(body.password)
        token, record = auth.new_session(db, user, request.cookies.get(auth.cookie_name()))
        db.commit()
        auth.set_session_cookie(response, token, record)
        return {"user": auth.public_user(user), "csrf_token": record.csrf_token}


@router.get("/session")
def session(request: Request):
    return {key: request.state.identity[key] for key in ("user", "csrf_token")}


@router.post("/activity", status_code=204)
def activity(request: Request, response: Response):
    # Explicit foreground interaction only. Authentication probes, polling,
    # health/static/media reads and automatic refreshes never renew sessions.
    now = int(time.time())
    with auth.AuthSession() as db:
        _actor(db, request)
        record = db.get(auth.Session, request.state.identity["session_hash"])
        if record and record.persistent and record.last_seen > now - settings.auth_session_renew_seconds:
            return
    with auth.AuthSession() as db:
        auth.begin_write(db)
        _actor(db, request)  # Recheck after the lock; never recreate revoked rows.
        record = db.get(auth.Session, request.state.identity["session_hash"])
        if not record.persistent or record.last_seen <= now - settings.auth_session_renew_seconds:
            record.persistent = True
            record.last_seen = now
            record.expires_at = now + settings.auth_session_idle_days * 86400
            db.execute(delete(auth.Session).where(auth.Session.expires_at <= now))
            db.commit()
            auth.set_session_cookie(response, request.cookies[auth.cookie_name()], record, now)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response):
    with auth.AuthSession() as db:
        db.execute(delete(auth.Session).where(auth.Session.token_hash == request.state.identity["session_hash"]))
        db.commit()
    response.delete_cookie(auth.cookie_name(), path="/", secure=settings.auth_cookie_secure, httponly=True, samesite="strict")


@router.post("/logout-all", status_code=204)
def logout_all(request: Request, response: Response):
    with auth.AuthSession() as db:
        db.execute(delete(auth.Session).where(auth.Session.user_id == request.state.identity["user"]["id"]))
        db.commit()
    response.delete_cookie(auth.cookie_name(), path="/", secure=settings.auth_cookie_secure, httponly=True, samesite="strict")


@router.post("/password", status_code=204)
def change_password(body: PasswordChange, request: Request, response: Response):
    auth.throttle("reauth:" + request.state.identity["user"]["username"], request.client.host if request.client else "unknown")
    encoded = auth.password_hash(body.new_password)
    with auth.AuthSession() as db:
        auth.begin_write(db)
        user = _actor(db, request)
        if not auth.verify_password(user.password_hash, body.current_password):
            raise HTTPException(400, "invalid_current_password")
        user.password_hash = encoded
        integrations.revoke_user_tokens(db, user.id)
        db.execute(delete(auth.Session).where(auth.Session.user_id == user.id))
        db.commit()
    response.delete_cookie(auth.cookie_name(), path="/", secure=settings.auth_cookie_secure, httponly=True, samesite="strict")


@router.get("/users")
def list_users(request: Request):
    with auth.AuthSession() as db:
        _actor(db, request, admin=True)
        return [auth.public_user(u) for u in db.scalars(select(auth.User).order_by(auth.User.username))]


@router.post("/users", status_code=201)
def create_user(body: CreateUser, request: Request):
    name, encoded = auth.username(body.username), auth.password_hash(body.password)
    try:
        with auth.AuthSession() as db:
            auth.begin_write(db)
            _actor(db, request, admin=True)
            user = auth.User(username=name, password_hash=encoded, is_admin=body.is_admin, is_active=True)
            db.add(user)
            db.commit()
            return auth.public_user(user)
    except IntegrityError:
        raise HTTPException(409, "username_exists")


def _protect_last_admin(db, target):
    if target.is_admin and target.is_active:
        remaining = db.scalar(select(func.count()).select_from(auth.User).where(
            auth.User.is_active.is_(True), auth.User.is_admin.is_(True), auth.User.id != target.id))
        if not remaining:
            raise HTTPException(409, "last_administrator")


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: UpdateUser, request: Request):
    encoded = auth.password_hash(body.password) if body.password is not None else None
    with auth.AuthSession() as db:
        auth.begin_write(db)
        _actor(db, request, admin=True)
        user = db.get(auth.User, user_id)
        if not user:
            raise HTTPException(404, "user_not_found")
        if body.is_admin is False or body.is_active is False:
            _protect_last_admin(db, user)
        if body.username is not None:
            name = auth.username(body.username)
            if db.scalar(select(auth.User.id).where(auth.User.username == name, auth.User.id != user_id)):
                raise HTTPException(409, "username_exists")
            user.username = name
        for field in ("is_admin", "is_active"):
            value = getattr(body, field)
            if value is not None:
                setattr(user, field, value)
        if encoded:
            user.password_hash = encoded
        integrations.revoke_user_tokens(db, user.id)
        integrations.revoke_user_tokens(db, user_id)
        db.execute(delete(auth.Session).where(auth.Session.user_id == user_id))
        db.commit()
        return auth.public_user(user)


@router.delete("/users/{user_id}", status_code=204)
def delete_user(user_id: int, request: Request):
    with auth.AuthSession() as db:
        auth.begin_write(db)
        _actor(db, request, admin=True)
        user = db.get(auth.User, user_id)
        if not user:
            raise HTTPException(404, "user_not_found")
        _protect_last_admin(db, user)
        integrations.revoke_user_tokens(db, user_id)
        db.execute(delete(auth.Session).where(auth.Session.user_id == user_id))
        db.execute(delete(auth.PersonalPreferences).where(auth.PersonalPreferences.account_id == user.account_id))
        db.execute(delete(auth.NotificationPreferences).where(auth.NotificationPreferences.account_id == user.account_id))
        db.delete(user)
        db.commit()
