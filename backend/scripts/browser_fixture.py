"""Synthetic-only HTTPS browser fixture. Never seed an existing installation."""
import io
import os
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from app import auth
from app.db import SessionLocal
from app.models import Product, StockEntry, Location


def main():
    if os.environ.get('VORRAT_SYNTHETIC_BROWSER_TEST') != '1':
        raise RuntimeError('requires an explicitly isolated synthetic browser fixture')
    root=Path('/data')
    if (root/'synthetic-browser-fixture').exists():
        raise RuntimeError('refusing repeated seed')
    with SessionLocal() as db:
        if db.query(Product).count() or db.query(Location).count():
            raise RuntimeError('refusing populated inventory')
    auth.bootstrap('browser-admin',os.environ['BROWSER_TEST_PASSWORD'])
    (root/'uploads').mkdir(exist_ok=True)
    evidence=Path('/evidence')
    label=Image.new('RGB',(1000,240),'white')
    ImageDraw.Draw(label).text((25,65),'MHD 03.10.2027',fill='black',font=ImageFont.load_default(size=70))
    for name,format in [('label.png','PNG'),('label.jpg','JPEG')]:
        label.save(evidence/name,format=format)
    master=Image.new('RGB',(320,400),'#e2eeea')
    drawing=ImageDraw.Draw(master);drawing.rounded_rectangle((40,20,280,380),radius=15,fill='#08776c')
    drawing.rectangle((40,160,280,250),fill='white');drawing.text((75,180),'OATS',fill='#164c42',font=ImageFont.load_default(size=40))
    master.save(root/'uploads'/'synthetic.jpg')
    Image.new('RGB',(800,240),'white').save(evidence/'blank.png')
    (evidence/'unsupported.heic').write_bytes(b'unsupported synthetic HEIC placeholder')
    with SessionLocal() as db:
        shelf=Location(name='Synthetic shelf');db.add(shelf);db.flush()
        product=Product(name='Synthetic oats',barcode='4006381333931',image_url='/uploads/synthetic.jpg')
        db.add(product);db.flush()
        db.add_all([StockEntry(product_id=product.id,amount=2,location_id=shelf.id),StockEntry(product_id=product.id,amount=3)])
        missing=Product(name='Missing image',image_url='/uploads/missing.jpg');db.add(missing);db.flush()
        db.add(StockEntry(product_id=missing.id,amount=1))
        db.commit()
    root.joinpath('synthetic-browser-fixture').write_text('Synthetic disposable database only')
    # Test-only executable shim: valid cases exec the real local Tesseract;
    # timeout cases sleep in that same bounded worker until production kills it.
    shim=Path('/tmp/browser-bin');shim.mkdir()
    engine=shim/'tesseract'
    engine.write_text("#!/app/.venv/bin/python\nimport os,sys,time\nfrom pathlib import Path\nif Path('/evidence/ocr-mode').read_text().strip()=='timeout':time.sleep(30)\nos.execv('/usr/bin/tesseract',['/usr/bin/tesseract',*sys.argv[1:]])\n")
    engine.chmod(0o700)
    (evidence/'ocr-mode').write_text('normal')


if __name__=='__main__':main()
