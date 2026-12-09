"""Controlled OFF streams only; no requests to the public service."""
import asyncio
import gzip
import json
import time
import httpx
import pytest
from app import off_client as off

class Chunks(httpx.AsyncByteStream):
    def __init__(self,data,step=4096):self.data=data;self.step=step;self.read=0;self.closed=False
    async def __aiter__(self):
        for start in range(0,len(self.data),self.step):
            self.read+=1;yield self.data[start:start+self.step]
    async def aclose(self):self.closed=True

@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    off._CACHE.clear();monkeypatch.setattr(off,'_MAX_ATTEMPTS',1)
    yield
    off._CACHE.clear()

def lookup(monkeypatch,body,headers=None):
    streams=[];requests=[]
    def response(request):
        requests.append(request);stream=Chunks(body);streams.append(stream)
        return httpx.Response(200,headers={'content-type':'application/json'}|(headers or {}),stream=stream)
    client=httpx.AsyncClient(transport=httpx.MockTransport(response),trust_env=False,follow_redirects=False)
    monkeypatch.setattr(off,'_client',client)
    try:return asyncio.run(off.lookup_off('synthetic')),streams,requests
    finally:asyncio.run(client.aclose())

@pytest.mark.parametrize('data',[[],None,True,{'status':0,'product':[]},{'status':1,'product':[]},{'status':1,'product':{'product_name':'x'*1025}},
    {'status':1,'product':{'product_name':3}},{'status':1,'product':{'product_name':'Valid','categories':[]}},
    {'status':1,'product':{'product_name':'Valid','product_quantity':float('nan')}},
    {'status':1,'product':{'product_name':'Valid','product_quantity':-1}},
    {'status':1,'product':{'product_name':'Valid','product_quantity':1e100}}])
def test_invalid_shapes_fields_and_nonfinite_values_are_never_cached(monkeypatch,data):
    with pytest.raises(off.OffLookupError):lookup(monkeypatch,json.dumps(data).encode())
    assert 'synthetic' not in off._CACHE

@pytest.mark.parametrize('coding',['identity','gzip','deflate'])
def test_decoded_and_wire_budgets_are_enforced(monkeypatch,coding):
    import zlib
    body=json.dumps({'status':1,'product':{'product_name':'x'*(off._MAX_RESPONSE_BYTES*4)}}).encode()
    if coding=='gzip':body=gzip.compress(body)
    if coding=='deflate':body=zlib.compress(body)
    with pytest.raises(off.OffLookupError):lookup(monkeypatch,body,{'content-encoding':coding})
    assert 'synthetic' not in off._CACHE

@pytest.mark.parametrize('headers,body',[({'content-type':'text/html'},b'<html>'),({},b'{'),({'content-length':'100'},b'{}'),({'content-encoding':'gzip'},b'bad gzip')])
def test_malformed_content_truncation_and_compression_fail_closed(monkeypatch,headers,body):
    with pytest.raises(off.OffLookupError):lookup(monkeypatch,body,headers)
    assert off._CACHE=={}

@pytest.mark.parametrize('coding',['identity','gzip','deflate'])
def test_legitimate_bounded_streams_and_required_field_request(monkeypatch,coding):
    import zlib
    body=json.dumps({'status':1,'product':{'product_name':'Synthetic oats','categories':'Pantry, Grain','product_quantity':'1.5','product_quantity_unit':'kg','image_front_small_url':'https://images.openfoodfacts.org/synthetic.jpg'}}).encode()
    if coding=='gzip':body=gzip.compress(body)
    if coding=='deflate':body=zlib.compress(body)
    result,streams,requests=lookup(monkeypatch,body,{'content-encoding':coding,'content-length':str(len(body))})
    assert result['name']=='Synthetic oats' and result['amount']==1.5 and result['category']=='Pantry'
    assert streams[0].closed and len(streams)==1
    assert 'product_name' in requests[0].url.params['fields']
    assert 'authorization' not in requests[0].headers and 'cookie' not in requests[0].headers
    assert off._cache_get('synthetic')[0] is True


def test_wall_deadline_bounds_the_entire_request_and_does_not_cache(monkeypatch):
    monkeypatch.setattr(off,'_TOTAL_LOOKUP_SECONDS',0.02)
    async def never_returns(barcode):await asyncio.Event().wait()
    monkeypatch.setattr(off,'_request_off',never_returns)
    start=time.monotonic()
    with pytest.raises(off.OffLookupError):asyncio.run(off.lookup_off('synthetic'))
    assert time.monotonic()-start<1 and off._CACHE=={}


def test_retry_sleep_is_also_inside_total_deadline(monkeypatch):
    monkeypatch.setattr(off,'_TOTAL_LOOKUP_SECONDS',0.02);monkeypatch.setattr(off,'_MAX_ATTEMPTS',3);monkeypatch.setattr(off,'_RETRY_BACKOFF_SECONDS',(5,5))
    calls=[]
    async def failure(barcode):calls.append(barcode);raise httpx.ConnectError('controlled failure')
    monkeypatch.setattr(off,'_request_off',failure)
    with pytest.raises(off.OffLookupError):asyncio.run(off.lookup_off('synthetic'))
    assert len(calls)==1 and off._CACHE=={}
