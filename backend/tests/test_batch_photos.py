import hashlib
import io
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import event, select, create_engine
from sqlalchemy.orm import sessionmaker

from app import batch_photos
from app.db import Base, get_db
from app.main import app
from app.models import BatchPhoto, LegacyProductImage
from test_product_barcodes_and_image import PNG_BYTES


def stock(client, product=None):
    product = product or client.post('/api/products', json={'name':'Photo milk'}).json()
    return product, client.post('/api/stock', json={'product_id': product['id'], 'amount': 2}).json()


def upload(client, entry, content=PNG_BYTES, mime='image/png', **fields):
    return client.post(f"/api/stock/{entry['id']}/photos", files={'file': ('../../private.png', content, mime)}, data=fields,
                       headers={'X-Vorrat-Batch':entry['batch_uuid']} if entry.get('batch_uuid') else {})


def test_independent_batch_collections_thumbnails_and_private_activity(client):
    product, first = stock(client)
    _, second = stock(client, product)
    one = upload(client, first, caption='Label', purpose='expiry')
    two = upload(client, first)
    assert one.status_code == two.status_code == 201
    assert client.get(f"/api/stock/{second['id']}/photos").json() == []
    photos = client.get(f"/api/stock/{first['id']}/photos").json()
    assert len(photos) == 2 and photos[0]['stock_id'] == first['id']
    for photo in photos:
        for field in ('url', 'thumbnail_url'):
            response = client.get(photo[field])
            assert response.status_code == 200 and 'no-store' in response.headers['cache-control']
            with Image.open(io.BytesIO(response.content)) as image:
                assert image.format == 'JPEG'
                assert max(image.size) <= 384 if field == 'thumbnail_url' else True
                assert not image.getexif()
        assert client.get('/uploads/batch-'+photo['id']+'.jpg').status_code == 404
    history = client.get('/api/activity', params={'kind':'photo_added'}).json()['items']
    assert len(history) == 2 and history[0]['actor_name'] == 'administrator'
    assert '../../private.png' not in json.dumps(history) and '/uploads/' not in json.dumps(history)
    assert client.get(f"/api/products/{product['id']}").json()['image_url'] is None


def test_partial_full_consumption_undo_move_merge_and_delete_preserve_ownership(client):
    product, entry = stock(client)
    photo = upload(client, entry).json()
    partial = client.post(f"/api/stock/{entry['id']}/consume", json={'amount': 0.5}).json()
    assert len(client.get(f"/api/stock/{entry['id']}/photos").json()) == 1
    partial_undo = client.post('/api/stock/undo/'+str(partial['consumption_log_id'])).json()
    assert client.get(f"/api/stock/{partial_undo['id']}/photos").json() == []
    consumed = client.post(f"/api/stock/{entry['id']}/consume", json={'amount': 1.5}).json()
    assert client.get(photo['url']).status_code == 200
    restored = client.post('/api/stock/undo/'+str(consumed['consumption_log_id']))
    assert restored.status_code == 201
    restored = restored.json()
    assert client.get(f"/api/stock/{restored['id']}/photos").json()[0]['id'] == photo['id']
    location = client.post('/api/locations', json={'name':'Cupboard'}).json()
    assert client.patch(f"/api/stock/{restored['id']}", json={'location_id':location['id']}).status_code == 200
    keeper = client.post('/api/products', json={'name':'Keeper milk'}).json()
    assert client.post(f"/api/products/{product['id']}/merge", json={'into_product_id':keeper['id']}).status_code == 200
    assert client.get(f"/api/stock/{restored['id']}/photos").json()[0]['id'] == photo['id']
    assert client.delete(f"/api/stock/{restored['id']}").status_code == 204
    assert client.get(photo['url']).status_code == 200  # retained archive, never transferred by numeric ID reuse
    assert client.get(f"/api/stock/{partial_undo['id']}/photos").json() == []


