import json
import time

from fastapi import APIRouter,Depends,HTTPException,Query,Request
from pydantic import BaseModel,ConfigDict
from sqlalchemy import select,exists,text

from app import auth,notifications
from app.db import get_db
from app.models import NotificationEvent,NotificationReceipt
from app.routers.personal_preferences import write_actor

router=APIRouter()


class Preferences(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    enabled:bool=False
    expiring:bool=True
    expired:bool=True
    low_stock:bool=True


def preferences(db,account):
    row=db.get(auth.NotificationPreferences,account)
    return Preferences.model_validate(json.loads(row.values) if row else {})


@router.get('/api/auth/notification-preferences')
def read_preferences(request:Request):
    with auth.AuthSession() as db:
        actor=write_actor(db,request)
        return preferences(db,actor.account_id)


@router.patch('/api/auth/notification-preferences')
def save_preferences(body:Preferences,request:Request):
    with auth.AuthSession() as db:
        auth.begin_write(db);actor=write_actor(db,request)
        result=Preferences.model_validate(preferences(db,actor.account_id).model_dump()|body.model_dump(exclude_unset=True))
        row=db.get(auth.NotificationPreferences,actor.account_id)
        if row is None:row=auth.NotificationPreferences(account_id=actor.account_id);db.add(row)
        row.values=result.model_dump_json();db.commit();return result


def consumer(request):
    identity=request.state.identity
    if identity.get('kind')=='token':return 'token:'+str(identity['token_id']),None
    account=identity['user']['account_id']
    expected=request.headers.get('X-Vorrat-Account')
    if expected is not None and expected!=account:raise HTTPException(409,'preference_identity_changed')
    with auth.AuthSession() as db:prefs=preferences(db,account)
    return 'user:'+account,prefs


@router.get('/api/notification-events')
def events(request:Request,limit:int=Query(50,ge=1,le=100),after:int=Query(0,ge=0,le=2**63-1),db=Depends(get_db)):
    owner,prefs=consumer(request)
    if prefs is not None and not prefs.enabled:return {'items':[],'next_cursor':None,'timezone':'UTC'}
    notifications.synchronize(db)
    query=select(NotificationEvent).where(NotificationEvent.active.is_(True),NotificationEvent.sequence>after,
        ~exists().where(NotificationReceipt.consumer==owner,NotificationReceipt.event_id==NotificationEvent.event_id))
    if prefs is not None:query=query.where(NotificationEvent.kind.in_([key for key in ('expiring','expired','low_stock') if getattr(prefs,key)]))
    rows=db.scalars(query.order_by(NotificationEvent.sequence).limit(limit+1)).all()
    return {'items':[{'event_id':row.event_id,'sequence':row.sequence,'kind':row.kind,'created_at':row.created_at,
                     'snapshot':row.payload} for row in rows[:limit]],
            'next_cursor':rows[limit-1].sequence if len(rows)>limit else None,'timezone':'UTC'}


@router.post('/api/notification-events/{event_id}/ack',status_code=204)
def acknowledge(event_id:str,request:Request,db=Depends(get_db)):
    owner,_=consumer(request)
    db.execute(text('BEGIN IMMEDIATE'))
    event=db.scalar(select(NotificationEvent).where(NotificationEvent.event_id==event_id))
    if event is None:raise HTTPException(404,'notification_not_found')
    if not db.get(NotificationReceipt,(owner,event_id)):
        db.add(NotificationReceipt(consumer=owner,event_id=event_id,acknowledged_at=int(time.time())))
        db.commit()


@router.get('/api/notification-summary')
def summary(request:Request,db=Depends(get_db)):
    _,prefs=consumer(request)
    if prefs is not None and not prefs.enabled:return {'date':notifications.today(),'timezone':'UTC','items':[]}
    candidates=notifications.conditions(db)
    if prefs is not None:candidates=[row for row in candidates if getattr(prefs,row['kind'])]
    return {'date':notifications.today(),'timezone':'UTC','items':[{'kind':row['kind']}|row['payload'] for row in candidates[:1000]],'truncated':len(candidates)>1000}
