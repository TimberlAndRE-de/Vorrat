"""Actual built Flutter + backend browser regression, with disposable HTTPS data.

Only creates generated Docker resources; never accepts a production volume/path.
"""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import uuid

BROWSER_IMAGE='mcr.microsoft.com/playwright/python:v1.57.0-noble@sha256:3de745b23fc4b33fccbcb3f592ee52dd5c80ce79f19f839c825ce23364e403c1'


def main():
    image=sys.argv[1] if len(sys.argv)>1 else 'vorrat'
    root=Path(__file__).resolve().parents[2]
    output=root/'.verification'/'browser-v201'
    output.mkdir(parents=True,exist_ok=True)
    suffix='vorrat-browser-'+uuid.uuid4().hex[:12]
    api=suffix+'-api';network=suffix+'-net';data=suffix+'-data';certs=suffix+'-certs'
    password=secrets.token_urlsafe(28)
    environment=dict(os.environ,BROWSER_TEST_PASSWORD=password)
    def run(*args,**kwargs):return subprocess.run(['docker',*args],check=True,env=environment,**kwargs)
    try:
        run('network','create',network,stdout=subprocess.DEVNULL)
        run('volume','create',data,stdout=subprocess.DEVNULL)
        run('volume','create',certs,stdout=subprocess.DEVNULL)
        run('run','--rm','-v',certs+':/certs',BROWSER_IMAGE,'openssl','req','-x509','-newkey','rsa:2048','-nodes','-keyout','/certs/key.pem','-out','/certs/cert.pem','-days','2','-subj','/CN=browser','-addext','subjectAltName=DNS:browser',stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        run('run','-d','--name',api,'--network',network,'--network-alias','browser',
            '-e','TRUSTED_HOSTS=["browser","localhost"]','-e','PUBLIC_ORIGIN=https://browser:8099',
            '-e','VORRAT_SYNTHETIC_BROWSER_TEST=1','-e','BROWSER_TEST_PASSWORD',
            '-e','PYTHONPATH=/app','-e','PATH=/tmp/browser-bin:/app/.venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin',
            '-v',data+':/data','-v',certs+':/certs:ro','-v',str(output)+':/evidence',
            '--entrypoint','sh',image,'-c','alembic upgrade head && python -m scripts.browser_fixture && python -m uvicorn app.main:app --host 0.0.0.0 --port 8099 --ssl-keyfile /certs/key.pem --ssl-certfile /certs/cert.pem --no-proxy-headers',stdout=subprocess.DEVNULL)
        run('run','--rm','--network',network,'--ipc=host','-e','BROWSER_TEST_PASSWORD',
            '-v',str(root/'scripts'/'browser')+':/tests:ro','-v',str(output)+':/evidence',
            BROWSER_IMAGE,'sh','-c','pip install --disable-pip-version-check --root-user-action=ignore playwright==1.57.0 pyee==13.0.0 greenlet==3.2.4 >/dev/null && python /tests/regression.py')
    except BaseException:
        run('logs','--tail','100',api)
        raise
    finally:
        for args in [('rm','-f',api),('volume','rm',data,certs),('network','rm',network)]:
            subprocess.run(['docker',*args],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)


if __name__=='__main__':main()
