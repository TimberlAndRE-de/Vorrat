"""Offline, explicit reconciliation. Never a background media deletion job."""
import argparse
import hashlib
import os
import re
import sqlite3
import time
from pathlib import Path


def reconcile(root, quarantine=False):
    root = Path(root).resolve()
    uploads = root / 'uploads'
    if uploads.is_symlink() or not uploads.is_dir():
        raise RuntimeError('Unsafe uploads directory')
    with sqlite3.connect(root / 'vorrat.db', timeout=1) as db:
        db.execute('BEGIN IMMEDIATE')
        expected = set()
        for (reference,) in db.execute('SELECT reference FROM legacy_product_images UNION SELECT image_url FROM products WHERE image_url IS NOT NULL'):
            if reference.startswith('/uploads/') and '/' not in reference[len('/uploads/'):]:
                expected.add(reference[len('/uploads/'):])
        for identifier, digest in db.execute('SELECT id,sha256 FROM batch_photos'):
            if not re.fullmatch('[a-f0-9]{32}', identifier):
                raise RuntimeError('Invalid photo identifier')
            for suffix in ('', '-thumb'):
                name = 'batch-'+identifier+suffix+'.jpg'
                expected.add(name)
                path = uploads / name
                if path.is_symlink() or not path.is_file() or path.stat().st_size > 10 * 1024 * 1024:
                    raise RuntimeError('Missing/unsafe referenced photo')
                if not suffix and hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                    raise RuntimeError('Referenced photo digest mismatch')
        orphans = [p for p in uploads.iterdir() if re.fullmatch(r'batch-[a-f0-9]{32}(?:-thumb)?\.jpg', p.name)
                   and p.name not in expected and not p.is_symlink() and p.is_file()
                   and time.time() - p.stat().st_mtime >= 86400]
        if quarantine and orphans:
            target = uploads / 'orphan-quarantine'
            if target.is_symlink():
                raise RuntimeError('Unsafe quarantine directory')
            target.mkdir(mode=0o700, exist_ok=True)
            for path in orphans:
                destination = target / path.name
                if destination.exists() or destination.is_symlink():
                    raise RuntimeError('Quarantine collision; inspect manually')
                os.rename(path, destination)
        db.rollback()
        return len(orphans)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', default='/data')
    parser.add_argument('--quarantine', action='store_true')
    parser.add_argument('--confirm-container-stopped', action='store_true')
    args = parser.parse_args()
    if not args.confirm_container_stopped:
        parser.error('Stop the application and confirm with --confirm-container-stopped')
    print('Eligible unreferenced generated files:', reconcile(args.data, args.quarantine))


if __name__ == '__main__':
    main()
