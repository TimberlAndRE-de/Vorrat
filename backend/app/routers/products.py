import ipaddress
import socket
import uuid
import os
import time
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urljoin, urlparse, urlunparse

import httpx
from fastapi.concurrency import run_in_threadpool
from app.media import validate_image

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app import preconditions
from app.config import settings
from app.activity import inventory_session as get_db, staged_inventory_session, reserve_staged_write
from app.activity import record as activity_record, product_values, shopping_values
from app.models import (
    Category,
    ConsumptionLog,
    Location,
    Product,
    ProductBarcode,
    ShoppingListItem,
    StockEntry,
    BatchPhoto,
)
from app.off_client import OffLookupError, lookup_off
from app.schemas import ProductBarcodeCreate, ProductCreate, ProductMerge, ProductRead, ProductUpdate
from app.utils import escape_like, normalize_barcode

router = APIRouter(prefix="/api/products", tags=["products"])

# Mirrors main.py's UPLOADS_DIR (which mounts this same directory at
# /uploads) -- computed independently here rather than imported from main.py
# to avoid a circular import (main.py imports this router).
UPLOADS_DIR = Path(settings.uploads_dir)
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

# Whitelist, not a blocklist: an uploaded product photo has no legitimate
# reason to be anything but one of these, and content-type is client-supplied
# so this is the actual security boundary, not just UX.
_ALLOWED_IMAGE_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
_MAX_IMAGE_BYTES = 10 * 1024 * 1024
# Caps the manual redirect-following loop in _cache_remote_image -- generous
# enough for any legitimate CDN hop chain, but bounded so a malicious/broken
# host can't make this loop indefinitely.
_MAX_REDIRECTS = 5
_IMAGE_FETCH_SECONDS = 8.0
_IMAGE_FETCH_POOL = ThreadPoolExecutor(max_workers=2,thread_name_prefix='master-image')
_IMAGE_FETCH_SLOTS = threading.BoundedSemaphore(2)


class _UnsafeRedirectTargetError(Exception):
    """Raised by _assert_public_host when a URL's host resolves to a
    loopback/link-local/private address, so _cache_remote_image's caller can
    treat it exactly like any other fetch failure (network error, bad
    content-type, ...): drop the image, don't raise past this function."""


def _assert_public_host(url: str) -> None:
    """Resolves url's hostname to its IP address(es) and raises if any of
    them is loopback, link-local, or private (RFC1918/RFC4193 etc.) -- the
    SSRF guard for _cache_remote_image (#288). image_url is free-text (must
    accept both Open Food Facts' CDN and arbitrary pasted external URLs, see
    _delete_local_upload's comment), so without this a pasted/OFF-relayed URL
    could point this server's own outbound fetch at localhost, a LAN device,
    or a link-local metadata endpoint. The TCP connection is pinned to the
    checked address so a second DNS lookup cannot rebind the request.

    Checks the *resolved* IP, never just the hostname string, so a DNS name
    that resolves to an internal address (DNS rebinding) is caught the same
    way a literal internal IP or a name like 'localhost' is. Must be called
    again after every redirect hop, not just the initial URL -- otherwise
    httpx's follow_redirects would let a first hop to an innocuous public
    host redirect on to an internal target and bypass this entirely."""
    parsed = urlparse(url)
    host = parsed.hostname
    if parsed.scheme not in {"http", "https"} or parsed.username is not None or parsed.password is not None:
        raise _UnsafeRedirectTargetError("Unsupported URL or credentials")
    if not host:
        raise _UnsafeRedirectTargetError(f"URL has no host: {url}")
    try:
        resolved = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise _UnsafeRedirectTargetError(f"DNS resolution failed for host: {host}") from exc
    for *_rest, sockaddr in resolved:
        ip = ipaddress.ip_address(sockaddr[0])
        ip = ip.ipv4_mapped if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped else ip
        if not ip.is_global or ip.is_multicast:
            raise _UnsafeRedirectTargetError(f"{host} resolves to a non-public address: {ip}")

    if not resolved:
        raise _UnsafeRedirectTargetError("No resolved addresses")
    return resolved[0][-1][0]


