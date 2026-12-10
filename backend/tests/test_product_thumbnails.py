import io
from PIL import Image


def test_master_image_reference_and_bounded_authenticated_thumbnail(client, tmp_path, db_engine):
    from app.config import settings
    image=Image.new('RGB',(2000,1000),'white')
    path=__import__('pathlib').Path(settings.uploads_dir)/'synthetic-master.png'
    image.save(path)
    product=client.post('/api/products',json={'name':'Master'}).json()
    from sqlalchemy.orm import Session
    from app.models import Product
    with Session(db_engine) as db:
        db.get(Product,product['id']).image_url='/uploads/synthetic-master.png'
        db.commit()
    product['image_url']='/uploads/synthetic-master.png'
    entry=client.post('/api/stock',json={'product_id':product['id'],'amount':2}).json()
    row=client.get('/api/stock').json()[0]
    assert row['product_image_url']==product['image_url']
    response=client.get(row['product_image_url']+'?thumbnail=1')
    assert response.status_code==200 and response.headers['content-type']=='image/jpeg'
    with Image.open(io.BytesIO(response.content)) as thumb:
        assert thumb.size==(192,96) and not thumb.getexif()
    assert path.read_bytes().startswith(b'\x89PNG')
    assert 'no-store' in response.headers['cache-control']
    assert client.get('/uploads/missing.png?thumbnail=1').status_code==404
    client.cookies.clear()
    assert client.get(row['product_image_url']+'?thumbnail=1').status_code==401
