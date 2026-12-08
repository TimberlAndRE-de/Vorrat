"""Validate rendered Compose JSON; no Docker socket or production access."""
import ipaddress
import json
import re
import sys


def check(config):
    service = config['services']['vorrat']
    assert 'build' not in service
    assert re.fullmatch(r'ghcr\.io/timberlandre-de/vorrat@sha256:[0-9a-f]{64}', service['image'])
    assert service['restart'] == 'no'
    assert service['volumes'][0]['target'] == '/data'
    assert len(service['volumes']) == 1
    volume = config['volumes'][service['volumes'][0]['source']]
    assert volume['external'] is True and volume['name']
    assert service['ports'][0]['target'] == 8099 and str(service['ports'][0]['published']) == '8099'
    assert service['ports'][0]['host_ip'] == '127.0.0.1'
    env = service['environment']
    assert env['AUTH_COOKIE_SECURE'] == 'true'
    assert env['DATABASE_URL'] == 'sqlite:////data/vorrat.db'
    assert env['AUTH_DATABASE_URL'] == 'sqlite:////data/auth.db'
    assert env['UPLOADS_DIR'] == '/data/uploads'
    hosts = json.loads(env['TRUSTED_HOSTS'])
    assert hosts and '*' not in ''.join(hosts) and env['PUBLIC_ORIGIN'] == 'https://' + hosts[0]
    for address in json.loads(env['TRUSTED_PROXY_IPS']):
        assert ipaddress.ip_network(address, strict=False).prefixlen > 0
    health = service['healthcheck']
    assert health['test'][:2] == ['CMD', 'python']
    assert '127.0.0.1:8099/api/health' in health['test'][-1]
    assert health['retries'] == 3


if __name__ == '__main__':
    check(json.load(open(sys.argv[1])))
    print('PASS: digest-pinned GHCR image, explicit external volume, secure proxy settings and healthcheck')
