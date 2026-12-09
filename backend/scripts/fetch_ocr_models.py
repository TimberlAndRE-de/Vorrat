"""Build-only HTTPS download of immutable, checksum-pinned nonexecutable data."""
import hashlib
import json
from pathlib import Path
import sys
import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError('OCR model redirect rejected')


def main(manifest,destination):
    metadata=json.loads(Path(manifest).read_text())
    root=Path(destination);root.mkdir(parents=True,exist_ok=True)
    opener=urllib.request.build_opener(NoRedirect())
    for name,digest in metadata['files'].items():
        if name not in {'eng.traineddata','deu.traineddata','LICENSE'}:raise ValueError('Unexpected OCR data')
        url='https://raw.githubusercontent.com/'+metadata['repository']+'/'+metadata['commit']+'/'+name
        with opener.open(url,timeout=30) as response:
            if response.status!=200:raise ValueError('OCR model unavailable')
            data=response.read(8*1024*1024+1)
        if len(data)>8*1024*1024 or hashlib.sha256(data).hexdigest()!=digest:raise ValueError('OCR model digest/size mismatch')
        (root/name).write_bytes(data)


if __name__=='__main__':main(*sys.argv[1:])
