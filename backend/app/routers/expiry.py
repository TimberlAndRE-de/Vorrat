from datetime import date

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Product
from app.routers.stock import _query_stock

router = APIRouter(prefix="/api/expiry", tags=["expiry"])


class ExpiryItem(BaseModel):
    stock_id: int
    product_id: int
    product_name: str
    effective_expiry_date: date
    status: str


@router.get("", response_model=list[ExpiryItem])
def expiry(days: int = Query(7, ge=0, le=366), limit: int = Query(100, ge=1, le=1000),
           offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    # Reuse the inventory's effective-expiry calculation (opened shelf life
    # included). This scope exposes no prices, images or unrelated inventory.
    shelf_stable = {row[0] for row in db.query(Product.id).filter(Product.does_not_spoil.is_(True)).all()}
    rows = [r for r in _query_stock(db, expiring_within_days=days) if r.product_id not in shelf_stable]
    return [ExpiryItem(stock_id=r.id, product_id=r.product_id, product_name=r.product_name,
                       effective_expiry_date=r.effective_expiry_date, status="expired" if r.effective_expiry_date < date.today() else "expiring_soon")
            for r in rows[offset:offset + limit]]
