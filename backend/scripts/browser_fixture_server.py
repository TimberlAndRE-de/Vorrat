"""Isolated browser fixture upstreams; production startup never imports this."""
import os
from pathlib import Path
import uvicorn


def main():
    if os.environ.get('VORRAT_SYNTHETIC_BROWSER_TEST')!='1' or not Path('/data/synthetic-browser-fixture').is_file():
        raise RuntimeError('requires generated synthetic browser fixture')
    from app.main import app
    from app.routers import barcode, products
    from app.off_client import OffLookupError
    image_url='https://images.openfoodfacts.org/images/products/synthetic-browser-fixture.jpg'
    async def lookup(code):
        if code!='9780201379624':raise OffLookupError('unexpected synthetic upstream barcode')
        return {'barcode':code,'name':'Synthetic OFF milk','image_url':image_url,'category':'Synthetic pantry','amount':1,'quantity_unit':'pcs'}
    # Stub only the external upstream boundary. Real browser/API auth, forms,
    # reference assertions, durable image publication and stock writes still run.
    barcode.lookup_off=lookup
    original=products._stage_remote_image
    products._stage_remote_image=lambda url:(Path('/data/uploads/synthetic.jpg').read_bytes(),'.jpg') if url==image_url else original(url)
    uvicorn.run(app,host='0.0.0.0',port=8099,ssl_keyfile='/certs/key.pem',ssl_certfile='/certs/cert.pem',proxy_headers=False)


if __name__=='__main__':main()
