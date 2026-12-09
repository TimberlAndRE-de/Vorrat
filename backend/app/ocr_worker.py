"""Linux-only resource-limited worker; no network clients or persistence."""
import os
import sys


def main():
    import resource
    resource.setrlimit(resource.RLIMIT_AS,(384*1024*1024,)*2)
    resource.setrlimit(resource.RLIMIT_CPU,(8,8))
    resource.setrlimit(resource.RLIMIT_FSIZE,(1024*1024,)*2)
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    resource.setrlimit(resource.RLIMIT_NOFILE,(64,64))
    from app.media import validate_image
    from PIL import Image,ImageOps
    from pathlib import Path
    source, mime, output, engine, models = sys.argv[1:]
    try:
        validate_image(Path(source).read_bytes(),mime)
        with Image.open(source) as image:
            image=ImageOps.exif_transpose(image).convert('L')
            image.thumbnail((2200,2200))
            ImageOps.autocontrast(image).save(source+'.png')
    except Exception:
        raise SystemExit(22)
    os.execv(engine,[engine,source+'.png',output,'--tessdata-dir',models,'-l','deu+eng','--oem','1','--psm','11'])


if __name__=='__main__':main()
