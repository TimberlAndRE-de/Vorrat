"""Generated media files; DB ownership is authoritative, cleanup is offline."""
import hashlib
import io
import os
import re
import stat
import uuid
from pathlib import Path

from fastapi import HTTPException
from PIL import Image, ImageOps
from sqlalchemy import select

from app.config import settings
from app.media import validate_image
from app.models import BatchPhoto
from app.activity import record

MAX_PHOTOS = 12
MAX_BATCH_BYTES = 60 * 1024 * 1024


def path(identifier, thumbnail=False):
    if not re.fullmatch('[a-f0-9]{32}', identifier):
        raise HTTPException(404, 'photo_not_found')
    return Path(settings.uploads_dir).resolve() / ('batch-'+identifier+('-thumb' if thumbnail else '')+'.jpg')


def safe_read(file):
    try:
        fd = os.open(file, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0))
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(stream.fileno())
            if file.is_symlink() or not stat.S_ISREG(info.st_mode) or info.st_size > 10 * 1024 * 1024:
                raise OSError()
            return stream.read(10 * 1024 * 1024 + 1)
    except OSError:
        raise HTTPException(404, 'photo_not_found') from None


def encode(content, mime):
    validate_image(content, mime)
    with Image.open(io.BytesIO(content)) as original:
        # First actual frame; orientation is retained visually, EXIF/GPS stripped.
        full = ImageOps.exif_transpose(original).convert('RGB')
        width, height = full.size
        output = io.BytesIO()
        full.save(output, 'JPEG', quality=90)
        full.thumbnail((384, 384))
        thumb = io.BytesIO()
        full.save(thumb, 'JPEG', quality=80)
        return output.getvalue(), thumb.getvalue(), width, height


def create(db, entry, content, mime, caption='', purpose='general', source='upload'):
    originals = db.scalars(select(BatchPhoto).where(BatchPhoto.stock_id == entry.id)).all()
    if len(originals) >= MAX_PHOTOS:
        raise HTTPException(409, 'batch_photo_limit')
    full, thumb, width, height = encode(content, mime)
    if len(full) > 10 * 1024 * 1024 or sum(p.size for p in originals) + len(full) > MAX_BATCH_BYTES:
        raise HTTPException(413, 'batch_photo_limit')
    identifier = uuid.uuid4().hex
    written = []
    commit_started = False
    try:
        for thumbnail, data in [(False, full), (True, thumb)]:
            target = path(identifier, thumbnail)
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0), 0o600)
            written.append(target)
            with os.fdopen(fd, 'wb') as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
        if os.name == 'posix':
            directory = os.open(path(identifier).parent, os.O_RDONLY | os.O_DIRECTORY | getattr(os, 'O_NOFOLLOW', 0))
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        photo = BatchPhoto(id=identifier, stock_id=entry.id, product_name=entry.product.name,
            caption=caption, purpose=purpose, size=len(full), sha256=hashlib.sha256(full).hexdigest(), width=width, height=height)
        db.add(photo)
        record(db, 'photo_added', product=entry.product, batch_id=entry.id,
               after={'photo_id': identifier, 'purpose': purpose, 'source': source})
        commit_started = True
        db.commit()
        return photo
    except BaseException:
        db.rollback()
        # A commit failure can have an uncertain outcome. Preserve its files
        # for offline DB-aware reconciliation rather than risk deleting a
        # referenced original after a lost commit acknowledgement.
        if not commit_started:
            for target in written:
                target.unlink(missing_ok=True)
        raise


def detach(db, entry, log=None):
    for photo in db.scalars(select(BatchPhoto).where(BatchPhoto.stock_id == entry.id)):
        photo.stock_id = None
        photo.consumption_log_id = log.id if log is not None else None


def restore(db, log, entry):
    for photo in db.scalars(select(BatchPhoto).where(BatchPhoto.consumption_log_id == log.id)):
        photo.stock_id = entry.id
        photo.consumption_log_id = None