def test_photo_deletion_is_transactional_and_cleanup_is_deferred(client, db_engine, tmp_path):
    _, entry = stock(client)
    photo = upload(client, entry).json()
    def reject(connection, cursor, statement, params, context, many):
        if statement.startswith('INSERT INTO household_activity'):
            raise RuntimeError('audit full')
    original = set((tmp_path/'uploads').iterdir())
    event.listen(db_engine, 'before_cursor_execute', reject)
    try:
        with pytest.raises(RuntimeError, match='audit full'): upload(client, entry)
        with pytest.raises(RuntimeError, match='audit full'):
            client.delete(f"/api/stock/{entry['id']}/photos/{photo['id']}")
    finally:
        event.remove(db_engine, 'before_cursor_execute', reject)
    assert set((tmp_path/'uploads').iterdir()) == original
    assert client.get(photo['url']).status_code == 200
    assert client.delete(f"/api/stock/{entry['id']}/photos/{photo['id']}").status_code == 204
    assert client.get(photo['url']).status_code == 404
    assert all(p.exists() for p in original)
    assert client.get('/api/activity', params={'kind':'photo_removed'}).json()['items']


@pytest.mark.parametrize('content,mime,status', [(b'', 'image/png', 422), (b'not-image','image/png',415),
    (PNG_BYTES,'image/jpeg',415), (PNG_BYTES,'text/html',415), (b'x'*(10*1024*1024+1),'image/png',413)])
def test_invalid_content(client, content, mime, status):
    _, entry = stock(client)
    assert upload(client, entry, content, mime).status_code == status
    assert client.get(f"/api/stock/{entry['id']}/photos").json() == []


def test_dimensions_limits_metadata_and_file_failures(client, monkeypatch):
    _, entry = stock(client)
    image = io.BytesIO(); Image.new('RGB',(8193,1)).save(image,'PNG')
    assert upload(client, entry, image.getvalue()).status_code == 415
    assert upload(client, entry, caption='x'*201).status_code == 422
    assert upload(client, entry, purpose='ocr').status_code == 422
    original = batch_photos.os.open
    def fail(*args, **kwargs):
        if str(args[0]).endswith('-thumb.jpg'): raise OSError('synthetic disk failure')
        return original(*args, **kwargs)
    with monkeypatch.context() as changes:
        changes.setattr(batch_photos.os, 'open', fail)
        with pytest.raises(OSError, match='synthetic'): upload(client, entry)
    assert client.get(f"/api/stock/{entry['id']}/photos").json() == []
    assert not list(Path(batch_photos.settings.uploads_dir).glob('batch-*'))
    for _ in range(12): assert upload(client, entry).status_code == 201
    assert upload(client, entry).status_code == 409


def test_authentication_scope_csrf_and_symlink_boundaries(client, tmp_path):
    _, entry = stock(client)
    photo = upload(client, entry).json()
    assert client.post(f"/api/stock/{entry['id']}/photos", files={'file':('x.png',PNG_BYTES,'image/png')}, headers={'X-CSRF-Token':''}).status_code == 403
    token = client.post('/api/auth/tokens',json={'name':'read','scopes':['inventory:read'],'expires_at':int(time.time())+3600}).json()['secret']
    paths = [photo['url'], photo['thumbnail_url'], f"/api/stock/{entry['id']}/photos", '/api/legacy-product-images?product_id=1']
    cookie = dict(client.cookies)
    client.cookies.clear()
    for path in paths:
        assert client.get(path).status_code == 401
        assert client.get(path,headers={'Authorization':'Bearer '+token}).status_code == 403
    client.cookies.update(cookie)
    target = batch_photos.path(photo['id']); target.unlink(); target.symlink_to(tmp_path/'auth.db')
    assert client.get(photo['url']).status_code == 404
    assert client.get('/api/batch-photos/%2e%2e/image').status_code == 400


def test_product_upload_removed_and_untrusted_master_sources_rejected(client):
    product, _ = stock(client)
    assert client.post(f"/api/products/{product['id']}/image",files={'file':('x.png',PNG_BYTES,'image/png')}).status_code == 403
    for url in ('https://evil.invalid/x.png', '/uploads/x.png', 'http://images.openfoodfacts.org/x.png', 'https://images.openfoodfacts.org@evil.invalid/x.png'):
        assert client.post('/api/products',json={'name':'Unsafe','image_url':url}).status_code == 422
        assert client.patch(f"/api/products/{product['id']}",json={'image_url':url}).status_code == 422


