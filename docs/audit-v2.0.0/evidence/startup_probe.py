"""Disposable localhost-only cold startup/idle sample; never production data."""
import json
from pathlib import Path
import secrets
import subprocess
import sys
import time
import httpx

sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'backend/scripts'))
from proxy_smoke_test import docker

name='vorrat-audit-startup-'+secrets.token_hex(6)
volume=name+'-data'
image=json.loads(docker('image','inspect','vorrat'))[0]
assert image['Config']['Labels']['org.opencontainers.image.revision']=='971d723280dd0f15515ed4c1a03e0c60b933fc0c'
try:
    docker('volume','create',volume)
    started=time.perf_counter()
    docker('run','-d','--name',name,'-v',volume+':/data','-p','127.0.0.1::8099','vorrat')
    port=json.loads(docker('inspect',name))[0]['NetworkSettings']['Ports']['8099/tcp'][0]['HostPort']
    with httpx.Client(trust_env=False,timeout=1) as client:
        for _ in range(300):
            try:
                if client.get('http://127.0.0.1:'+port+'/api/health').status_code==200:break
            except httpx.HTTPError:pass
            time.sleep(.1)
        else:raise RuntimeError('No readiness')
    ready=time.perf_counter()-started
    time.sleep(2)
    stats=json.loads(docker('stats','--no-stream','--format','{{json .}}',name))
    time.sleep(10)
    settled=json.loads(docker('stats','--no-stream','--format','{{json .}}',name))
    result={'cold_docker_run_to_http_ready_seconds':round(ready,3),'poll_interval_seconds':0.1,
        'sample_after_ready_seconds':2,'container_memory_docker_stats':stats['MemUsage'],
        'cpu_docker_stats':stats['CPUPerc'],
        'later_idle_sample':{'additional_wait_seconds':10,'memory':settled['MemUsage'],'cpu':settled['CPUPerc']},
        'data':'fresh synthetic volume; health only',
        'not_physical_synology':True}
    Path(__file__).with_name('startup.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))
finally:
    docker('rm','-f',name,check=False)
    docker('volume','rm',volume,check=False)