@contextmanager
def _stream_remote(url, address):
    parsed = urlparse(url)
    host = parsed.hostname.encode("idna").decode()
    port = parsed.port
    authority = f"[{address}]" if ":" in address else address
    if port:
        authority += f":{port}"
    target = urlunparse((parsed.scheme, authority, parsed.path or "/", parsed.params, parsed.query, ""))
    original_authority = f"[{host}]" if ":" in host else host
    if port:
        original_authority += f":{port}"
    # Pin the TCP target to the checked IP, but verify HTTPS against the
    # original hostname. Environment proxies/netrc/cookies are never used.
    with httpx.Client(timeout=5.0, trust_env=False, follow_redirects=False) as client:
        with client.stream("GET", target, headers={"Host": original_authority,"Accept-Encoding":"identity"},
                           extensions={"sni_hostname": host}) as response:
            yield response


@router.get("", response_model=list[ProductRead])
def list_products(
    search: str | None = None,
    barcode: str | None = None,
    limit: int | None = Query(None, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    query = db.query(Product).filter(Product.is_deleted.is_(False)).options(joinedload(Product.category), selectinload(Product.barcodes))
    if barcode:
        query = query.filter(Product.barcode == normalize_barcode(barcode))
    if search:
        query = query.filter(Product.name.ilike(f"%{escape_like(search)}%", escape="\\"))
    # Product.name isn't unique, so order by id as a tiebreaker to keep
    # pagination stable across pages when multiple products share a name.
    query = query.order_by(Product.name, Product.id).offset(offset)
    if limit is not None:
        query = query.limit(limit)
    return query.all()


@router.get("/{product_id}", response_model=ProductRead)
def get_product(product_id: int, db: Session = Depends(get_db)):
    product = db.get(Product, product_id)
    if not product or product.is_deleted:
        raise HTTPException(404, "Product not found")
    return product


def _validate_product_references(db: Session, category_id: int | None, default_location_id: int | None) -> None:
    """Mirrors add_stock's product_id/location_id validation in stock.py: a
    bad FK should come back as a clean 404, not fall through to SQLite and
    surface as a raw 500 (SQLite's own FK enforcement, turned on in db.py,
    would otherwise be the only thing catching this)."""
    preconditions.require_lifetime(db, 'category', category_id)
    preconditions.require_lifetime(db, 'location', default_location_id)


def _barcode_in_use(db: Session, code: str, exclude_product_id: int | None = None) -> bool:
    """True if `code` already exists anywhere in the single global barcode
    namespace (#223) -- as any product's primary `Product.barcode` or any
    product's alternate `ProductBarcode.code`. The two tables have their own
    per-table unique constraints but nothing spanning them, so without this
    the same code could be one product's primary and another's alternate;
    since barcode.py's lookup checks primary codes first, the alternate would
    be silently shadowed and scans would resolve to the wrong product.

    `exclude_product_id` skips a product's own rows so a no-op re-save of an
    unchanged barcode doesn't collide with itself. This is a pragmatic
    application-level guard; each write still commits under a try/except
    IntegrityError to stay race-safe as far as the per-table constraints
    permit (a single-table rework would be a large migration for little gain
    on a self-hosted, single-user app)."""
    primary_q = db.query(Product.id).filter(Product.barcode == code)
    alt_q = db.query(ProductBarcode.id).filter(ProductBarcode.code == code)
    if exclude_product_id is not None:
        primary_q = primary_q.filter(Product.id != exclude_product_id)
        alt_q = alt_q.filter(ProductBarcode.product_id != exclude_product_id)
    return db.query(primary_q.exists()).scalar() or db.query(alt_q.exists()).scalar()


def _download_remote_image(url,deadline):
    try:
        current=url
        for _ in range(_MAX_REDIRECTS+1):
            if time.monotonic()>=deadline:return None
            address=_assert_public_host(current)
            if time.monotonic()>=deadline:return None
            with _stream_remote(current,address) as response:
                if response.is_redirect:
                    location=response.headers.get('location')
                    if not location:return None
                    target=urljoin(current,location)
                    if urlparse(current).scheme=='https' and urlparse(target).scheme!='https':return None
                    current=target
                    continue
                response.raise_for_status()
                if response.headers.get('content-encoding','identity').lower() not in {'','identity'}:return None
                content_type=response.headers.get('content-type','').split(';')[0].strip()
                ext=_ALLOWED_IMAGE_TYPES.get(content_type)
                if ext is None:return None
                content=bytearray()
                for chunk in response.iter_bytes(chunk_size=65536):
                    if time.monotonic()>=deadline:return None
                    content.extend(chunk)
                    if len(content)>_MAX_IMAGE_BYTES:return None
            validate_image(bytes(content),content_type)
            if time.monotonic()>=deadline:return None
            return bytes(content),ext
    except (httpx.HTTPError,_UnsafeRedirectTargetError,ValueError,HTTPException,OSError):
        return None
    return None


def _stage_remote_image(url):
    # The request deadline bounds DNS/network/decode waiting. Uninterruptible
    # resolver/decoder work can occupy at most these two workers; timed-out
    # workers never publish files or touch inventory. No unbounded queue.
    if not _IMAGE_FETCH_SLOTS.acquire(blocking=False):return None
    deadline=time.monotonic()+_IMAGE_FETCH_SECONDS
    future=_IMAGE_FETCH_POOL.submit(_download_remote_image,url,deadline)
    future.add_done_callback(lambda future:_IMAGE_FETCH_SLOTS.release())
    try:return future.result(timeout=max(0,deadline-time.monotonic()))
    except FutureTimeout:
        future.cancel()
        return None


def _persist_master_image(staged,product_id):
    if staged is None:return None
    content,ext=staged
    filename=f'{product_id}-{uuid.uuid4().hex}{ext}'
    path=UPLOADS_DIR/filename
    descriptor=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0),0o600)
    with os.fdopen(descriptor,'wb') as output:
        output.write(content);output.flush();os.fsync(output.fileno())
    if os.name=='posix':
        directory=os.open(UPLOADS_DIR,os.O_RDONLY|getattr(os,'O_DIRECTORY',0))
        try:os.fsync(directory)
        finally:os.close(directory)
    # Never unlink on commit uncertainty: offline reconciliation is explicit.
    return '/uploads/'+filename