def test_explicit_legacy_assignment_copies_without_reassigning_original(client, db_engine, tmp_path):
    from sqlalchemy.orm import Session
    product, entry = stock(client)
    (tmp_path/'uploads/old.png').write_bytes(PNG_BYTES)
    with Session(db_engine) as db:
        db.add(LegacyProductImage(id='legacy-1',product_id=product['id'],product_uuid=product['product_uuid'],product_name='Old name',reference='/uploads/old.png')); db.commit()
    legacy = client.get('/api/legacy-product-images',params={'product_id':product['id']}).json()
    assert legacy[0]['available'] is True
    assert client.get(legacy[0]['url']).content == PNG_BYTES
    assigned = client.post(f"/api/stock/{entry['id']}/photos/from-legacy",json={'legacy_id':'legacy-1'})
    assert assigned.status_code == 201 and assigned.json()['stock_id'] == entry['id']
    assert (tmp_path/'uploads/old.png').read_bytes() == PNG_BYTES


def test_concurrent_uploads_respect_batch_limit(client, tmp_path):
    from app.models import Product, StockEntry
    engine = create_engine('sqlite:///'+str(tmp_path/'concurrent.db'),connect_args={'check_same_thread':False,'timeout':15})
    Base.metadata.create_all(engine); factory=sessionmaker(bind=engine,expire_on_commit=False)
    with factory() as db:
        product=Product(name='Concurrent');db.add(product);db.flush()
        entry=StockEntry(product_id=product.id,amount=1);db.add(entry);db.commit(); identifier=entry.id; lifetime=entry.batch_uuid
    def dependency():
        with factory() as db: yield db
    previous=app.dependency_overrides[get_db];app.dependency_overrides[get_db]=dependency
    try:
        for _ in range(11): assert upload(client,{'id':identifier,'batch_uuid':lifetime}).status_code == 201
        with ThreadPoolExecutor(2) as pool:
            statuses=list(pool.map(lambda _:upload(client,{'id':identifier,'batch_uuid':lifetime}).status_code,range(2)))
        assert sorted(statuses)==[201,409]
        with factory() as db: assert len(db.scalars(select(BatchPhoto)).all())==12
    finally:
        app.dependency_overrides[get_db]=previous;engine.dispose()


def test_real_legacy_migration_preserves_ambiguous_images_without_inventing_ownership(tmp_path):
    import sqlite3
    from alembic import command
    from alembic.config import Config
    path = tmp_path/'vorrat.db'
    config = Config(str(Path(__file__).resolve().parents[1]/'alembic.ini'))
    config.attributes['db_url'] = 'sqlite:///'+str(path)
    command.upgrade(config, 'd620260001')
    urls = ['/uploads/1-cached.png', '/uploads/manual.png', 'https://unknown.invalid/photo.png', 'https://images.openfoodfacts.org/photo.jpg', 'https://[malformed']
    with sqlite3.connect(path) as db:
        for i, url in enumerate(urls, 1):
            db.execute("INSERT INTO products(id,name,image_url,quantity_unit) VALUES(?,?,?,'pcs')",(i,'Legacy '+str(i),url))
            db.execute('INSERT INTO stock_entries(product_id,amount) VALUES(?,2)',(i,))
        before = db.execute('SELECT * FROM stock_entries').fetchall()
    uploads = tmp_path/'uploads'; uploads.mkdir(); (uploads/'manual.png').write_bytes(PNG_BYTES)
    command.upgrade(config, 'head'); command.upgrade(config, 'head')
    with sqlite3.connect(path) as db:
        rows = db.execute('SELECT * FROM stock_entries').fetchall()
        assert [row[:len(before[0])] for row in rows] == before
        assert all(len(row[0]) == 36 for row in db.execute('SELECT batch_uuid FROM stock_entries'))
        assert db.execute('SELECT count(*) FROM batch_photos').fetchone()[0] == 0
        assert db.execute('SELECT count(*) FROM legacy_product_images').fetchone()[0] == 4
        assert db.execute('SELECT image_url FROM products WHERE id=4').fetchone()[0] == urls[3]
        assert db.execute('SELECT image_url FROM products WHERE id=1').fetchone()[0] is None
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert (uploads/'manual.png').read_bytes() == PNG_BYTES


