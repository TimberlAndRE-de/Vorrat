"""Bounded subprocess OCR. No inventory writer lock is held during work."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading

from fastapi import HTTPException
from app.date_candidates import parse_dates

_slots=threading.BoundedSemaphore(1)
MODELS='/app/ocr-data'
TIMEOUT=12


def recognize(content,mime):
    if len(content)>10*1024*1024: raise HTTPException(413,'Image too large')
    if not content: raise HTTPException(422,'Empty file')
    if mime not in {'image/png','image/jpeg','image/webp','image/gif'}: raise HTTPException(415,'invalid_image')
    engine=shutil.which('tesseract')
    if not engine or os.name!='posix':raise HTTPException(503,'ocr_unavailable')
    if not _slots.acquire(blocking=False):raise HTTPException(429,'ocr_busy',headers={'Retry-After':'2'})
    lock=None
    try:
        import fcntl
        lock=os.open('/tmp/vorrat-ocr.lock',os.O_CREAT|os.O_RDWR|getattr(os,'O_NOFOLLOW',0),0o600)
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise HTTPException(429,'ocr_busy',headers={'Retry-After':'2'}) from None
        with tempfile.TemporaryDirectory(prefix='vorrat-ocr-') as directory:
            source=Path(directory)/'input';source.write_bytes(content)
            output=Path(directory)/'result'
            process=subprocess.Popen([sys.executable,'-m','app.ocr_worker',str(source),mime,str(output),engine,MODELS],
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True,
                env={'PATH':os.environ.get('PATH',''),'OMP_THREAD_LIMIT':'1','HOME':directory,'LC_ALL':'C.UTF-8'})
            try:result=process.wait(timeout=TIMEOUT)
            except subprocess.TimeoutExpired:
                process.kill();process.wait();raise HTTPException(408,'ocr_timeout') from None
            if result==22:raise HTTPException(415,'invalid_image')
            if result!=0:raise HTTPException(503,'ocr_failed')
            with output.with_suffix('.txt').open('rb') as stream:text=stream.read(16384).decode('utf-8',errors='replace')
            return {'candidates':parse_dates(text),'source':'ocr','engine':'tesseract-local','requires_confirmation':True}
    except OSError:
        raise HTTPException(503,'ocr_unavailable') from None
    finally:
        if lock is not None:os.close(lock)
        _slots.release()
