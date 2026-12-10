"""Inventory-local audit records. Never commit independently of the mutation."""
import time
import uuid
from datetime import date

from fastapi import Depends, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.orm import Session
from sqlalchemy.exc import OperationalError

from app.db import get_db
from app.models import HouseholdActivity, Location, NotificationRevision, Product, StockEntry

KINDS = {
    'photo_added', 'photo_removed',
    'stock_added', 'stock_consumed', 'stock_discarded', 'stock_deleted', 'stock_corrected',
    'stock_expiry_changed', 'stock_moved', 'stock_updated', 'stock_restored', 'stock_reassigned',
    'shopping_added', 'shopping_removed', 'shopping_completed', 'shopping_reopened', 'shopping_updated',
    'product_added', 'product_updated', 'product_deleted', 'product_merged',
}


def _inventory_session(request, db, *, reserve):
    identity = request.state.identity
    user = identity.get('user')
    if user:
        db.info['actor'] = (user['account_id'], user['username'])
    path = request.url.path
    db.info['source'] = 'csv' if path.endswith('/import.csv') else 'bulk' if '/bulk/' in path else 'low_stock' if path.endswith('/add-low-stock') else 'interactive'
    db.info['operation_id'] = str(uuid.uuid4())
    # Take the writer lock BEFORE reading stock/undo/shopping snapshots. SQLite
    # serializes cross-process writers; readers remain permitted. No auth DB FK.
    if reserve and request.method not in {'GET', 'HEAD', 'OPTIONS'} and db.get_bind().dialect.name == 'sqlite':
        try:
            db.execute(text('BEGIN IMMEDIATE'))
        except OperationalError as error:
            if getattr(error.orig, 'sqlite_errorcode', 0) in {5, 6}:
                raise HTTPException(503, 'inventory_busy', headers={'Retry-After': '1'}) from None
            raise
    from app import preconditions
    preconditions.parse(request,db)
    if request.method not in {'GET','HEAD','OPTIONS'}:
        import re
        match=re.fullmatch(r'/api/(products|stock|shopping-list)/([1-9][0-9]*)(?:/(barcodes(?:/[^/]+)?|merge|consume|refresh-from-off|expiry-confirmation))?',path)
        if match:
            kind={'products':'product','stock':'stock','shopping-list':'shopping'}[match[1]]
            preconditions.require(db,kind,int(match[2]))
    return db


def inventory_session(request: Request, db: Session = Depends(get_db)):
    return _inventory_session(request,db,reserve=True)


def staged_inventory_session(request: Request, db: Session = Depends(get_db)):
    # Product image/OFF reads may perform external I/O before reserving SQLite.
    return _inventory_session(request,db,reserve=False)


def reserve_staged_write(request,db):
    db.rollback()  # Discard/expire the read snapshot before writer reservation.
    return _inventory_session(request,db,reserve=True)


def record(db, kind, *, product=None, batch_id=None, shopping_item_id=None, name=None,
           quantity=None, unit=None, before=None, after=None):
    if kind not in KINDS:
        raise ValueError('Unknown activity kind')
    actor = db.info.get('actor', (None, None))
    item = HouseholdActivity(occurred_at=time.time_ns() // 1000, actor_id=actor[0], actor_name=actor[1],
        kind=kind, product_id=product.id if product else None, batch_id=batch_id, shopping_item_id=shopping_item_id,
        product_uuid=product.product_uuid if product else None,
        product_name=name if name is not None else product.name if product else None,
        quantity=quantity, unit=unit if unit is not None else product.quantity_unit if product else None,
        before=before or {}, after=after or {}, source=db.info.get('source', 'maintenance'),
        operation_id=db.info.setdefault('operation_id', str(uuid.uuid4())))
    db.add(item)
    db.flush()  # Failure aborts the same transaction, never a successful orphan mutation.
    # Persist positive changes even if the feed never observes the temporarily
    # replenished quantity. A decrease/no-op must not reset delivery receipts.
    previous_amount = (before or {}).get('amount')
    current_amount = (after or {}).get('amount')
    positive_correction = (kind == 'stock_corrected' and previous_amount is not None
                           and current_amount is not None and current_amount > previous_amount)
    restocked_product = product if kind in {'stock_added', 'stock_restored'} or positive_correction else None
    if (kind == 'stock_reassigned' and quantity is not None and quantity > 0
            and (after or {}).get('product_id') != (before or {}).get('product_id')):
        # Merge activity still names the source product. The stock increase
        # belongs to the validated receiving product's immutable lifetime.
        restocked_product = db.get(Product, (after or {}).get('product_id'))
    key = None
    if restocked_product:
        key = 'restock:' + restocked_product.product_uuid
    elif kind == 'stock_expiry_changed' and batch_id:
        batch = db.get(StockEntry, batch_id)
        if batch: key = 'expiry:' + batch.batch_uuid
    if key:
        revision = db.get(NotificationRevision, key)
        if revision is None: db.add(NotificationRevision(key=key, revision=item.id))
        else: revision.revision = item.id
    return item


def stock_values(db, entry):
    values = {key: getattr(entry, key) for key in ('amount', 'location_id', 'best_before_date', 'expiry_kind', 'purchased_date', 'opened_at', 'price')}
    values = {key: value.isoformat() if isinstance(value, date) else value for key, value in values.items()}
    cache = db.info.setdefault('location_names', {})
    if entry.location_id not in cache:
        from sqlalchemy import inspect
        location = entry.location if 'location' not in inspect(entry).unloaded and entry.location and entry.location.id == entry.location_id else db.get(Location, entry.location_id) if entry.location_id else None
        cache[entry.location_id] = location.name if location else None
    values['location_name'] = cache[entry.location_id]
    return values


def product_values(product):
    return {key: getattr(product, key) for key in ('name', 'barcode', 'quantity_unit', 'category_id', 'default_location_id',
        'default_best_before_days', 'default_open_shelf_life_days', 'default_consume_amount', 'does_not_spoil',
        'expiring_soon_days', 'low_stock_threshold', 'target_stock_level')}


def shopping_values(item):
    return {key: getattr(item, key) for key in ('product_id', 'name', 'amount', 'unit', 'done', 'category_id')}


def shopping_record(db, kind, item, before=None):
    return record(db, kind, product=item.product, shopping_item_id=item.id,
                  name=item.name or (item.product.name if item.product else None), quantity=item.amount,
                  unit=item.unit or (item.product.quantity_unit if item.product else None),
                  before=before, after={} if kind == 'shopping_removed' else shopping_values(item))