def test_offline_reconciliation_never_quarantines_referenced_originals(tmp_path):
    import sqlite3
    from app.photo_maintenance import reconcile
    uploads=tmp_path/'uploads';uploads.mkdir()
    identifier='a'*32; orphan='b'*32
    with sqlite3.connect(tmp_path/'vorrat.db') as db:
        db.execute('CREATE TABLE batch_photos(id TEXT,sha256 TEXT)')
        db.execute('CREATE TABLE legacy_product_images(reference TEXT)')
        db.execute('CREATE TABLE products(image_url TEXT)')
        db.execute('INSERT INTO batch_photos VALUES(?,?)',(identifier,hashlib.sha256(PNG_BYTES).hexdigest()))
    for photo in (identifier, orphan):
        for suffix in ('','-thumb'):
            target=uploads/('batch-'+photo+suffix+'.jpg');target.write_bytes(PNG_BYTES)
            os.utime(target,(time.time()-90000,)*2)
    assert reconcile(tmp_path) == 2
    assert reconcile(tmp_path, True) == 2
    assert (uploads/('batch-'+identifier+'.jpg')).exists()
    assert (uploads/'orphan-quarantine'/('batch-'+orphan+'.jpg')).exists()
    (uploads/('batch-'+identifier+'.jpg')).write_bytes(b'corrupt')
    with pytest.raises(RuntimeError, match='digest'):reconcile(tmp_path,True)


def test_stale_batch_intent_cannot_attach_to_a_recycled_numeric_id(client):
    product, entry = stock(client)
    old_uuid = entry['batch_uuid']
    assert client.delete(f"/api/stock/{entry['id']}").status_code == 204
    _, replacement = stock(client, product)
    assert replacement['id'] == entry['id'] and replacement['batch_uuid'] != old_uuid
    path=f"/api/stock/{entry['id']}/photos"
    headers={'X-Vorrat-Batch':old_uuid}
    assert client.get(path,headers=headers).status_code == 409
    assert client.post(path,files={'file':('stale.png',PNG_BYTES,'image/png')},headers=headers).status_code == 409
    assert client.get(path,headers={'X-Vorrat-Batch':replacement['batch_uuid']}).json() == []


def test_uncertain_commit_keeps_files_for_safe_offline_reconciliation(client, monkeypatch, tmp_path):
    from sqlalchemy.orm import Session
    _, entry = stock(client)
    def fail_commit(db):
        raise RuntimeError('uncertain photo commit')
    with monkeypatch.context() as changes:
        changes.setattr(Session, 'commit', fail_commit)
        with pytest.raises(RuntimeError, match='uncertain photo'): upload(client, entry)
    assert client.get(f"/api/stock/{entry['id']}/photos").json() == []
    # Metadata did not commit in this simulated case, but deletion would be
    # unsafe if the commit outcome were genuinely unknown.
    assert len(list((tmp_path/'uploads').glob('batch-*.jpg'))) == 2


def test_collection_read_pins_batch_uuid_even_if_id_reused_between_queries(client, monkeypatch):
    from types import SimpleNamespace
    from app.routers import batch_photos as routes
    product, entry = stock(client)
    assert client.delete(f"/api/stock/{entry['id']}").status_code == 204
    _, replacement = stock(client, product)
    assert replacement['id'] == entry['id']
    assert upload(client, replacement).status_code == 201
    # Deterministically model a reader that validated the old batch immediately
    # before a writer committed its deletion/replacement and new photo.
    monkeypatch.setattr(routes, 'entry_or_404', lambda *_: SimpleNamespace(batch_uuid=entry['batch_uuid']))
    assert client.get(f"/api/stock/{entry['id']}/photos").json() == []


