"""Validate wire paths/Host and derive scheme/client only from trusted peers.

Run outside CORS and authentication; Uvicorn proxy handling MUST be disabled.
Never trust X-Forwarded-Host, Forwarded or X-Real-IP as authority.
"""
import ipaddress
import re
from urllib.parse import quote, unquote_to_bytes, urlsplit

from starlette.responses import JSONResponse

from app.config import settings


def canonical_path(scope):
    path = scope["path"]
    raw = scope.get("raw_path", quote(path, safe="/:@-._~!$&'()*+,;=").encode())
    try:
        decoded = unquote_to_bytes(raw).decode("utf-8", errors="strict")
    except (UnicodeError, ValueError):
        return False
    return (
        decoded == path and raw == quote(path, safe="/:@-._~!$&'()*+,;=").encode()
        and "\\" not in path and "//" not in path
        and re.search(r"%[0-9a-fA-F]{2}", path) is None
        and not any(ord(c) < 32 or ord(c) == 127 for c in path)
        and not any(part in {".", ".."} for part in path.split("/"))
        and (path == "/" or not path.endswith("/"))
    )


class RequestSecurity:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "websocket":
            # There are no supported WebSocket APIs. Adding one must include
            # its own reviewed authentication policy, never a silent bypass.
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        error = None
        sensitive = {b"host", b"authorization", b"cookie", b"x-csrf-token", b"content-length", b"transfer-encoding"}
        seen = set()
        for key, _ in scope.get("headers", []):
            key = key.lower()
            if key in sensitive:
                if key in seen:
                    error = "ambiguous_headers"
                seen.add(key)
        if b"content-length" in seen and b"transfer-encoding" in seen:
            error = "ambiguous_headers"
        headers = scope.get("headers", [])
        hosts = [v.decode("latin1") for k, v in headers if k.lower() == b"host"]
        try:
            if len(hosts) != 1 or any(c in hosts[0] for c in "/\\@?#% \t\r\n"):
                raise ValueError()
            host = urlsplit("//" + hosts[0])
            _ = host.port  # Reject malformed/out-of-range ports.
            if not host.hostname or host.hostname.lower() not in settings.trusted_hosts:
                raise ValueError()
        except ValueError:
            error = "host_rejected"
        if not canonical_path(scope):
            error = "noncanonical_path"
        forwarded = {}
        try:
            for k, v in headers:
                key = k.decode("latin1").lower()
                if key == "forwarded" or key == "x-real-ip" or key.startswith("x-forwarded-"):
                    if key in forwarded:
                        raise ValueError()
                    forwarded[key] = v.decode("latin1")
            networks = [ipaddress.ip_network(n, strict=False) for n in settings.proxy_addresses]
            def trusted(address):
                ip = ipaddress.ip_address(address)
                ip = ip.ipv4_mapped if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped else ip
                return any(ip in network for network in networks)
            peer = scope.get("client")
            if forwarded:
                if not peer or not trusted(peer[0]):
                    raise ValueError()
                # Synology/nginx must overwrite these headers. For a known
                # proxy chain, walk right-to-left and stop at an untrusted hop.
                proto = forwarded.get("x-forwarded-proto")
                addresses = forwarded.get("x-forwarded-for", "").split(",")
                if proto not in {"http", "https"} or not addresses or len(addresses) > 16:
                    raise ValueError()
                addresses = [str(ipaddress.ip_address(a.strip())) for a in addresses]
                client = peer[0]
                for address in reversed(addresses):
                    if not trusted(client):
                        break
                    client = address
                scope = dict(scope, scheme=proto, client=(client, 0))
                # Unsupported forwarded authority headers are ignored even
                # from trusted proxies; Host is independently validated above.
        except ValueError:
            error = "forwarded_headers_rejected"
        if error:
            return await JSONResponse({"detail": error}, 400, headers={"Cache-Control": "private, no-store"})(scope, receive, send)
        await self.app(scope, receive, send)
