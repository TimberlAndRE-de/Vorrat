"""Client intent is captured before submission, never inferred from live IDs."""
import json
from fastapi import HTTPException
from sqlalchemy import event, inspect
from sqlalchemy.orm import Session
from app.models import Product, StockEntry, ShoppingListItem, Location, Category

MODELS = {
    'product': (Product, 'product_uuid'),
    'stock': (StockEntry, 'batch_uuid'),
    'shopping': (ShoppingListItem, 'item_uuid'),
}


def parse(request, db):
    raw = request.headers.get('X-Vorrat-Objects', '{}')
    try:
        if len(raw) > 16384:
            raise ValueError()
        values = json.loads(raw)
        if not isinstance(values, dict):
            raise ValueError()
        db.info['expected_objects'] = values
    except (ValueError, TypeError):
        raise HTTPException(400, 'invalid_preconditions') from None


def require(db, kind, identifier, expected=None):
    model, attribute = MODELS[kind]
    row = db.get(model, identifier)
    if row is None:
        raise HTTPException(404, 'Object not found')
    if expected is None:
        expected = db.info.get('expected_objects', {}).get(f'{kind}:{identifier}')
    if expected is None:
        raise HTTPException(428, 'object_precondition_required')
    if (not isinstance(expected, list) or len(expected) != 2
            or not isinstance(expected[0], str) or type(expected[1]) is not int):
        raise HTTPException(400, 'invalid_preconditions')
    if kind == 'product' and row.is_deleted:
        raise HTTPException(409, 'object_lifetime_changed')
    if expected[0] != getattr(row, attribute):
        raise HTTPException(409, 'object_lifetime_changed')
    if expected[1] != row.revision:
        raise HTTPException(409, 'object_revision_changed')
    return row


LIFETIMES = {'location': (Location, 'location_uuid'), 'category': (Category, 'category_uuid')}


def require_lifetime(db, kind, identifier):
    """References assert immutable ownership, not a mutable name/revision.

    Null explicitly means no reference. Existing named targets must be pinned
    by the client that selected them, never inferred from the current row.
    Called inside the inventory writer transaction before any mutation.
    """
    if identifier is None:
        return None
    model, attribute = LIFETIMES[kind]
    row = db.get(model, identifier)
    if row is None:
        raise HTTPException(404, 'Object not found')
    expected = db.info.get('expected_objects', {}).get(f'{kind}:{identifier}')
    if expected is None:
        raise HTTPException(428, 'object_precondition_required')
    if not isinstance(expected, str) or not expected or len(expected) > 36:
        raise HTTPException(400, 'invalid_preconditions')
    if expected != getattr(row, attribute):
        raise HTTPException(409, 'object_lifetime_changed')
    return row


@event.listens_for(Session, 'before_flush')
def revisions(db, context, instances):
    for row in db.dirty:
        if isinstance(row, (Product, StockEntry, ShoppingListItem)) and db.is_modified(row, include_collections=False):
            if not inspect(row).attrs.revision.history.has_changes():
                row.revision = (row.revision or 1) + 1