def _cache_remote_image(url,product_id):
    # Compatibility helper for direct image-security tests; mutation routes
    # explicitly stage before acquiring their transaction.
    return _persist_master_image(_stage_remote_image(url),product_id)


def _is_external_url(url: str | None) -> bool:
    return bool(url) and urlparse(url).scheme.lower() in {"http", "https"}


def _delete_local_upload(url: str | None) -> None:
    """Deletes a previously-saved /uploads/... file (a stale product photo
    being replaced or a deleted product's last reference), if any.

    Resolves the path and checks it's still inside UPLOADS_DIR before
    unlinking -- image_url is a free-text field (schemas.py places no format
    restriction on it, since it must also accept arbitrary pasted external
    URLs), so a value like "/uploads/../../vorrat.db" must not be able to
    walk this out of the uploads directory and delete an unrelated file."""
    if not url or not url.startswith("/uploads/"):
        return
    path = (UPLOADS_DIR / url.removeprefix("/uploads/")).resolve()
    if path.is_relative_to(UPLOADS_DIR.resolve()):
        path.unlink(missing_ok=True)


def _validate_master_image(value):
    if value is None:
        return
    try:
        parsed = urlparse(value)
        valid = parsed.scheme == 'https' and parsed.hostname == 'images.openfoodfacts.org' and parsed.port in (None, 443) and not parsed.username and not parsed.password and not parsed.fragment
    except ValueError:
        valid = False
    if not valid:
        raise HTTPException(422, 'product_images_off_only')


