"""Alternate product barcodes (#208, #223) and product photo upload (#210).

Ported from smoke_test.sh, which was the only coverage for these routes.
"""

import base64

# Smallest valid PNG (1x1), inline so this has no fixture-file dependency.
PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAEUlEQVR4nGP4z8AARwgWXg4A"
    "rpMP8aaUSCMAAAAASUVORK5CYII="
)


def _product(client, name, **kwargs):
    return client.post("/api/products", json={"name": name, **kwargs}).json()


def _batch(client, product):
    return client.post('/api/stock', json={'product_id': product['id'], 'amount': 1}).json()


def test_add_alternate_barcode_resolves_via_lookup(client):
    product = _product(client, "Milk", barcode="111")

    response = client.post(f"/api/products/{product['id']}/barcodes", json={"code": "222"})
    assert response.status_code == 201
    assert response.json()["extra_barcodes"] == ["222"]

    lookup = client.get("/api/barcode/222").json()
    assert lookup["source"] == "local"
    assert lookup["product"]["id"] == product["id"]


def test_alternate_barcode_is_normalized(client):
    product = _product(client, "Milk")
    client.post(f"/api/products/{product['id']}/barcodes", json={"code": "  333  "})
    assert client.get(f"/api/products/{product['id']}").json()["extra_barcodes"] == ["333"]


def test_remove_alternate_barcode(client):
    product = _product(client, "Milk")
    client.post(f"/api/products/{product['id']}/barcodes", json={"code": "222"})

    response = client.delete(f"/api/products/{product['id']}/barcodes/222")
    assert response.status_code == 200
    assert response.json()["extra_barcodes"] == []


def test_remove_unknown_alternate_barcode_is_404(client):
    product = _product(client, "Milk")
    assert client.delete(f"/api/products/{product['id']}/barcodes/999").status_code == 404


def test_alternate_barcode_cannot_collide_with_a_primary_barcode(client):
    """One global namespace (#223) -- otherwise barcode.py's primary-first
    lookup would silently shadow the alternate."""
    _product(client, "Milk", barcode="111")
    other = _product(client, "Bread")

    response = client.post(f"/api/products/{other['id']}/barcodes", json={"code": "111"})
    assert response.status_code == 409


def test_alternate_barcode_cannot_collide_with_another_products_alternate(client):
    first = _product(client, "Milk")
    second = _product(client, "Bread")
    client.post(f"/api/products/{first['id']}/barcodes", json={"code": "222"})

    response = client.post(f"/api/products/{second['id']}/barcodes", json={"code": "222"})
    assert response.status_code == 409


def test_primary_barcode_cannot_collide_with_an_existing_alternate(client):
    first = _product(client, "Milk")
    client.post(f"/api/products/{first['id']}/barcodes", json={"code": "222"})

    response = client.post("/api/products", json={"name": "Bread", "barcode": "222"})
    assert response.status_code == 409


def test_upload_image_sets_image_url_under_uploads(client):
    product = _product(client, "Milk")
    entry = _batch(client, product)

    response = client.post(
        f"/api/stock/{entry['id']}/photos",
        files={"file": ("photo.png", PNG_BYTES, "image/png")},
    )
    assert response.status_code == 201
    assert response.json()['url'].startswith('/api/batch-photos/')
    assert client.get(f"/api/products/{product['id']}").json()['image_url'] is None


def test_reupload_creates_independent_batch_photos_without_overwriting(client, tmp_path):
    product = _product(client, "Milk")
    entry = _batch(client, product)
    first = client.post(
        f"/api/stock/{entry['id']}/photos",
        files={"file": ("photo.png", PNG_BYTES, "image/png")},
    ).json()

    second = client.post(
        f"/api/stock/{entry['id']}/photos",
        files={"file": ("photo.png", PNG_BYTES, "image/png")},
    ).json()

    assert second['id'] != first['id']
    uploads = tmp_path / "uploads"
    assert (uploads / ('batch-'+first['id']+'.jpg')).exists()
    assert (uploads / ('batch-'+second['id']+'.jpg')).exists()
    assert client.get(first['url']).status_code == client.get(second['url']).status_code == 200


def test_upload_rejects_a_non_image_content_type(client):
    product = _product(client, "Milk")
    entry = _batch(client, product)
    response = client.post(
        f"/api/stock/{entry['id']}/photos",
        files={"file": ("notes.txt", b"not an image", "text/plain")},
    )
    assert response.status_code == 415


def test_upload_rejects_an_empty_file(client):
    product = _product(client, "Milk")
    entry = _batch(client, product)
    response = client.post(
        f"/api/stock/{entry['id']}/photos",
        files={"file": ("photo.png", b"", "image/png")},
    )
    assert response.status_code == 422


def test_upload_rejects_an_oversized_image(client):
    from app.routers.products import _MAX_IMAGE_BYTES

    product = _product(client, "Milk")
    entry = _batch(client, product)
    response = client.post(
        f"/api/stock/{entry['id']}/photos",
        files={"file": ("photo.png", b"x" * (_MAX_IMAGE_BYTES + 1), "image/png")},
    )
    assert response.status_code == 413


def test_upload_to_unknown_batch_is_404(client):
    response = client.post(
        "/api/stock/999999/photos", files={"file": ("photo.png", PNG_BYTES, "image/png")}
    )
    assert response.status_code == 404


def test_deleting_a_product_preserves_archived_batch_photos(client, tmp_path):
    product = _product(client, "Milk")
    entry = _batch(client, product)
    photo = client.post(
        f"/api/stock/{entry['id']}/photos",
        files={"file": ("photo.png", PNG_BYTES, "image/png")},
    ).json()

    assert client.post(f"/api/stock/{entry['id']}/consume", json={'amount': 1}).status_code == 200
    assert client.delete(f"/api/products/{product['id']}").status_code == 204

    assert (tmp_path / 'uploads' / ('batch-'+photo['id']+'.jpg')).exists()
    assert client.get(photo['url']).status_code == 200
