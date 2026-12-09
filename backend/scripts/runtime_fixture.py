"""Seed/snapshot an isolated v1.2.0 migration fixture, never a live database.

Run with the baseline source and dependencies after `alembic upgrade head`:
    python -m scripts.runtime_fixture seed /data
After starting the candidate against that volume, compare with:
    python -m scripts.runtime_fixture check /data
The seed operation refuses a populated database. Snapshots cover every table
and upload byte, including settings, alternate barcodes and consumption undo.
"""
from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
import sys
from pathlib import Path


def snapshot(root: Path) -> dict:
    with sqlite3.connect(f"file:{(root / 'vorrat.db').as_posix()}?mode=ro", uri=True) as db:
        tables = [row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        )]
        rows = {
            table: sorted(db.execute('SELECT * FROM "' + table.replace('"', '""') + '"').fetchall(), key=repr)
            for table in tables
        }
    uploads = {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted((root / "uploads").rglob("*")) if path.is_file()
    }
    return {"tables": rows, "uploads": uploads}


def seed(root: Path) -> None:
    # Import from the source under test, allowing the same fixture generator
    # to run with the baseline v1.2.0 application and the candidate image.
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session
    from app.models import (
        AppSettings, Category, ConsumptionLog, Location, Product,
        ProductBarcode, ShoppingListItem, StockEntry,
    )

    if not (root / "vorrat.db").is_file() or (root / "fixture.json").exists():
        raise RuntimeError("requires a freshly migrated disposable database")
    engine = create_engine(f"sqlite:///{root / 'vorrat.db'}")
    with Session(engine) as db:
        if db.query(Product).count() or db.query(Location).count() or db.query(Category).count():
            raise RuntimeError("refusing to seed a populated database")
        category = Category(name="Fixture pantry")
        location = Location(name="Fixture cupboard")
        db.add_all([category, location])
        db.flush()
        product = Product(name="Fixture rice", barcode="4006381333931",
                          category_id=category.id, default_location_id=location.id,
                          image_url="/uploads/fixture.png", quantity_unit="kg")
        db.add(product)
        db.flush()
        db.add_all([
            ProductBarcode(product_id=product.id, code="5901234123457"),
            StockEntry(product_id=product.id, location_id=location.id, amount=2.5, price=3.25),
            ShoppingListItem(product_id=product.id, amount=1.5, unit="kg"),
            ShoppingListItem(name="Fixture candles", category_id=category.id, amount=2),
            ConsumptionLog(product_id=product.id, amount=0.5, reason="used", quantity_unit="kg", price=3.25),
        ])
        settings = db.get(AppSettings, 1)
        if settings is None:
            settings = AppSettings(id=1)
            db.add(settings)
        settings.currency = "GBP"
        settings.expiring_soon_days = 7
        if hasattr(settings, 'notifications_enabled'):
            settings.notifications_enabled = True
            product.low_stock_threshold = 4
        db.commit()
    engine.dispose()
    (root / "uploads").mkdir(exist_ok=True)
    (root / "uploads/fixture.png").write_bytes(base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAEUlEQVR4nGP4z8AARwgWXg4ArpMP8aaUSCMAAAAASUVORK5CYII="
    ))
    (root / "fixture.json").write_text(json.dumps(snapshot(root), sort_keys=True))


if __name__ == "__main__":
    action, directory = sys.argv[1:]
    root = Path(directory).resolve()
    if action == "seed":
        seed(root)
    elif action == "check":
        expected = json.loads((root / "fixture.json").read_text())
        actual = json.loads(json.dumps(snapshot(root)))
        if actual != expected:
            raise SystemExit("FAIL: database rows or upload bytes changed")
        print(f"OK: all {len(actual['tables'])} tables and {len(actual['uploads'])} uploads preserved")
    else:
        raise SystemExit("usage: runtime_fixture.py seed|check DISPOSABLE_DATA_DIRECTORY")
