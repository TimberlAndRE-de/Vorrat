"""Exercise the production image through an isolated real HTTPS reverse proxy.

Run: uv run python scripts/proxy_smoke_test.py IMAGE
Creates only uniquely named test containers/network/volume and removes them.
No credentials are arguments, logs, repository files or persistent host settings.
"""
import ipaddress
import json
import secrets
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx


def docker(*args, stdin=None, check=True):
    result = subprocess.run(["docker", *args], input=stdin, capture_output=True)
    if check and result.returncode:
        # Docker diagnostics contain no request bodies or generated credentials.
        raise RuntimeError(result.stderr.decode(errors="replace"))
    return result.stdout.decode().strip()


def main(image):
    tag = "vorrat-proxy-test-" + secrets.token_hex(6)
    network, application, proxy, volume = tag, tag + "-app", tag + "-proxy", tag + "-data"
    with tempfile.TemporaryDirectory(prefix=tag) as directory:
        root = Path(directory)
        try:
            docker("network", "create", network)
            details = json.loads(docker("network", "inspect", network))[0]
            subnet = ipaddress.ip_network(details["IPAM"]["Config"][0]["Subnet"])
            proxy_ip = str(subnet.network_address + 10)
            mount = f"type=bind,source={root.resolve()},target=/tls"
            docker("run", "--rm", "--mount", mount, "alpine:3.23", "sh", "-c",
                   "apk add --no-cache openssl >/dev/null && openssl req -x509 -newkey rsa:2048 -nodes -days 1 -keyout /tls/key.pem -out /tls/cert.pem -subj /CN=localhost -addext subjectAltName=DNS:localhost >/dev/null 2>&1")
            (root / "proxy.conf").write_text(f"""events {{}}
http {{
  access_log off;
  server {{
    listen 443 ssl;
    ssl_certificate /tls/cert.pem;
    ssl_certificate_key /tls/key.pem;
    client_max_body_size 501m;
    resolver 127.0.0.11 valid=1s;
    location / {{
      set $upstream http://{application}:8099;
      proxy_pass $upstream;
      proxy_set_header Host $http_host;
      proxy_set_header X-Forwarded-Proto https;
      proxy_set_header X-Forwarded-For $remote_addr;
    }}
  }}
}}
""", encoding="utf-8")
            docker("run", "-d", "--name", proxy, "--network", network, "--ip", proxy_ip,
                   "-p", "127.0.0.1::443", "--mount", mount + ",readonly", "nginx:stable-alpine@sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3",
                   "nginx", "-c", "/tls/proxy.conf", "-g", "daemon off;")
            port = json.loads(docker("inspect", proxy))[0]["NetworkSettings"]["Ports"]["443/tcp"][0]["HostPort"]
            base = f"https://localhost:{port}"
            docker("run", "-d", "--name", application, "--network", network, "-v", volume + ":/data",
                   "-e", 'TRUSTED_HOSTS=["localhost"]', "-e", f'TRUSTED_PROXY_IPS=["{proxy_ip}/32"]',
                   "-e", "PUBLIC_ORIGIN=" + base, image)
            context = ssl.create_default_context(cafile=str(root / "cert.pem"))
            with httpx.Client(base_url=base, verify=context, trust_env=False, timeout=10) as client:
                for _ in range(60):
                    try:
                        if client.get("/api/health").status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(1)
                else:
                    raise RuntimeError("HTTPS proxy/image did not become ready")
                assert client.get("/api/products").status_code == 401
                password = secrets.token_urlsafe(32)
                docker("exec", "-i", application, "python", "-m", "app.auth_admin", "bootstrap",
                       stdin=f"proxy-admin\n{password}\n{password}\n".encode())
                credentials = {"username": "proxy-admin", "password": password}
                response = client.post("/api/auth/login", json=credentials, headers={
                    "Origin": base, "X-Forwarded-For": "8.8.8.8", "X-Forwarded-Proto": "http"})
                assert response.status_code == 200, "Forwarded HTTPS login failed"
                cookie = response.headers["set-cookie"]
                assert "__Host-vorrat_session=" in cookie and "HttpOnly" in cookie and "Secure" in cookie and "SameSite=strict" in cookie
                csrf = response.json()["csrf_token"]
                assert 2591940 <= int(cookie.split("Max-Age=")[1].split(";")[0]) <= 2592000
                assert "expires=" in cookie.lower()
                assert "set-cookie" not in client.get("/api/auth/session").headers
                activity = client.get('/api/activity')
                assert activity.status_code == 200 and 'no-store' in activity.headers['cache-control']
                assert 'set-cookie' not in activity.headers
                assert client.patch('/api/auth/preferences', json={'language': 'de'}).status_code == 403
                assert client.patch('/api/auth/preferences', json={'language': 'de'},
                                    headers={'Origin': base, 'X-CSRF-Token': csrf}).status_code == 200
                assert client.post("/api/auth/activity").status_code == 403
                docker("exec", application, "python", "-c",
                       "from app import auth; from sqlalchemy import update; db=auth.AuthSession(); db.execute(update(auth.Session).values(last_seen=auth.Session.last_seen-120)); db.commit(); db.close()")
                renewed = client.post("/api/auth/activity", headers={"Origin": base, "X-CSRF-Token": csrf})
                assert renewed.status_code == 204 and "Max-Age=2592000" in renewed.headers["set-cookie"]
                assert "Secure" in renewed.headers["set-cookie"] and "HttpOnly" in renewed.headers["set-cookie"]
                assert client.get("/api/products").status_code == 200
                assert client.post("/api/products", json={"name": "blocked"}).status_code == 403
                assert client.post("/api/products", json={"name": "blocked"}, headers={"Origin": "https://evil.invalid", "X-CSRF-Token": csrf}).status_code == 403
                assert client.get("/api/products", headers={"Host": "evil.invalid"}).status_code == 400
                import base64
                product = client.post('/api/products', json={'name':'TLS photo fixture'}, headers={'Origin':base,'X-CSRF-Token':csrf}).json()
                batch = client.post('/api/stock', json={'product_id':product['id'],'product_uuid':product['product_uuid'],'product_revision':product['revision'],'amount':1}, headers={'Origin':base,'X-CSRF-Token':csrf}).json()
                png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAQAAAAECAIAAAAmkwkpAAAAEUlEQVR4nGP4z8AARwgWXg4ArpMP8aaUSCMAAAAASUVORK5CYII=')
                uploaded = client.post('/api/stock/'+str(batch['id'])+'/photos', files={'file':('fixture.png',png,'image/png')}, headers={'Origin':base,'X-CSRF-Token':csrf,'X-Vorrat-Batch':batch['batch_uuid']})
                assert uploaded.status_code == 201
                photo = uploaded.json()
                guarded={'Origin':base,'X-CSRF-Token':csrf,'X-Vorrat-Batch':batch['batch_uuid']}
                assert client.post(f"/api/stock/{batch['id']}/photos/{photo['id']}/ocr").status_code == 403
                recognized=client.post(f"/api/stock/{batch['id']}/photos/{photo['id']}/ocr",headers=guarded,timeout=20)
                assert recognized.status_code == 200 and recognized.json()['requires_confirmation'] is True
                assert client.patch('/api/settings',json={'notifications_enabled':True},headers=guarded).status_code == 200
                assert client.patch('/api/auth/notification-preferences',json={'enabled':True},headers=guarded).status_code == 200
                assert client.patch(f"/api/products/{product['id']}",json={'low_stock_threshold':2},headers=guarded|{'X-Vorrat-Objects':json.dumps({'product:'+str(product['id']):[product['product_uuid'],product['revision']]})}).status_code == 200
                events=client.get('/api/notification-events')
                assert events.status_code == 200 and len(events.json()['items']) == 1
                assert 'set-cookie' not in events.headers
                original_event=events.json()['items'][0]['event_id']
                assert client.post('/api/notification-events/'+original_event+'/ack',headers=guarded).status_code == 204
                # Replenish and deplete entirely between real HTTPS feed pulls.
                for amount in (3,1):
                    batch=next(row for row in client.get('/api/stock').json() if row['id']==batch['id'])
                    guarded['X-Vorrat-Objects']=json.dumps({'stock:'+str(batch['id']):[batch['batch_uuid'],batch['revision']]})
                    assert client.patch(f"/api/stock/{batch['id']}",json={'amount':amount},headers=guarded).status_code == 200
                rearmed=client.get('/api/notification-events').json()['items']
                assert len(rearmed) == 1 and rearmed[0]['event_id'] != original_event
                for _ in range(2):
                    assert client.post('/api/notification-events/'+original_event+'/ack',headers=guarded).status_code == 204
                    assert client.get('/api/notification-events').json()['items'] == rearmed
                for _ in range(2):
                    assert client.post('/api/notification-events/'+rearmed[0]['event_id']+'/ack',headers=guarded).status_code == 204
                batch=next(row for row in client.get('/api/stock').json() if row['id']==batch['id'])
                guarded['X-Vorrat-Objects']=json.dumps({'stock:'+str(batch['id']):[batch['batch_uuid'],batch['revision']]})
                assert client.post(f"/api/stock/{batch['id']}/consume",json={'amount':0.25},headers=guarded).status_code == 200
                assert client.get('/api/notification-events').json()['items'] == []
                assert client.get(photo['url']).status_code == client.get(photo['thumbnail_url']).status_code == 200
                created = client.post("/api/auth/tokens", json={"name": "n8n TLS fixture", "scopes": ["expiry:read"],
                    "expires_at": int(time.time()) + 3600}, headers={"Origin": base, "X-CSRF-Token": csrf})
                assert created.status_code == 201
                token = created.json()
                with httpx.Client(base_url=base, verify=context, trust_env=False) as integration:
                    headers = {"Authorization": "Bearer " + token["secret"]}
                    assert integration.get("/api/expiry", headers=headers).status_code == 200
                    assert integration.post("/api/auth/activity", headers=headers).status_code == 403
                    assert integration.get(photo['url'], headers=headers).status_code == 403
                    assert integration.get(photo['thumbnail_url'], headers=headers).status_code == 403
                    for path in ("/api/products", "/api/backup", "/api/auth/users", "/uploads/fixture.png",
                                 '/api/activity', '/api/activity/actors', '/api/activity/products', '/api/auth/preferences',
                                 '/api/notification-events','/api/notification-summary','/api/auth/notification-preferences'):
                        assert integration.get(path, headers=headers).status_code == 403
                    assert client.delete(f"/api/auth/tokens/{token['id']}", headers={"X-CSRF-Token": csrf, "Origin": base}).status_code == 204
                    assert integration.get("/api/expiry", headers=headers).status_code == 401
                # The proxy overwrote the attacker's source header: the spoofed
                # address must never acquire a login budget in the identity DB.
                docker("exec", application, "python", "-c",
                       "from app import auth; db=auth.AuthSession(); assert db.get(auth.LoginBucket, auth.digest('ip:8.8.8.8')) is None; db.close()")
                assert client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf, "Origin": base}).status_code == 204
                assert client.get("/api/products").status_code == 401
            print("PASS: real TLS proxy, secure cookies, authoritative client IP, Host/Origin/CSRF, token scopes and revocation")
        finally:
            docker("rm", "-f", application, proxy, check=False)
            docker("volume", "rm", volume, check=False)
            docker("network", "rm", network, check=False)


if __name__ == "__main__":
    main(sys.argv[1])
