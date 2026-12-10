import base64
import json
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, or_, select, func
from sqlalchemy.orm import Session

from app.activity import KINDS
from app.db import get_db
from app.models import HouseholdActivity as Activity

router = APIRouter(prefix='/api/activity', tags=['household activity'])


@router.get('')
def list_activity(db: Session = Depends(get_db), limit: int = Query(30, ge=1, le=100),
                  cursor: str | None = Query(None, max_length=128), actor_id: UUID | None = None,
                  kind: str | None = Query(None, max_length=40), product_id: int | None = Query(None, ge=1), product_uuid: UUID | None = None, unknown_product: bool = False):
    query = select(Activity)
    if kind is not None:
        if kind not in KINDS:
            raise HTTPException(422, 'invalid_activity_kind')
        query = query.where(Activity.kind == kind)
    if actor_id is not None:
        query = query.where(Activity.actor_id == str(actor_id))
    if product_id is not None and product_uuid is None:
        raise HTTPException(428,'product_lifetime_filter_required')
    if product_uuid is not None:query=query.where(Activity.product_uuid==str(product_uuid))
    if unknown_product:query=query.where(Activity.product_uuid.is_(None))
    if cursor:
        try:
            timestamp, identifier = json.loads(base64.urlsafe_b64decode(cursor + '=' * (-len(cursor) % 4)))
            if type(timestamp) is not int or type(identifier) is not int or not 0 <= timestamp < 2**63 or not 0 < identifier < 2**63:
                raise ValueError()
        except Exception:
            raise HTTPException(422, 'invalid_activity_cursor') from None
        query = query.where(or_(Activity.occurred_at < timestamp,
                                and_(Activity.occurred_at == timestamp, Activity.id < identifier)))
    rows = db.scalars(query.order_by(Activity.occurred_at.desc(), Activity.id.desc()).limit(limit + 1)).all()
    fields = ('id', 'occurred_at', 'actor_id', 'actor_name', 'kind', 'product_id', 'batch_id', 'shopping_item_id',
              'product_uuid', 'product_name', 'quantity', 'unit', 'before', 'after', 'operation_id', 'source')
    items = [{key: getattr(row, key) for key in fields} for row in rows[:limit]]
    next_cursor = None
    if len(rows) > limit:
        last = rows[limit - 1]
        next_cursor = base64.urlsafe_b64encode(json.dumps([last.occurred_at, last.id]).encode()).decode().rstrip('=')
    return {'items': items, 'next_cursor': next_cursor}


@router.get('/actors')
def actor_options(db: Session = Depends(get_db), search: str = Query('', max_length=64), limit: int = Query(50, ge=1, le=100)):
    # Historical actors, including deleted accounts; never query auth.db from
    # inventory. Bounded distinct snapshots, without leaking identity internals.
    latest = select(func.max(Activity.id).label('id')).where(Activity.actor_id.is_not(None)).group_by(Activity.actor_id).subquery()
    query = select(Activity.actor_id, Activity.actor_name).join(latest, Activity.id == latest.c.id)
    if search:
        query = query.where(Activity.actor_name.contains(search, autoescape=True))
    rows = db.execute(query.distinct().order_by(Activity.actor_name, Activity.actor_id).limit(limit)).all()
    return [{'id': row[0], 'name': row[1]} for row in rows]


@router.get('/products')
def product_options(db: Session = Depends(get_db), search: str = Query('', max_length=128), limit: int = Query(50, ge=1, le=100)):
    latest = select(func.max(Activity.id).label('id')).where(Activity.product_uuid.is_not(None)).group_by(Activity.product_uuid).subquery()
    query = select(Activity.product_uuid, Activity.product_name).join(latest, Activity.id == latest.c.id)
    if search:
        query = query.where(Activity.product_name.contains(search, autoescape=True))
    rows = db.execute(query.order_by(Activity.product_name, Activity.product_uuid).limit(limit)).all()
    options=[{'id':row[0],'name':row[1]} for row in rows]
    if not search and db.query(Activity.id).filter(Activity.product_uuid.is_(None)).first():
        options.append({'id':'unknown','name':None})
    return options
