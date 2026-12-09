"""Bounded, digest-verified HTTPS blob reads. Never propagate redirect credentials."""
import concurrent.futures
import hashlib
import http.client
import io
import ipaddress
import re
import socket
import ssl
import time
from urllib.parse import urljoin, urlsplit

MAX_METADATA = 2 * 1024 * 1024
MAX_LAYER = 256 * 1024 * 1024
DNS = concurrent.futures.ThreadPoolExecutor(max_workers=2)


class DownloadError(ValueError):
    """Fixed safe categories only: no URL, headers or underlying exception text."""
    def __init__(self, code, *, status=None, hop=None):
        self.code, self.status, self.hop = code, status, hop
        details = [code]
        if status is not None:
            details.append(f'HTTP {status}')
        if hop is not None:
            details.append(f'hop {hop}')
        super().__init__('Download failed validation: ' + '; '.join(details))


def safe_url(url):
    if len(url) > 16384 or any(ord(c) < 33 or ord(c) == 127 for c in url) or '\\' in url:
        raise DownloadError('url_validation')
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError:
        raise DownloadError('url_validation') from None
    if parsed.scheme != 'https' or parsed.username is not None or parsed.password is not None or parsed.fragment or port not in (None, 443):
        raise DownloadError('url_validation')
    host = parsed.hostname or ''
    if not re.fullmatch(r'[a-zA-Z0-9](?:[a-zA-Z0-9.-]*[a-zA-Z0-9])?', host) or '.' not in host or host.endswith(('.local', '.localhost')):
        raise DownloadError('url_validation')
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise DownloadError('url_validation')
    return parsed


def public_addresses(host):
    future = DNS.submit(socket.getaddrinfo, host, 443, type=socket.SOCK_STREAM)
    try:
        results = future.result(timeout=10)
    finally:
        future.cancel()
    addresses = {ipaddress.ip_address(item[4][0]) for item in results}
    if not addresses or len(addresses) > 16 or any(not ip.is_global or ip.is_multicast
            or getattr(ip, 'ipv4_mapped', None) or getattr(ip, 'sixtofour', None)
            or getattr(ip, 'teredo', None) for ip in addresses):
        raise DownloadError('dns_validation')
    return sorted(map(str, addresses), key=lambda address: (ipaddress.ip_address(address).version, address))


def open_https(url, headers, timeout, context):
    parsed = safe_url(url)
    addresses = public_addresses(parsed.hostname)
    # Pin the checked IP, but retain the original DNS Host and TLS SNI/name check.
    connection = http.client.HTTPSConnection(parsed.hostname, 443, timeout=timeout, context=context)
    connection._create_connection = lambda address, wait, source: socket.create_connection((addresses[0], 443), wait, source)
    try:
        connection.request('GET', parsed.path + ('?' + parsed.query if parsed.query else ''), headers=headers)
        return connection, connection.getresponse()
    except Exception:
        connection.close()
        raise


def download_blob(url, digest, *, authorization=None, sink=None, limit=MAX_METADATA, context=None, github_artifact=False):
    """Only the initial URL receives Authorization. Every redirected request is clean.

    HTTP errors/URLs are deliberately sanitized, including signed storage queries.
    Optional CA context/sink support isolated real-TLS tests and streamed layers.
    """
    if not re.fullmatch(r'sha256:[a-f0-9]{64}', digest) or not 0 < limit <= MAX_LAYER:
        raise ValueError('Invalid blob descriptor')
    context = context or ssl.create_default_context()
    if not context.check_hostname or context.verify_mode != ssl.CERT_REQUIRED:
        raise ValueError('TLS verification is required')
    target = sink if sink is not None else io.BytesIO()
    if github_artifact:
        parsed = safe_url(url)
        if parsed.hostname != 'api.github.com' or parsed.query or not re.fullmatch(
                r'/repos/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/actions/artifacts/[1-9][0-9]*/zip', parsed.path):
            raise DownloadError('artifact_endpoint')
    seen, deadline, hasher, size = set(), time.monotonic() + 90, hashlib.sha256(), 0
    try:
        for hop in range(6):
            safe_url(url)
            if url in seen or time.monotonic() >= deadline:
                raise DownloadError('redirect_loop' if url in seen else 'timeout')
            seen.add(url)
            headers = {'Accept': 'application/octet-stream', 'Accept-Encoding': 'identity'}
            if hop == 0 and github_artifact:
                # Actions ZIP is a REST redirect endpoint, not a release asset or
                # OCI blob. Its API requires a User-Agent and JSON negotiation.
                headers.update({'Accept': 'application/vnd.github+json',
                                'User-Agent': 'Vorrat-release-recovery/1.3.0'})
            if hop == 0 and authorization:
                headers['Authorization'] = authorization
            connection, response = open_https(url, headers, min(30, deadline - time.monotonic()), context)
            try:
                if response.status in (301, 302, 303, 307, 308):
                    location = response.getheader('Location')
                    if not location or hop == 5:
                        raise DownloadError('redirect_limit' if hop == 5 else 'redirect_location')
                    url = urljoin(url, location)
                    continue
                if response.status != 200:
                    raise DownloadError('http_status', status=response.status)
                if response.getheader('Content-Encoding', 'identity').lower() != 'identity':
                    raise DownloadError('content_encoding')
                length = response.getheader('Content-Length')
                if length is not None and (not length.isdecimal() or int(length) > limit):
                    raise DownloadError('content_length')
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise DownloadError('timeout')
                    if connection.sock:
                        connection.sock.settimeout(min(30, remaining))
                    chunk = response.read(min(65536, limit - size + 1))
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > limit:
                        raise DownloadError('size_limit')
                    hasher.update(chunk)
                    target.write(chunk)
                if length is not None and size != int(length):
                    raise DownloadError('truncated')
                if 'sha256:' + hasher.hexdigest() != digest:
                    raise DownloadError('sha256')
                return target.getvalue() if sink is None else size
            finally:
                response.close()
                connection.close()
        raise DownloadError('redirect_limit')
    except DownloadError as error:
        raise DownloadError(error.code, status=error.status, hop=hop) from None
    except ssl.SSLError:
        raise DownloadError('tls', hop=hop) from None
    except socket.gaierror:
        raise DownloadError('dns', hop=hop) from None
    except TimeoutError:
        raise DownloadError('timeout', hop=hop) from None
    except http.client.IncompleteRead:
        raise DownloadError('truncated', hop=hop) from None
    except Exception:
        # Never include/chains exceptions containing a signed URL or credentials.
        raise DownloadError('transport', hop=hop) from None
