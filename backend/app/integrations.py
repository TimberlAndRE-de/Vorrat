"""Hashed integration credentials; never a browser-session fallback."""
import re
import secrets
import time

from fastapi import HTTPException
from sqlalchemy import ForeignKey, Integer, String, select, update
from sqlalchemy.orm import Mapped, mapped_column

from app import auth
from app.authorization import SCOPES
from app.config import settings


class IntegrationToken(auth.AuthBase):
    __tablename__ = "integration_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    secret_hash: Mapped[str] = mapped_column(String(64), unique=True)
    creator_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    scopes: Mapped[str] = mapped_column(String)
    created_at: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[int] = mapped_column(Integer)
    last_used_at: Mapped[int | None] = mapped_column(Integer, nullable=True)
    revoked_at: Mapped[int | None] = mapped_column(Integer, nullable=True)


def metadata(token):
    return {key: getattr(token, key) for key in (
        "id", "name", "creator_id", "created_at", "expires_at", "last_used_at", "revoked_at"
    )} | {"scopes": token.scopes.split(" ")}


def create(db, actor, name, scopes, expires_at):
    now = int(time.time())
    if not scopes or not set(scopes) <= SCOPES or len(scopes) != len(set(scopes)):
        raise HTTPException(422, "invalid_token_scopes")
    if not now < expires_at <= now + 366 * 86400:
        raise HTTPException(422, "invalid_token_expiry")
    # 256 random bits; the prefix identifies a credential type, not an account.
    secret = "vrt_" + secrets.token_urlsafe(32)
    token = IntegrationToken(name=name.strip(), secret_hash=auth.digest(secret), creator_id=actor.id,
                             scopes=" ".join(sorted(scopes)), created_at=now, expires_at=expires_at)
    db.add(token)
    db.flush()
    return token, secret


def authenticate(request, required_scope):
    # Even an expired/session-looking cookie makes the credential mode ambiguous.
    if any(key in request.cookies for key in ("__Host-vorrat_session", "vorrat_session")):
        raise HTTPException(401, "ambiguous_credentials")
    if settings.auth_cookie_secure and request.url.scheme != "https":
        raise HTTPException(400, "https_required")
    header = request.headers.get("authorization", "")
    if not re.fullmatch(r"Bearer vrt_[A-Za-z0-9_-]{43}", header):
        raise HTTPException(401, "invalid_token")
    now = int(time.time())
    with auth.AuthSession() as db:
        auth.begin_write(db)
        token = db.scalar(select(IntegrationToken).where(IntegrationToken.secret_hash == auth.digest(header[7:])))
        creator = db.get(auth.User, token.creator_id) if token and token.creator_id else None
        if not token or token.revoked_at is not None or token.expires_at <= now or not creator or not creator.is_active or not creator.is_admin:
            raise HTTPException(401, "invalid_token")
        if required_scope is None or required_scope not in token.scopes.split(" "):
            raise HTTPException(403, "token_scope_denied")
        # A concurrent revocation must not be overwritten by last-used writes.
        db.execute(update(IntegrationToken).where(IntegrationToken.id == token.id,
                   IntegrationToken.revoked_at.is_(None), IntegrationToken.expires_at > now).values(last_used_at=now))
        scopes = token.scopes.split(" ")
        db.commit()
        return {"kind": "token", "scopes": scopes, "token_id": token.id}


def revoke_user_tokens(db, user_id):
    db.execute(update(IntegrationToken).where(IntegrationToken.creator_id == user_id,
               IntegrationToken.revoked_at.is_(None)).values(revoked_at=int(time.time())))
