import asyncio
import time
import json
import math
import zlib
from urllib.parse import quote

import httpx

from app.config import settings

# In-memory lookup cache, keyed by barcode -> (expiry_monotonic, result).
# Deliberately per-process and unbounded-by-persistence: it resets on
# restart, which is fine for a cache of network lookups on a single-process
# app. lookup_off is a plain `async def` awaited on the FastAPI event loop
# (not dispatched to the threadpool, which is only for sync endpoints), so
# there's no real concurrent mutation of _CACHE across OS threads and no
# lock is needed here.
_CACHE: dict[str, tuple[float, dict | None]] = {}
_TTL_FOUND_SECONDS = 24 * 60 * 60
_TTL_NOT_FOUND_SECONDS = 60 * 60
_MAX_ENTRIES = 1000

# Sentinel distinguishing "the request itself failed" (network error, timeout,
# malformed response) from a genuine OFF "product not found" (None). Errors
# must never be cached: a transient outage would otherwise poison the barcode
# as not-found for an hour, when a retry a second later might succeed.
_ERROR = object()

# Retry policy for transient failures (network errors, timeouts, 429, 5xx).
# 3 attempts total, short exponential backoff between them. A per-request
# timeout of 3s (rather than the previous 5s) keeps the worst case (every
# attempt genuinely times out) close to the old single-shot latency instead
# of tripling it — a barcode scan shouldn't be left hanging for ~15s.
_MAX_ATTEMPTS = 3
_RETRY_BACKOFF_SECONDS = (0.5, 1.0)
_REQUEST_TIMEOUT_SECONDS = 3.0
_TOTAL_LOOKUP_SECONDS = 10.0
_MAX_RESPONSE_BYTES = 128 * 1024
_FIELDS = 'status,product_name,product_name_en,categories,image_front_small_url,image_url,product_quantity,product_quantity_unit'



class OffLookupError(Exception):
    """Raised when Open Food Facts couldn't be reached or answered at all --
    a timeout, connection failure, or repeated 5xx/429 after retries are
    exhausted. Distinct from a genuine "not found" (returned as None): a
    caller must not treat this the same as a real miss, since the product
    may well exist and the user shouldn't be told to enter it manually just
    because of a transient network problem.
    """


# Lifecycle-managed HTTP client, reused across all OFF requests (and retries)
# for connection pooling / TCP+TLS reuse. Set by init_client() during FastAPI
# lifespan startup and torn down by close_client() on shutdown. A plain
# module-level holder rather than an abstraction layer -- also lets a test
# swap in a stub/mock client directly.
_client: httpx.AsyncClient | None = None


def init_client() -> None:
    """Create the shared OFF HTTP client. Call once during app startup."""
    global _client
    _client = httpx.AsyncClient(timeout=_REQUEST_TIMEOUT_SECONDS,trust_env=False,follow_redirects=False)


async def close_client() -> None:
    """Close the shared OFF HTTP client. Call once during app shutdown."""
    global _client
    if _client is not None:
        await _client.aclose()
        _client = None


def _cache_get(barcode: str) -> tuple[bool, dict | None]:
    """Returns (hit, result). A stale entry counts as a miss and is dropped."""
    entry = _CACHE.get(barcode)
    if entry is None:
        return False, None
    expiry, result = entry
    if time.monotonic() >= expiry:
        del _CACHE[barcode]
        return False, None
    return True, result


def _cache_set(barcode: str, result: dict | None) -> None:
    ttl = _TTL_FOUND_SECONDS if result is not None else _TTL_NOT_FOUND_SECONDS
    _CACHE[barcode] = (time.monotonic() + ttl, result)
    if len(_CACHE) > _MAX_ENTRIES:
        _evict()


def _evict() -> None:
    """Drop expired entries first, then the oldest-expiring ones until back at the cap."""
    now = time.monotonic()
    for key in [k for k, (expiry, _) in _CACHE.items() if expiry <= now]:
        del _CACHE[key]
    overflow = len(_CACHE) - _MAX_ENTRIES
    if overflow > 0:
        oldest = sorted(_CACHE.items(), key=lambda kv: kv[1][0])[:overflow]
        for key, _ in oldest:
            del _CACHE[key]


async def lookup_off(barcode: str) -> dict | None:
    """Look up a barcode on Open Food Facts. Returns a Product-shaped dict, or
    None for a genuine "not found" -- a clean 404, a well-formed response with
    no matching product. Malformed/unexpected responses are never cached.

    Raises OffLookupError if OFF couldn't be reached or answered at all
    (timeout, connection failure, repeated 5xx/429) after retries are
    exhausted -- a real failure, distinct from a genuine miss, that callers
    must not silently swallow. Results are cached in-process for a while (see
    _TTL_*_SECONDS) so repeated scans of the same barcode don't hit the
    network every time; errors are never cached (see _ERROR).
    """
    hit, cached = _cache_get(barcode)
    if hit:
        return cached

    try:
        async with asyncio.timeout(_TOTAL_LOOKUP_SECONDS):
            result = await _fetch_off(barcode)
    except TimeoutError:
        result = _ERROR
    if result is _ERROR:
        # Transient failure: don't cache, so the next scan retries immediately.
        raise OffLookupError("Open Food Facts lookup failed; retry or enter the product manually")
    _cache_set(barcode, result)
    return result


