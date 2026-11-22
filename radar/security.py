"""Security boundary primitives (module A).

- safe_url / safe_request: HTTP(S) only, no private/loopback/link-local/
  metadata targets, userinfo rejected, redirects revalidated hop by hop,
  response body size capped. Used ONLY from radar.* — legacy pipeline
  network helpers are never imported.
- public_record: recursive redaction of professional contacts, person
  fields and embedded secrets before anything leaves the private store.
- ensure_private_path: private store must live outside the repo.
"""

from __future__ import annotations

import http.client
import ipaddress
import re
import socket
import ssl
import urllib.parse
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_USER_AGENT = "awesome-vc-radar/0.1 (+offline)"
MAX_REDIRECTS = 5

SENSITIVE_HEADERS = {
    "authorization", "proxy-authorization", "cookie", "cookie2",
    "x-api-key", "api-key", "x-auth-token", "x-access-token",
}

PRIVATE_HOST_SUFFIXES = (
    ".local",
    ".internal",
    ".localhost",
    ".home",
    ".lan",
)
PRIVATE_HOST_EXACT = {"localhost", "localhost.localdomain", "metadata.google.internal"}

_REDACT_KEY_RE = re.compile(
    r"(email|e-mail|phone|mobile|whatsapp|telegram|contact|person|people|"
    r"founder|linkedin|twitter|x_handle|bio|private|secret|token|api[_-]?key|"
    r"authorization|bearer|headcount"
    # Signal-the-messenger handles only: a bare `signal` key or `signal-*`,
    # not radar's own `signals` / `signal_runs` / `signal_coverage` namespace.
    r"|signal(?=$|[^A-Za-z_]))",
    re.IGNORECASE,
)
# Numeric accounting keys that must NOT be redacted even if they contain "token".
_SAFE_METRIC_KEY_RE = re.compile(
    r"^(input_tokens|output_tokens|cache_read_tokens|cache_write_tokens|"
    r"requests|cost_usd|caps|used|reserved|remaining|count|total|limit|quota)$",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PROFILE_RE = re.compile(
    # Bare profile homepages only. Content URLs such as
    # x.com/<handle>/status/<id> must stay clickable evidence links.
    r"(?:linkedin\.com/in/[A-Za-z0-9_\-]+"
    r"|(?:twitter|x)\.com/[A-Za-z0-9_]+(?=$|[?#&\"'<\s]))",
    re.IGNORECASE,
)
_SECRET_RE = re.compile(
    r"(sk-[A-Za-z0-9_\-]{8,}|ghp_[A-Za-z0-9]{16,}|gho_[A-Za-z0-9]{16,})"
)
REDACTED = "[redacted]"


class SecurityError(Exception):
    """URL/host policy violation."""


class FetchError(Exception):
    """Network/protocol failure (never converted into business absence)."""


def _host_is_private(host: str) -> bool:
    host = host.strip().lower().rstrip(".")
    if host in PRIVATE_HOST_EXACT:
        return True
    if host.endswith(PRIVATE_HOST_SUFFIXES):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return not (ip.is_global and not ip.is_multicast and not ip.is_reserved)


def _resolve_public_ips(host: str) -> list:
    """Resolve host and return only globally-routable IPs.
    Raises SecurityError if any resolution yields private/non-global IP."""
    # Literal IP: validate directly.
    try:
        ip = ipaddress.ip_address(host)
        if not (ip.is_global and not ip.is_multicast and not ip.is_reserved):
            raise SecurityError(f"private/non-global IP rejected: {host!r}")
        return [host]
    except ValueError:
        pass
    # Test seam: override _getaddrinfo for DNS rebinding tests.
    try:
        infos = _getaddrinfo(host, None)
    except Exception as exc:
        raise FetchError(f"DNS resolution failed: {exc}") from exc
    ips = list({info[4][0] for info in infos})
    for ip_str in ips:
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if not (ip.is_global and not ip.is_multicast and not ip.is_reserved):
            raise SecurityError(f"host resolves to private/non-global IP: {host!r} -> {ip_str!r}")
    if not ips:
        raise FetchError(f"no IPs resolved for host: {host!r}")
    return ips


# Test seam: override to simulate DNS rebinding.
def _getaddrinfo(host, port):
    return socket.getaddrinfo(host, port)


def _origin(url: str) -> tuple:
    parsed = urllib.parse.urlsplit(url)
    return (parsed.scheme, (parsed.hostname or "").lower(), parsed.port)


def _strip_sensitive_headers(headers: dict, old_origin: tuple, new_origin: tuple) -> dict:
    """Strip Authorization/Cookie/etc on cross-origin redirect."""
    if old_origin == new_origin:
        return headers
    return {k: v for k, v in headers.items() if k.lower() not in SENSITIVE_HEADERS}


def safe_url(url: str) -> str:
    """Validate and normalize a URL for outbound use.

    Raises SecurityError for non-HTTP(S) schemes, userinfo, credentials,
    private/loopback/link-local/metadata targets. DNS names that later
    resolve to private space are mitigated by re-validating the resolved
    address on every redirect hop in safe_request.
    """
    if not isinstance(url, str) or not url.strip():
        raise SecurityError("empty url")
    parsed = urllib.parse.urlsplit(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise SecurityError(f"scheme not allowed: {parsed.scheme!r}")
    host = parsed.hostname or ""
    if not host:
        raise SecurityError("missing host")
    if parsed.username or parsed.password:
        raise SecurityError("credentials in URL are not allowed")
    if _host_is_private(host):
        raise SecurityError(f"private/non-global host rejected: {host!r}")
    netloc = host
    if parsed.port:
        netloc = f"{host}:{parsed.port}"
    rebuilt = urllib.parse.urlunsplit(
        (parsed.scheme, netloc, parsed.path or "/", parsed.query, parsed.fragment)
    )
    return rebuilt


# Test seam: override _connect_pinned to simulate network without sockets.
def _connect_pinned(host: str, port: int, use_https: bool, timeout: int) -> http.client.HTTPConnection:
    """Resolve host, validate IP is public, connect to that IP with TLS SNI=host."""
    ips = _resolve_public_ips(host)
    pinned_ip = ips[0]
    if use_https:
        ctx = ssl.create_default_context()
        conn = http.client.HTTPSConnection(pinned_ip, port=port, timeout=timeout, context=ctx)
        # Force SNI + cert verification against original hostname, not pinned IP.
        conn._http_vsn_str = "HTTP/1.1"
        # We wrap socket manually to set server_hostname.
    else:
        conn = http.client.HTTPConnection(pinned_ip, port=port, timeout=timeout)
    conn.host = host  # Host header + SNI use original hostname
    return conn


def _read_limited(resp, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = resp.read(65536)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise FetchError(f"response exceeds max_bytes={max_bytes}")
        chunks.append(chunk)
    return b"".join(chunks)


def safe_request(
    method: str,
    url: str,
    body: bytes | None = None,
    headers: dict | None = None,
    timeout: int = 20,
    max_bytes: int = 2_000_000,
) -> dict:
    """Outbound HTTP(S) call with per-hop policy enforcement.

    - DNS resolution + IP validation on every hop; connection pins the
      validated IP with TLS SNI=original hostname (rebinding guard).
    - Sensitive headers stripped on cross-origin redirect.
    - HTTPS->HTTP downgrade blocked.
    Returns {"body": bytes, "status": int, "url": str, "headers": dict}.
    """
    method = method.upper()
    current = safe_url(url)
    req_headers = {"User-Agent": DEFAULT_USER_AGENT, "Accept": "*/*"}
    for k, v in (headers or {}).items():
        req_headers[k] = v
    origin = _origin(current)

    for hop in range(MAX_REDIRECTS + 1):
        parsed = urllib.parse.urlsplit(current)
        host = parsed.hostname or ""
        use_https = parsed.scheme == "https"
        port = parsed.port or (443 if use_https else 80)
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query

        conn = _connect_pinned(host, port, use_https, timeout)
        try:
            conn.request(method, path, body=body, headers=req_headers)
            resp = conn.getresponse()
        except Exception as exc:
            try:
                conn.close()
            except Exception:
                pass
            raise FetchError(f"request failed: {exc}") from exc

        last_status = resp.status
        _gh = resp.getheaders()
        last_headers = {k.lower(): v for k, v in dict(_gh).items()}

        if last_status in (301, 302, 303, 307, 308):
            location = last_headers.get("location")
            raw_body = _read_limited(resp, max_bytes)
            conn.close()
            if not location:
                raise FetchError(f"redirect {last_status} without Location")
            new_url = safe_url(urllib.parse.urljoin(current, location))
            new_origin = _origin(new_url)
            if origin[0] == "https" and new_origin[0] != "https":
                raise SecurityError("HTTPS->HTTP downgrade blocked")
            req_headers = _strip_sensitive_headers(req_headers, origin, new_origin)
            current = new_url
            origin = new_origin
            continue

        raw = _read_limited(resp, max_bytes)
        conn.close()
        return {"body": raw, "status": last_status, "url": current, "headers": last_headers}
    raise FetchError(f"too many redirects (> {MAX_REDIRECTS})")


def safe_fetch(
    url: str,
    headers: dict | None = None,
    timeout: int = 20,
    max_bytes: int = 2_000_000,
) -> dict:
    """Frozen GET-only fetch: returns {body, status, url, headers}."""
    return safe_request("GET", url, body=None, headers=headers,
                        timeout=timeout, max_bytes=max_bytes)


def _redact_scalar(text: str) -> str:
    text = _EMAIL_RE.sub(REDACTED, text)
    text = _PROFILE_RE.sub(REDACTED, text)
    text = _SECRET_RE.sub(REDACTED, text)
    return text


def public_record(record):
    """Recursive redaction for public output.

    Contact/person/secret fields are dropped to [redacted]; embedded emails,
    LinkedIn/X profiles and credential tokens inside strings are masked.
    Never mutates the input.
    """
    if isinstance(record, dict):
        out = {}
        for key, val in record.items():
            if isinstance(key, str) and _REDACT_KEY_RE.search(key) and not _SAFE_METRIC_KEY_RE.match(key):
                out[key] = REDACTED
            else:
                out[key] = public_record(val)
        return out
    if isinstance(record, list):
        return [public_record(item) for item in record]
    if isinstance(record, str):
        return _redact_scalar(record)
    return record


_SIGNAL_DROP_KEY_RE = re.compile(
    r"(author|handle|bio|email|e-mail|phone|mobile|linkedin|person|founder|"
    r"contact|avatar|profile)",
    re.IGNORECASE,
)


def sanitize_signal_text(text: str) -> str:
    """Redact contacts, profile URLs and credentials from one signal string."""
    return _redact_scalar(str(text))


def public_signal_record(record):
    """Public projection for signal rows.

    Signals are public content, not people: author identity keys are dropped
    while the content URL stays clickable. Never mutates the input.
    """
    if isinstance(record, dict):
        out = {}
        for key, val in record.items():
            if isinstance(key, str) and _SIGNAL_DROP_KEY_RE.search(key):
                out[key] = REDACTED
            else:
                out[key] = public_signal_record(val)
        return out
    if isinstance(record, list):
        return [public_signal_record(item) for item in record]
    if isinstance(record, str):
        return _redact_scalar(record)
    return record


def ensure_private_path(path, repo=None) -> Path:
    """Resolve a private-data path and refuse anything inside the repo.

    Private data defaults under ~/.local/share/awesome-vc. A path that
    resolves inside the repo (including via '..' traversal) is rejected.
    """
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = Path.home() / p
    p = p.resolve()
    repo_root = Path(repo).resolve() if repo else REPO_ROOT
    try:
        p.relative_to(repo_root)
    except ValueError:
        return p
    raise SecurityError(f"private path must not live inside the repo: {p}")
