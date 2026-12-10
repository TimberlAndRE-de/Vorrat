"""Bounded decoding and immutable, private delivery of raster photos."""
import io
import os
import re
import stat
import threading
import warnings
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from PIL import Image, ImageOps, UnidentifiedImageError

from app.body_limits import MAX_IMAGE_BYTES
from app.config import settings

router = APIRouter()
FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp", "GIF": "image/gif"}
EXTENSIONS = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "gif": "image/gif"}
MAX_PIXELS = 16_000_000  # total decoded pixels, including animation frames
MAX_DIMENSION = 8192
MAX_FRAMES = 32
_decoders = threading.BoundedSemaphore(2)


def validate_image(content: bytes, declared_type: str) -> str:
    if not content:
        raise HTTPException(422, "Empty file")
    if len(content) > MAX_IMAGE_BYTES:
        raise HTTPException(413, "Image too large")
    try:
        with _decoders, warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(content), formats=list(FORMATS)) as image:
                mime = FORMATS[image.format]
                if mime != declared_type:
                    raise ValueError("MIME mismatch")
                image.verify()
            with Image.open(io.BytesIO(content), formats=list(FORMATS)) as image:
                pixels = 0
                for index in range(MAX_FRAMES + 1):
                    try:
                        image.seek(index)
                    except EOFError:
                        break
                    pixels += image.width * image.height
                    if index == MAX_FRAMES or pixels > MAX_PIXELS or max(image.size) > MAX_DIMENSION:
                        raise ValueError("Image dimensions/frames exceed limit")
                    image.load()
            return mime
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise HTTPException(415, "invalid_image") from error


@router.get("/uploads/{filename}")
@router.head("/uploads/{filename}", include_in_schema=False)
def image(filename: str, request: Request):
    if filename.startswith('batch-'):
        raise HTTPException(404, 'Image not found')
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}\.(?:jpg|jpeg|png|webp|gif)", filename) or ".." in filename:
        raise HTTPException(404, "Image not found")
    path = Path(settings.uploads_dir).resolve() / filename
    try:
        # Open once and validate/read that same descriptor. Never let a symlink
        # or a later file replacement turn FileResponse into an identity leak.
        if path.is_symlink():
            raise OSError("Symlink")
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_IMAGE_BYTES:
                raise OSError("Not a bounded regular image")
            content = stream.read(MAX_IMAGE_BYTES + 1)
    except OSError:
        raise HTTPException(404, "Image not found")
    mime = validate_image(content, EXTENSIONS[filename.rsplit(".", 1)[1]])
    if request.query_params.get('thumbnail') == '1':
        # Derived, bounded master thumbnail; never persists or uses batch media.
        with _decoders, Image.open(io.BytesIO(content)) as original:
            original.draft('RGB', (192,192))
            original.thumbnail((192,192))
            image = ImageOps.exif_transpose(original).convert('RGB')
            output = io.BytesIO()
            image.save(output, 'JPEG', quality=80)
            content = output.getvalue()
            mime = 'image/jpeg'

    return Response(content if request.method == "GET" else b"", media_type=mime, headers={
        "Content-Length": str(len(content)), "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
        "Content-Disposition": f'inline; filename="{filename}"',
    })