async def _bounded_body(response):
    content_type=response.headers.get('content-type','').split(';',1)[0].strip().lower()
    if content_type!='application/json' and not (content_type.startswith('application/') and content_type.endswith('+json')):
        raise ValueError('unexpected metadata content type')
    coding=response.headers.get('content-encoding','identity').strip().lower()
    if coding not in {'identity','','gzip','deflate'}:raise ValueError('unsupported content encoding')
    declared=response.headers.get('content-length')
    expected=int(declared) if declared is not None else None
    if expected is not None and not 0<=expected<=_MAX_RESPONSE_BYTES:raise ValueError('metadata size')
    # Preloaded custom transports (including fixtures) already hold decoded
    # bytes; real streamed network responses use the bounded raw decoder below.
    if response.is_stream_consumed:
        body=response.content
        if len(body)>_MAX_RESPONSE_BYTES:raise ValueError('metadata size')
        return body
    decoder=zlib.decompressobj(16+zlib.MAX_WBITS if coding=='gzip' else zlib.MAX_WBITS) if coding in {'gzip','deflate'} else None
    body=bytearray();wire_size=0
    async for chunk in response.aiter_raw():
        wire_size+=len(chunk)
        if wire_size>_MAX_RESPONSE_BYTES:raise ValueError('metadata size')
        try:decoded=decoder.decompress(chunk,_MAX_RESPONSE_BYTES-len(body)+1) if decoder else chunk
        except zlib.error:raise ValueError('invalid compression') from None
        body.extend(decoded)
        if len(body)>_MAX_RESPONSE_BYTES:raise ValueError('metadata size')
    if expected is not None and wire_size!=expected:raise ValueError('truncated metadata')
    if decoder and (not decoder.eof or decoder.unused_data or decoder.unconsumed_tail):raise ValueError('invalid compression')
    return bytes(body)


def _finite_float(value):
    number=float(value)
    if not math.isfinite(number):raise ValueError('nonfinite metadata')
    return number


async def _request_off(barcode: str) -> dict:
    if _client is None:raise httpx.ConnectError('OFF HTTP client not initialized')
    url=f"{settings.off_base_url}/api/v2/product/{quote(barcode,safe='')}.json"
    async with _client.stream('GET',url,params={'fields':_FIELDS},headers={'User-Agent':settings.off_user_agent,'Accept':'application/json','Accept-Encoding':'identity'}) as response:
        response.raise_for_status()
        body=await _bounded_body(response)
    try:
        return json.loads(body.decode('utf-8'),parse_float=_finite_float,
            parse_constant=lambda value:(_ for _ in ()).throw(ValueError('nonfinite metadata')))
    except (UnicodeError,RecursionError):raise ValueError('invalid metadata JSON') from None


def _text(product,key,maximum):
    value=product.get(key)
    if value is None:return None
    if not isinstance(value,str) or len(value)>maximum:raise ValueError('invalid metadata field')
    return value.strip() or None


def _product(data,barcode):
    if not isinstance(data,dict) or type(data.get('status')) is not int or data['status'] not in {0,1}:
        raise ValueError('invalid metadata object')
    if 'product' in data and data['product'] is not None and not isinstance(data['product'],dict):raise ValueError('invalid product object')
    if data['status']==0:return None
    product=data.get('product')
    if not isinstance(product,dict):raise ValueError('invalid product object')
    name=_text(product,'product_name',1024) or _text(product,'product_name_en',1024)
    # Validate even unused fallback fields instead of retaining arbitrary data.
    _text(product,'product_name_en',1024)
    if not name:raise ValueError('missing product name')
    category=_text(product,'categories',4096)
    small=_text(product,'image_front_small_url',2048)
    image=_text(product,'image_url',2048)
    unit=_text(product,'product_quantity_unit',64)
    amount=product.get('product_quantity')
    if amount is not None and amount!='':
        if isinstance(amount,bool) or not isinstance(amount,(str,int,float)) or len(str(amount))>64:raise ValueError('invalid product quantity')
        amount=_finite_float(amount)
        if amount<0 or amount>1e12:raise ValueError('invalid product quantity')
        amount=amount or None
    else:amount=None
    return {'barcode':barcode,'name':name,'category':category.split(',')[0].strip() or None if category else None,
        'image_url':small or image,'amount':amount,'quantity_unit':unit}


async def _fetch_off(barcode: str) -> dict | None | object:
    data = None
    for attempt in range(_MAX_ATTEMPTS):
        try:
            data = await _request_off(barcode)
            break
        except httpx.HTTPStatusError as exc:
            # Only an explicit 404 is a durable miss. Redirects/other failures
            # must never poison the unknown-product cache.
            status = exc.response.status_code
            retryable = status == 429 or status >= 500
            if status==404:return None
            if not retryable:return _ERROR
            if attempt == _MAX_ATTEMPTS - 1:
                return _ERROR
        except ValueError:
            if attempt == _MAX_ATTEMPTS - 1:return _ERROR
        except httpx.HTTPError:
            # No response at all: timeout, connection refused, DNS failure, etc.
            # Retried like the above, but unlike a malformed response this is a
            # genuine failure to reach OFF -- if every attempt fails, it must
            # propagate as OffLookupError, not be cached as a false "not found".
            if attempt == _MAX_ATTEMPTS - 1:
                return _ERROR
        await asyncio.sleep(_RETRY_BACKOFF_SECONDS[attempt])

    try:return _product(data,barcode)
    except (ValueError,OverflowError,TypeError):return _ERROR