@router.post("", response_model=ProductRead, status_code=201)
def create_product(payload: ProductCreate, request: Request, db: Session = Depends(staged_inventory_session)):
    _validate_master_image(payload.image_url)
    staged=_stage_remote_image(payload.image_url) if _is_external_url(payload.image_url) else None
    reserve_staged_write(request,db)
    _validate_product_references(db, payload.category_id, payload.default_location_id)
    if payload.barcode is not None and _barcode_in_use(db, payload.barcode):
        raise HTTPException(409, "A product with this barcode already exists")
    product = Product(**payload.model_dump())
    db.add(product)
    try:
        db.flush()  # assigns product.id (needed for the cached filename) without committing yet
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A product with this barcode already exists")
    if _is_external_url(product.image_url):
        product.image_url = _persist_master_image(staged,product.id)
    activity_record(db, 'product_added', product=product, after=product_values(product))
    db.commit()
    db.refresh(product)
    return product


@router.patch("/{product_id}", response_model=ProductRead)
def update_product(product_id: int, payload: ProductUpdate, request: Request, db: Session = Depends(staged_inventory_session)):
    product = db.get(Product, product_id)
    if not product or product.is_deleted:
        raise HTTPException(404, "Product not found")
    updates = payload.model_dump(exclude_unset=True)
    if "image_url" in updates and (updates["image_url"] != product.image_url or _is_external_url(updates["image_url"])):
        _validate_master_image(updates["image_url"])
    staged=_stage_remote_image(updates['image_url']) if _is_external_url(updates.get('image_url')) else None
    reserve_staged_write(request,db)
    product=preconditions.require(db,'product',product_id)
    before = product_values(product)
    _validate_product_references(db, updates.get("category_id"), updates.get("default_location_id"))
    if "barcode" in updates and updates["barcode"] is not None and _barcode_in_use(
        db, updates["barcode"], exclude_product_id=product_id
    ):
        raise HTTPException(409, "A product with this barcode already exists")
    if 'quantity_unit' in updates and updates['quantity_unit']!=product.quantity_unit:
        affected=(db.query(StockEntry.id).filter(StockEntry.product_id==product_id).first()
                  or db.query(ConsumptionLog.id).filter(ConsumptionLog.product_id==product_id).first()
                  or db.query(ShoppingListItem.id).filter(ShoppingListItem.product_id==product_id).first()
                  or any(getattr(product,key) is not None for key in ('low_stock_threshold','target_stock_level','default_consume_amount')))
        if affected:raise HTTPException(409,'unit_change_has_amounts')
    old_image_url = product.image_url
    for key, value in updates.items():
        setattr(product, key, value)
    if "image_url" in updates and _is_external_url(product.image_url):
        product.image_url = _persist_master_image(staged,product_id)
    after = product_values(product)
    if old_image_url != product.image_url:
        before['has_image'] = bool(old_image_url)
        after.update(has_image=bool(product.image_url), image_changed=True)
    if before != after:
        activity_record(db, 'product_updated', product=product, before=before, after=after)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A product with this barcode already exists")
    db.refresh(product)
    # A previous locally-uploaded/cached photo, if any, is now unreferenced
    # once image_url has actually changed -- same cleanup as
    # upload_product_image's re-upload path, just missing here until now
    # (silently orphaning a file on disk every time an image_url was pasted
    # or refreshed over an existing local upload).
    if "image_url" in updates and old_image_url != product.image_url:
        pass  # Offline reconciliation preserves legacy references.
    return product


