"""Pull-driven notification episodes; no scheduler and no inventory mutations."""
import hashlib
import json
import time
import uuid
from datetime import datetime,timezone

from fastapi import HTTPException
from sqlalchemy import select,func,text,or_,insert
from sqlalchemy.orm import joinedload

from app.models import AppSettings,Product,StockEntry,NotificationState,NotificationEvent,NotificationRevision
from app.routers.stock import _effective_expiry


def today():return datetime.now(timezone.utc).date()


def conditions(db):
    settings=db.get(AppSettings,1)
    if not settings or not settings.notifications_enabled:return []
    now=today()
    rows=db.scalars(select(StockEntry).options(joinedload(StockEntry.product),joinedload(StockEntry.location)).limit(5001)).all()
    if len(rows)>5000:raise HTTPException(503,'notification_inventory_limit')
    products=db.scalars(select(Product).where(Product.low_stock_threshold.is_not(None),Product.is_deleted.is_(False)).limit(1001)).all()
    if len(products)>1000:raise HTTPException(503,'notification_inventory_limit')
    keys=['expiry:'+row.batch_uuid for row in rows]+['restock:'+row.product_uuid for row in products]
    revisions={row.key:row.revision for row in db.scalars(select(NotificationRevision).where(NotificationRevision.key.in_(keys)))}
    amounts={}
    found=[]
    for entry in rows:
        product=entry.product;amounts[product.id]=amounts.get(product.id,0)+entry.amount
        expiry=_effective_expiry(entry.best_before_date,entry.opened_at,product.default_open_shelf_life_days)
        if product.does_not_spoil or expiry is None:continue
        horizon=product.expiring_soon_days or settings.expiring_soon_days
        remaining=(expiry-now).days
        if remaining>horizon:continue
        kind='expired' if remaining<0 else 'expiring'
        found.append({'key':kind+':'+entry.batch_uuid,'kind':kind,
            'criteria':[expiry.isoformat(),horizon,entry.expiry_kind,revisions.get('expiry:'+entry.batch_uuid,0)],
            'payload':{'product_uuid':product.product_uuid,'product_name':product.name,'batch_uuid':entry.batch_uuid,
                'quantity':entry.amount,'unit':product.quantity_unit,'date':expiry.isoformat(),
                'date_kind':'opened_shelf_life' if expiry!=entry.best_before_date else entry.expiry_kind,
                'location':entry.location.name if entry.location else None,'threshold_days':horizon}})
    for product in products:
        amount=amounts.get(product.id,0)
        if amount>product.low_stock_threshold+abs(product.low_stock_threshold)*1e-15:continue
        found.append({'key':'low_stock:'+product.product_uuid,'kind':'low_stock','criteria':[product.low_stock_threshold,revisions.get('restock:'+product.product_uuid,0)],
            'payload':{'product_uuid':product.product_uuid,'product_name':product.name,'quantity':amount,'unit':product.quantity_unit,
                'threshold':product.low_stock_threshold,'date':None,'location':None}})
    return found


def synchronize(db):
    db.execute(text('BEGIN IMMEDIATE'))
    candidates=conditions(db)
    keys=[row['key'] for row in candidates]
    states={row.key:row for row in db.scalars(select(NotificationState).where(or_(NotificationState.active.is_(True),NotificationState.key.in_(keys))))}
    criteria_by_key={item['key']:hashlib.sha256(json.dumps(item['criteria'],sort_keys=True).encode()).hexdigest() for item in candidates}
    previous_ids=[state.event_id for key,state in states.items() if state.active and (key not in criteria_by_key or state.criteria!=criteria_by_key[key])]
    previous_events={row.event_id:row for row in db.scalars(select(NotificationEvent).where(NotificationEvent.event_id.in_(previous_ids)))} if previous_ids else {}
    new_events=[]
    active=set()
    for item in candidates:
        key=item['key'];active.add(key)
        criteria=criteria_by_key[key]
        state=states.get(key)
        if state and state.active and state.criteria==criteria:continue
        if state and state.active:
            previous=previous_events.get(state.event_id)
            if previous:previous.active=False
        identifier=uuid.uuid4().hex
        new_events.append(dict(event_id=identifier,kind=item['kind'],created_at=int(time.time()),active=True,payload=item['payload']))
        if state:
            state.criteria=criteria;state.active=True;state.event_id=identifier
        else:db.add(NotificationState(key=key,criteria=criteria,active=True,event_id=identifier))
    for key,state in states.items():
        if state.active and key not in active:
            state.active=False
            previous=previous_events.get(state.event_id)
            if previous:previous.active=False
    if new_events:db.execute(insert(NotificationEvent),new_events)
    db.commit()
