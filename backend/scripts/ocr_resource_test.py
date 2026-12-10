"""Real local OCR acceptance on a generated label; no inventory or network."""
import io
import json
from pathlib import Path
import resource
import subprocess
import time

from PIL import Image,ImageDraw,ImageFont
from fastapi import HTTPException
from app.ocr import recognize,MODELS


def main():
    image=Image.new('RGB',(1000,220),'white')
    ImageDraw.Draw(image).text((30,70),'MHD 29.02.2028',fill='black',font=ImageFont.load_default(size=70))
    content=io.BytesIO();image.save(content,format='PNG')
    started=time.monotonic()
    result=recognize(content.getvalue(),'image/png')
    assert any(row['date']=='2028-02-29' and row['kind']=='best_before' for row in result['candidates']),result
    elapsed=time.monotonic()-started
    # Exercise the actual resource-bounded decoder, not a mocked engine response.
    oversized=io.BytesIO();Image.new('1',(5000,4000)).save(oversized,format='PNG')
    for invalid in (b'not an image',oversized.getvalue()):
        try:recognize(invalid,'image/png')
        except HTTPException as error:assert error.status_code==415
        else:raise AssertionError('Malformed/over-budget OCR input was accepted')
    print(json.dumps({'engine':subprocess.check_output(['tesseract','--version'],text=True).splitlines()[0],
        'seconds':round(elapsed,3),'worker_peak_kib':resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        'parent_peak_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        'models_bytes':sum(p.stat().st_size for p in Path(MODELS).glob('*.traineddata')),
        'cpu_seconds_limit':8,'wall_seconds_limit':12,'address_space_mib_limit':384,'concurrent_jobs':1}))


if __name__=='__main__':main()