@router.post("/{product_id}/barcodes", response_model=ProductRead, status_code=201)
def add_product_barcode(product_id: int, payload: ProductBarcodeCreate, db: Session = Depends(get_db)):
    """Adds an alternate/extra scannable code for this product (#208) --
    e.g. a different pack size or a regional/reprinted barcode -- so
    /api/barcode/{code} resolves it to this same product instead of falling
    through to the Open Food Facts "create a new product" flow."""
    product = db.get(Product, product_id)
    if not product or product.is_deleted:
        raise HTTPException(404, "Product not found")
    # Barcodes are one global namespace (#223): reject a code already claimed
    # by any product's primary barcode (including this product's own) or any
    # other product's alternate code, so /api/barcode/{code} can never resolve
    # to the wrong product.
    if _barcode_in_use(db, payload.code):
        raise HTTPException(409, "A product with this barcode already exists")
    product.revision+=1
    db.add(ProductBarcode(product_id=product_id, code=payload.code))
    try:
        activity_record(db, 'product_updated', product=product,
                        before={'alternate_barcode': None}, after={'alternate_barcode': payload.code})
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A product with this barcode already exists")
    db.refresh(product)
    return product


@router.delete("/{product_id}/barcodes/{code}", response_model=ProductRead)
def remove_product_barcode(product_id: int, code: str, db: Session = Depends(get_db)):
    product = db.get(Product, product_id)
    if not product or product.is_deleted:
        raise HTTPException(404, "Product not found")
    code = normalize_barcode(code) or code
    barcode_row = (
        db.query(ProductBarcode)
        .filter(ProductBarcode.product_id == product_id, ProductBarcode.code == code)
        .first()
    )
    if not barcode_row:
        raise HTTPException(404, "Barcode not found for this product")
    product.revision+=1
    db.delete(barcode_row)
    activity_record(db, 'product_updated', product=product,
                    before={'alternate_barcode': code}, after={'alternate_barcode': None})
    db.commit()
    db.refresh(product)
    return product


@router.post("/{product_id}/refresh-from-off")
async def refresh_product_from_off(product_id: int, db: Session = Depends(staged_inventory_session)):
    """Re-fetches this product's Open Food Facts listing (bypassing the
    local-DB-first check /api/barcode/{code} does, which would otherwise just
    hand back the same stale local record) so the caller can review and
    apply any changes via the existing PATCH endpoint. Doesn't write
    anything itself."""
    product = db.get(Product, product_id)
    if not product or product.is_deleted:
        raise HTTPException(404, "Product not found")
    if not product.barcode:
        raise HTTPException(409, "Product has no barcode to look up")
    try:
        off_product = await lookup_off(product.barcode)
    except OffLookupError:
        # Same distinction barcode.py makes: OFF being unreachable is not the
        # same as a genuine "not found" and must not surface as one.
        raise HTTPException(503, {"source": "none", "reason": "off_unreachable"}) from None
    db.rollback()
    preconditions.require(db,'product',product_id)
    if not off_product:
        raise HTTPException(404, "Not found on Open Food Facts")
    return off_product


