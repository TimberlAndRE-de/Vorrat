"""Synthetic original-release upgrade; fixed source pins, generated volumes only."""
import io,json,secrets,subprocess,sys,tempfile,zipfile
from pathlib import Path
from proxy_smoke_test import docker
ORIGINAL='3e8bc25b2da6484796f5962d46646abc909e1b30'
BASELINE='971d723280dd0f15515ed4c1a03e0c60b933fc0c'


def run(image):
    prefix='vorrat-upgrade-chain-'+secrets.token_hex(6);source=prefix+'-data';rollback=prefix+'-rollback';container=prefix+'-app'
    with tempfile.TemporaryDirectory(prefix='vorrat-source-') as name:
        temporary=Path(name).resolve();assert temporary.parent==Path(tempfile.gettempdir()).resolve()
        for label,revision in [('original',ORIGINAL),('baseline',BASELINE)]:
            target=temporary/label;target.mkdir()
            archive=subprocess.check_output(['git','archive','--format=zip',revision,'backend'])
            with zipfile.ZipFile(io.BytesIO(archive)) as files:
                for member in files.namelist():
                    if not (target/member).resolve().is_relative_to(target):raise RuntimeError('source archive escape')
                files.extractall(target)
        try:
            docker('volume','create',source);docker('volume','create',rollback)
            docker('run','--rm','--network','none','-v',source+':/data','--entrypoint','python',image,'-c',"from pathlib import Path; assert not list(Path('/data').iterdir()); Path('/data/.synthetic-upgrade-test').touch()")
            def phase(label,action,payload=None):
                return docker('run','--rm','-i','--network','none','-v',source+':/data','-v',str(temporary/label/'backend')+':/source:ro','-w','/source','-e','PYTHONPATH=/source','--entrypoint','python',image,'/app/scripts/upgrade_chain_fixture.py',action,stdin=payload)
            print(phase('original','original',json.dumps({'password':secrets.token_urlsafe(32)}).encode()).strip())
            manifest="import hashlib,json; from pathlib import Path; print(json.dumps({str(p.relative_to('/data')):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path('/data').rglob('*') if p.is_file()},sort_keys=True))"
            def offline(volume,code,*extra):return docker('run','--rm','--network','none','-v',volume+':/data',*extra,'--entrypoint','python',image,'-c',code)
            before=offline(source,manifest)
            offline(rollback,"import shutil; shutil.copytree('/source','/data',dirs_exist_ok=True,copy_function=shutil.copy2)",'-v',source+':/source:ro')
            assert offline(rollback,manifest)==before
            print(phase('baseline','intermediate').strip())
            docker('run','-d','--name',container,'--network','none','-e','AUTH_COOKIE_SECURE=false','-v',source+':/data',image)
            ready="""
import time,urllib.request
for _ in range(60):
 try:urllib.request.urlopen('http://localhost:8099/api/health',timeout=2);break
 except Exception:time.sleep(1)
else:raise RuntimeError('candidate startup failed')
"""
            docker('exec',container,'python','-c',ready)
            print(docker('exec',container,'python','/app/scripts/upgrade_chain_fixture.py','verify').strip())
            docker('stop','-t','30',container)
            assert json.loads(docker('inspect',container))[0]['State']['ExitCode']==0
            assert offline(rollback,manifest)==before
            print('PASS: untouched matching original-state rollback capture; fixture uses pinned historical schema/auth source with the verified candidate Python dependencies, not an old production binary acceptance test')
        finally:
            docker('rm','-f',container,check=False)
            docker('volume','rm',source,check=False);docker('volume','rm',rollback,check=False)

if __name__=='__main__':run(sys.argv[1])
