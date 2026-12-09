from datetime import date as Date
from typing import Literal
from uuid import UUID

from fastapi import APIRouter,Depends,File,HTTPException,Request,UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel,ConfigDict,Field,field_validator
from sqlalchemy import select

from app import ocr,gs1
from app.schemas import StockEntryUpdate
from app.db import get_db
from app.activity import inventory_session,record
from app.models import StockEntry,BatchPhoto,Product,ProductBarcode
from app.batch_photos import safe_read,path

router=APIRouter()


@router.post('/api/ocr/expiry-label')
async def draft_ocr(request:Request,file:UploadFile=File(...)):
    draft=request.headers.get('X-Vorrat-Draft')
    try:UUID(draft or '')
    except ValueError:raise HTTPException(428,'draft_precondition_required') from None
    if request.headers.get('X-Vorrat-Account')!=request.state.identity['user']['account_id']:
        raise HTTPException(409,'preference_identity_changed')
    contents=bytearray()
    while chunk:=await file.read(65536):
        contents.extend(chunk)
        if len(contents)>10*1024*1024:raise HTTPException(413,'Image too large')
    return (await run_in_threadpool(ocr.recognize,bytes(contents),file.content_type))|{'draft_uuid':draft}


def batch(db,identifier,request):
    expected=request.headers.get('X-Vorrat-Batch')
    if not expected:raise HTTPException(428,'batch_precondition_required')
    entry=db.get(StockEntry,identifier)
    if not entry:raise HTTPException(404,'Stock entry not found')
    if expected!=entry.batch_uuid:raise HTTPException(409,'batch_identity_changed')
    return entry


@router.post('/api/stock/{stock_id}/ocr')
async def upload_ocr(stock_id:int,request:Request,file:UploadFile=File(...),db=Depends(get_db)):
    entry=batch(db,stock_id,request)
    identifier=entry.batch_uuid
    contents=bytearray()
    while chunk:=await file.read(65536):
        contents.extend(chunk)
        if len(contents)>10*1024*1024:raise HTTPException(413,'Image too large')
    # No inventory writer reservation while OCR executes in a separate process.
    result=await run_in_threadpool(ocr.recognize,bytes(contents),file.content_type)
    return result|{'batch_uuid':identifier,'revision':entry.revision,'previous_date':entry.best_before_date,'previous_kind':entry.expiry_kind}


@router.post('/api/stock/{stock_id}/photos/{photo_id}/ocr')
def photo_ocr(stock_id:int,photo_id:str,request:Request,db=Depends(get_db)):
    entry=batch(db,stock_id,request)
    photo=db.scalar(select(BatchPhoto).where(BatchPhoto.id==photo_id,BatchPhoto.stock_id==stock_id))
    if not photo:raise HTTPException(404,'photo_not_found')
    result=ocr.recognize(safe_read(path(photo.id)),'image/jpeg')
    return result|{'batch_uuid':entry.batch_uuid,'revision':entry.revision,'previous_date':entry.best_before_date,'previous_kind':entry.expiry_kind}


class DateConfirmation(BaseModel):
    model_config=ConfigDict(extra='forbid')
    batch_uuid:UUID
    previous_date:Date|None
    previous_kind:Literal['best_before','use_by','expiration','unknown']='best_before'
    date:Date
    date_kind:Literal['best_before','use_by','expiration','unknown']
    source:Literal['ocr','gs1','manual']
    confirmed:Literal[True]
    updates: StockEntryUpdate | None = None

    @field_validator('confirmed',mode='before')
    @classmethod
    def explicit_confirmation(cls,value):
        if value is not True:raise ValueError('explicit confirmation required')
        return value


@router.patch('/api/stock/{stock_id}/expiry-confirmation')
def confirm(stock_id:int,body:DateConfirmation,request:Request,db=Depends(inventory_session)):
    entry=batch(db,stock_id,request)
    if str(body.batch_uuid)!=entry.batch_uuid or body.previous_date!=entry.best_before_date or body.previous_kind!=entry.expiry_kind:
        raise HTTPException(409,'expiry_state_changed')
    from app.routers.stock import update_stock
    from app.schemas import StockEntryUpdate
    updates=body.updates.model_dump(exclude_unset=True) if body.updates else {}
    db.info['source']=body.source+'_confirmed'
    result=update_stock(stock_id,StockEntryUpdate(**(updates|{'best_before_date':body.date,'expiry_kind':body.date_kind})),db)
    return {'best_before_date':result.best_before_date,'expiry_kind':result.expiry_kind,'batch_uuid':result.batch_uuid}


class BarcodeInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    code:str=Field(min_length=1,max_length=512)
    symbology:Literal['dataMatrix','code128','qrCode']|None=None


@router.post('/api/barcode/interpret')
def barcode(body:BarcodeInput,db=Depends(get_db)):
    result=gs1.interpret(body.code,body.symbology)
    if result['structured']:
        gtin=result['gtin'];variants={gtin}
        if gtin.startswith('0'):variants.add(gtin[1:])
        if gtin.startswith('00'):variants.add(gtin[2:])
        primary=db.scalars(select(Product).where(Product.barcode.in_(variants))).all()
        alternate=db.execute(select(ProductBarcode.product_id,ProductBarcode.code).where(ProductBarcode.code.in_(variants))).all()
        owners={p.id for p in primary}|{p[0] for p in alternate}
        if len(owners)>1:raise HTTPException(409,'ambiguous_barcode')
        if primary:result['barcode']=primary[0].barcode
        elif alternate:result['barcode']=alternate[0][1]
    return result
