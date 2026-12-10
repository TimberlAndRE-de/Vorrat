from typing import Literal
from pathlib import Path
from uuid import UUID
import re

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app import batch_photos as media
from app.activity import inventory_session, record
from app.models import BatchPhoto, LegacyProductImage, StockEntry, Product
from app.config import settings
from app.media import EXTENSIONS

router = APIRouter()


def entry_or_404(db, identifier, request):
    entry = db.get(StockEntry, identifier)
    if not entry:
        raise HTTPException(404, 'Stock entry not found')
    expected = request.headers.get('X-Vorrat-Batch')
    if expected is None and request.method!='GET':raise HTTPException(428,'batch_precondition_required')
    if expected is not None and expected != entry.batch_uuid:
        raise HTTPException(409, 'batch_identity_changed')
    return entry


def public(photo):
    return {key: getattr(photo, key) for key in ('id', 'stock_id', 'caption', 'purpose', 'size', 'width', 'height', 'created_at')} | {
        'url': '/api/batch-photos/'+photo.id+'/image', 'thumbnail_url': '/api/batch-photos/'+photo.id+'/thumbnail'}


@router.get('/api/stock/{stock_id}/photos')
def listing(stock_id: int, request: Request, db=Depends(inventory_session)):
    entry = entry_or_404(db, stock_id, request)
    # Bind the actual read as well as the precondition check. A GET does not
    # reserve the writer: numeric IDs can be recycled between its two queries.
    query = select(BatchPhoto).join(StockEntry, StockEntry.id == BatchPhoto.stock_id).where(
        BatchPhoto.stock_id == stock_id, StockEntry.batch_uuid == entry.batch_uuid)
    return [public(p) for p in db.scalars(query.order_by(BatchPhoto.created_at, BatchPhoto.id))]


@router.post('/api/stock/{stock_id}/photos', status_code=201)
async def upload(stock_id: int, request: Request, file: UploadFile = File(...), caption: str = Form('', max_length=200),
                 purpose: Literal['general', 'expiry', 'scan'] = Form('general'), db=Depends(inventory_session)):
    entry = entry_or_404(db, stock_id, request)
    chunks = bytearray()
    while chunk := await file.read(65536):
        chunks.extend(chunk)
        if len(chunks) > 10 * 1024 * 1024:
            raise HTTPException(413, 'Image too large')
    result = await run_in_threadpool(media.create, db, entry, bytes(chunks), file.content_type, caption, purpose)
    return public(result)


@router.get('/api/batch-photos/{photo_id}/image')
@router.get('/api/batch-photos/{photo_id}/thumbnail')
def download(photo_id: str, request: Request, db=Depends(inventory_session)):
    if not db.get(BatchPhoto, photo_id):
        raise HTTPException(404, 'photo_not_found')
    return Response(media.safe_read(media.path(photo_id, request.url.path.endswith('/thumbnail'))), media_type='image/jpeg',
                    headers={'X-Content-Type-Options': 'nosniff', 'Content-Security-Policy': "default-src 'none'; sandbox"})


@router.delete('/api/stock/{stock_id}/photos/{photo_id}', status_code=204)
def remove(stock_id: int, photo_id: str, request: Request, db=Depends(inventory_session)):
    entry = entry_or_404(db, stock_id, request)
    photo = db.get(BatchPhoto, photo_id)
    if not photo or photo.stock_id != stock_id:
        raise HTTPException(404, 'photo_not_found')
    record(db, 'photo_removed', product=entry.product, batch_id=entry.id, before={'photo_id': photo.id, 'purpose': photo.purpose})
    db.delete(photo)
    # Files remain until explicit offline reconciliation; no rollback can lose
    # a referenced original and a crash cannot leave DB references to deletion.
    db.commit()


@router.get('/api/legacy-product-images')
def legacy(product_id: int, product_uuid: UUID | None = None, db=Depends(inventory_session)):
    product = db.get(Product, product_id)
    if not product or (product_uuid is not None and str(product_uuid) != product.product_uuid):
        raise HTTPException(409, 'product_identity_changed')
    return [{'id': p.id, 'product_name': p.product_name, 'available': bool(re.fullmatch(r'/uploads/[A-Za-z0-9_.-]+\.(?:png|jpg|jpeg|gif|webp)', p.reference)),
             'url': '/api/legacy-product-images/'+p.id+'/image'}
            for p in db.scalars(select(LegacyProductImage).join(Product, Product.product_uuid == LegacyProductImage.product_uuid).where(
                Product.id == product_id, LegacyProductImage.product_uuid == product.product_uuid).limit(100))]


def legacy_bytes(row):
    if not row or not re.fullmatch(r'/uploads/[A-Za-z0-9][A-Za-z0-9_.-]{0,199}\.(?:png|jpg|jpeg|gif|webp)', row.reference) or '..' in row.reference:
        raise HTTPException(404, 'legacy_image_unavailable')
    data = media.safe_read(Path(settings.uploads_dir).resolve() / row.reference.split('/')[-1])
    mime = EXTENSIONS[row.reference.rsplit('.', 1)[1]]
    media.validate_image(data, mime)
    return data, mime


@router.get('/api/legacy-product-images/{legacy_id}/image')
def legacy_download(legacy_id: str, db=Depends(inventory_session)):
    data, mime = legacy_bytes(db.get(LegacyProductImage, legacy_id))
    return Response(data, media_type=mime, headers={'X-Content-Type-Options': 'nosniff'})


class LegacyAssignment(BaseModel):
    legacy_id: str = Field(max_length=64)


@router.post('/api/stock/{stock_id}/photos/from-legacy', status_code=201)
def assign(stock_id: int, body: LegacyAssignment, request: Request, db=Depends(inventory_session)):
    entry = entry_or_404(db, stock_id, request)
    row = db.get(LegacyProductImage, body.legacy_id)
    if not row or row.product_uuid is None or row.product_uuid != entry.product.product_uuid:
        raise HTTPException(409, 'legacy_product_identity_mismatch')
    data, mime = legacy_bytes(row)
    return public(media.create(db, entry, data, mime, source='legacy_assignment'))
