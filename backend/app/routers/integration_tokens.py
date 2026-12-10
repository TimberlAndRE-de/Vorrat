import time

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select

from app import auth, integrations
from app.routers.authentication import _actor
from app.authorization import SCOPES

router = APIRouter(prefix="/api/auth/tokens", tags=["integration tokens"])


class CreateToken(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=100)
    scopes: list[str] = Field(min_length=1, max_length=len(SCOPES))
    expires_at: int

    @field_validator("name")
    @classmethod
    def descriptive_name(cls, value):
        value = value.strip()
        if not value or any(ord(c) < 32 for c in value):
            raise ValueError("Invalid token name")
        return value


@router.get("")
def list_tokens(request: Request):
    with auth.AuthSession() as db:
        _actor(db, request, admin=True)
        return [integrations.metadata(t) for t in db.scalars(select(integrations.IntegrationToken).order_by(integrations.IntegrationToken.id))]


@router.post("", status_code=201)
def create_token(body: CreateToken, request: Request):
    with auth.AuthSession() as db:
        auth.begin_write(db)
        actor = _actor(db, request, admin=True)
        token, secret = integrations.create(db, actor, body.name, body.scopes, body.expires_at)
        result = integrations.metadata(token) | {"secret": secret}
        db.commit()
        return result


@router.delete("/{token_id}", status_code=204)
def revoke_token(token_id: int, request: Request):
    with auth.AuthSession() as db:
        auth.begin_write(db)
        _actor(db, request, admin=True)
        token = db.get(integrations.IntegrationToken, token_id)
        if not token:
            raise HTTPException(404, "token_not_found")
        if token.revoked_at is None:
            token.revoked_at = int(time.time())
        db.commit()