@router.post("/{product_id}/merge", response_model=ProductRead)
def merge_product(product_id: int, payload: ProductMerge, db: Session = Depends(get_db)):
    """Transfer live stock/shopping and aliases between equal-unit products.

    Retain the source tombstone, consumption history and archived media with
    their original lifetime. Both product snapshots are checked atomically.
    """
    duplicate = db.get(Product, product_id)
    keeper = db.get(Product, payload.into_product_id)
    if not duplicate or not keeper or duplicate.is_deleted or keeper.is_deleted:
        raise HTTPException(404, "Product not found")
    if duplicate.id == keeper.id:
        raise HTTPException(400, "Cannot merge a product into itself")

    preconditions.require(db,'product',keeper.id,[payload.into_product_uuid,payload.into_revision])
    if duplicate.quantity_unit!=keeper.quantity_unit:raise HTTPException(409,'incompatible_units')
    activity_record(db, 'product_merged', product=duplicate,
                    before={'product_id': duplicate.id, 'name': duplicate.name},
                    after={'product_id': keeper.id, 'name': keeper.name})
    for entry in db.query(StockEntry).filter(StockEntry.product_id == duplicate.id).all():
        activity_record(db, 'stock_reassigned', product=keeper, batch_id=entry.id, quantity=entry.amount,
                        before={'product_id': duplicate.id,'product_uuid':duplicate.product_uuid}, after={'product_id': keeper.id,'product_uuid':keeper.product_uuid, 'product_name': keeper.name})
    for item in db.query(ShoppingListItem).options(joinedload(ShoppingListItem.product)).filter(ShoppingListItem.product_id == duplicate.id).all():
        activity_record(db, 'shopping_updated', product=duplicate, shopping_item_id=item.id, quantity=item.amount,
                        before={'product_id': duplicate.id,'product_uuid':duplicate.product_uuid}, after={'product_id': keeper.id,'product_uuid':keeper.product_uuid, 'product_name': keeper.name})

    for model in (StockEntry, ShoppingListItem, ProductBarcode):
        values={model.product_id:keeper.id}
        if model in (StockEntry,ShoppingListItem):values[model.revision]=model.revision+1
        db.query(model).filter(model.product_id == duplicate.id).update(values)
    # The duplicate's primary code survives as one of the keeper's alternates
    # -- that's the whole point of merging two rows for one physical item:
    # scanning either code afterwards has to resolve to the keeper. Skipped
    # if the keeper already carries it (it can't, given _barcode_in_use, but
    # a hand-edited db shouldn't turn this into an IntegrityError).
    if duplicate.barcode and duplicate.barcode != keeper.barcode:
        already = db.query(ProductBarcode).filter(ProductBarcode.code == duplicate.barcode).first()
        if not already:
            db.add(ProductBarcode(product_id=keeper.id, code=duplicate.barcode))
    duplicate.barcode = None

    image_url = duplicate.image_url
    duplicate.is_deleted=True
    duplicate.default_location_id=None
    duplicate.category_id=None
    keeper.revision+=1
    db.commit()
    # Only after the transaction succeeded -- same ordering as delete_product.
    # Legacy originals remain available to protected recovery.
    db.refresh(keeper)
    return keeper


@router.delete("/{product_id}", status_code=204)
def delete_product(product_id: int, db: Session = Depends(get_db)):
    product = db.get(Product, product_id)
    if not product or product.is_deleted:
        raise HTTPException(404, "Product not found")
    has_stock = db.query(StockEntry).filter(StockEntry.product_id == product_id).first()
    if has_stock:
        raise HTTPException(409, "Product still has stock entries; remove them first")
    # ShoppingListItem rows reference this product too. Unlike StockEntry
    # above, we don't block the delete on them -- a shopping-list item is a
    # to-buy intent, not a physical stock record, and the model already has
    # a free-text fallback (name/unit, resolved by shopping_list.py's
    # _display_name/_display_unit when product_id is null) for exactly this
    # case. So instead of blocking or losing the entry to an IntegrityError
    # under PRAGMA foreign_keys=ON (db.py), snapshot the resolved name/unit
    # onto the item (if not already overridden) and detach product_id,
    # preserving it -- this covers both open and completed (done) items.
    shopping_items = (
        db.query(ShoppingListItem).filter(ShoppingListItem.product_id == product_id).all()
    )
    for item in shopping_items:
        before = shopping_values(item)
        if item.name is None:
            item.name = product.name
        if item.unit is None:
            item.unit = product.quantity_unit
        item.product_id = None
        activity_record(db, 'shopping_updated', product=product, shopping_item_id=item.id, name=item.name,
                        quantity=item.amount, unit=item.unit, before=before, after=shopping_values(item))
    # Keep a tombstone: consumption, waste, activity and archived media retain
    # their original lifetime. Ordinary catalog deletion never purges history.
    activity_record(db, 'product_deleted', product=product, before={'name': product.name})
    image_url = product.image_url
    product.is_deleted=True
    product.default_location_id=None
    product.category_id=None
    product.barcode=None
    product.barcodes.clear()
    db.commit()
    # Same cleanup as upload_product_image's re-upload path -- an uploaded
    # (not pasted-URL) photo has no other referrer once its product is gone.
    # Legacy originals remain available to protected recovery.
