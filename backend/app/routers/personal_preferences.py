import json
from typing import Literal

from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel, ConfigDict

from app import auth
from app.routers.authentication import _actor

router = APIRouter(prefix='/api/auth/preferences', tags=['personal preferences'])


class Preferences(BaseModel):
    model_config = ConfigDict(extra='forbid')
    sort: Literal['bestBeforeDate', 'name', 'amount', 'location'] = 'bestBeforeDate'
    view: Literal['flat', 'grouped', 'breakdown'] = 'flat'
    language: Literal['system', 'en', 'de'] = 'system'
    appearance: Literal['system', 'light', 'dark'] = 'system'


def read_values(db, account_id):
    row = db.get(auth.PersonalPreferences, account_id)
    return Preferences.model_validate(json.loads(row.values) if row else {})


def write_actor(db, request):
    actor = _actor(db, request)
    expected = request.headers.get('X-Vorrat-Account')
    if expected is not None and expected != actor.account_id:
        raise HTTPException(409, 'preference_identity_changed')
    return actor


@router.get('', response_model=Preferences)
def read_preferences(request: Request):
    with auth.AuthSession() as db:
        actor = _actor(db, request)
        return read_values(db, actor.account_id)


@router.patch('', response_model=Preferences)
def update_preferences(body: Preferences, request: Request):
    with auth.AuthSession() as db:
        auth.begin_write(db)
        actor = write_actor(db, request)
        values = read_values(db, actor.account_id).model_dump() | body.model_dump(exclude_unset=True)
        result = Preferences.model_validate(values)
        row = db.get(auth.PersonalPreferences, actor.account_id)
        if row is None:
            row = auth.PersonalPreferences(account_id=actor.account_id)
            db.add(row)
        row.values = result.model_dump_json()
        db.commit()
        return result


@router.delete('', response_model=Preferences)
def reset_preferences(request: Request):
    with auth.AuthSession() as db:
        auth.begin_write(db)
        actor = write_actor(db, request)
        row = db.get(auth.PersonalPreferences, actor.account_id)
        if row:
            db.delete(row)
        db.commit()
        return Preferences()