def test_legacy_provenance_survives_numeric_product_reuse_and_rejects_cross_product(client, db_engine, tmp_path):
    from sqlalchemy.orm import Session
    product, entry = stock(client)
    original = tmp_path/'uploads/legacy-lifetime.png'; original.write_bytes(PNG_BYTES)
    with Session(db_engine) as db:
        db.add(LegacyProductImage(id='legacy-lifetime', product_id=product['id'], product_uuid=product['product_uuid'],
            product_name=product['name'], reference='/uploads/legacy-lifetime.png')); db.commit()
    other, other_entry = stock(client, client.post('/api/products', json={'name':'Other'}).json())
    assert client.post(f"/api/stock/{other_entry['id']}/photos/from-legacy",json={'legacy_id':'legacy-lifetime'}).status_code == 409
    assert client.post(f"/api/stock/{entry['id']}/photos/from-legacy",json={'legacy_id':'legacy-lifetime'}).status_code == 201
    assert client.delete(f"/api/stock/{entry['id']}").status_code == 204
    assert client.delete(f"/api/products/{product['id']}").status_code == 204
    # Remove the higher ID too, so SQLite actually recycles the original ID.
    assert client.delete(f"/api/stock/{other_entry['id']}").status_code == 204
    assert client.delete(f"/api/products/{other['id']}").status_code == 204
    replacement, batch = stock(client)
    assert replacement['id'] > other['id'] and replacement['product_uuid'] != product['product_uuid']  # Tombstones preserve catalog lifetimes.
    assert client.get('/api/legacy-product-images',params={'product_id':replacement['id'],'product_uuid':replacement['product_uuid']}).json() == []
    assert client.get('/api/legacy-product-images',params={'product_id':replacement['id'],'product_uuid':product['product_uuid']}).status_code == 409
    assert client.post(f"/api/stock/{batch['id']}/photos/from-legacy",json={'legacy_id':'legacy-lifetime'}).status_code == 409
    assert original.read_bytes() == PNG_BYTES
    assert client.get('/api/legacy-product-images/legacy-lifetime/image').content == PNG_BYTES


def test_product_merge_preserves_but_does_not_invent_legacy_provenance(client, db_engine, tmp_path):
    from sqlalchemy.orm import Session
    product, entry = stock(client)
    keeper = client.post('/api/products',json={'name':'Keeper'}).json()
    original=tmp_path/'uploads/merge-legacy.png';original.write_bytes(PNG_BYTES)
    with Session(db_engine) as db:
        db.add(LegacyProductImage(id='legacy-merge',product_id=product['id'],product_uuid=product['product_uuid'],product_name=product['name'],reference='/uploads/merge-legacy.png'));db.commit()
    assert client.post(f"/api/products/{product['id']}/merge",json={'into_product_id':keeper['id']}).status_code == 200
    assert client.get('/api/legacy-product-images',params={'product_id':keeper['id']}).json() == []
    assert client.post(f"/api/stock/{entry['id']}/photos/from-legacy",json={'legacy_id':'legacy-merge'}).status_code == 409
    assert original.read_bytes() == PNG_BYTES


def test_prior_review_schema_migration_keeps_ambiguous_provenance_unbound(tmp_path):
    import sqlite3
    from alembic import command
    from alembic.config import Config
    config=Config(str(Path(__file__).resolve().parents[1]/'alembic.ini'))
    path=tmp_path/'review.db';config.attributes['db_url']='sqlite:///'+str(path)
    command.upgrade(config,'d820260001')
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO products(id,name,quantity_unit,product_uuid) VALUES(1,'Current reused product','pcs','current')")
        db.execute("INSERT INTO legacy_product_images(id,product_id,product_name,reference) VALUES('legacy-1',1,'Deleted original','/uploads/original.png')")
        db.execute('DROP INDEX ix_products_product_uuid');db.execute('ALTER TABLE products DROP COLUMN product_uuid')
        db.execute('DROP INDEX ix_legacy_product_images_product_uuid');db.execute('ALTER TABLE legacy_product_images DROP COLUMN product_uuid')
    command.upgrade(config,'head');command.upgrade(config,'head')
    with sqlite3.connect(path) as db:
        assert len(db.execute('SELECT product_uuid FROM products').fetchone()[0])==36
        assert db.execute('SELECT product_uuid,reference FROM legacy_product_images').fetchone()==(None,'/uploads/original.png')
        assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
