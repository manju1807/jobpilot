"""Fetch exactly one public http(s) URL for job intake (no crawling).

Guards, because the URL comes from a job post or a chat message:
* only http and https, for the URL and for every redirect hop;
* at most `MAX_REDIRECTS` redirects;
* every host is resolved first and refused when any address is loopback, private,
  link-local, carrier-grade NAT (100.64.0.0/10), unspecified (0.0.0.0), multicast
  or reserved, so a job link cannot reach the user's router or local services;
* proxy environment variables are ignored (a direct connection, never a proxy);
* a per-read timeout plus a total wall-clock deadline of `FETCH_DEADLINE_SECONDS`;
* a size cap of `MAX_FETCH_BYTES`; an unknown charset falls back to UTF-8;
* optional ``deny_hosts``: domains (and their subdomains) refused for the URL and for
  every redirect hop, e.g. LinkedIn and Naukri for bulk import.
"""

from __future__ import annotations

import ipaddress
import json
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

from .. import __version__
from ..output import UsageError, ValidationError

USER_AGENT = f"Jobwise/{__version__}"
FETCH_TIMEOUT_SECONDS = 20
FETCH_DEADLINE_SECONDS = 30
MAX_FETCH_BYTES = 3_000_000
MAX_REDIRECTS = 5
READ_CHUNK_BYTES = 65536
SCHEMES = ("http", "https")
DEFAULT_PORTS = {"http": 80, "https": 443}
CGNAT = ipaddress.ip_network("100.64.0.0/10")


def check_url(url: str) -> None:
    """Reject anything but an http(s) URL (usage error: the user typed it)."""
    if not url.lower().startswith(("http://", "https://")):
        raise UsageError(f"only http(s) URLs can be fetched: {url}")


def resolve_addresses(host: str, port: int) -> list[str]:
    """Every IP address ``host`` resolves to (tests replace this)."""
    return [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


def blocked_address(text: str) -> bool:
    """True for addresses a job link must never reach."""
    address = ipaddress.ip_address(text.split("%", 1)[0])
    if address.version == 6 and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return (address.is_loopback or address.is_private or address.is_link_local
            or address.is_multicast or address.is_unspecified or address.is_reserved
            or (address.version == 4 and address in CGNAT))


def check_public_host(url: str) -> None:
    """Resolve the URL's host and refuse private, loopback and other local addresses."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme.lower() not in SCHEMES or not parts.hostname:
        raise ValidationError(f"refusing to fetch {url}: only http(s) URLs with a host are allowed")
    try:
        port = parts.port or DEFAULT_PORTS[parts.scheme.lower()]
        addresses = resolve_addresses(parts.hostname, port)
    except ValueError as exc:
        raise ValidationError(f"refusing to fetch {url}: bad port") from exc
    except (OSError, UnicodeError) as exc:
        raise ValidationError(f"could not fetch {url}: cannot resolve {parts.hostname}") from exc
    if not addresses or any(blocked_address(address) for address in addresses):
        raise ValidationError(
            f"refusing to fetch {url}: {parts.hostname} is a local, private or reserved address")


def host_matches(url: str, domains) -> bool:
    """True when the URL's host is one of ``domains`` or a subdomain (trailing dot ignored)."""
    host = (urllib.parse.urlsplit(url).hostname or "").lower().rstrip(".")
    return any(host == name or host.endswith("." + name) for name in domains)


def check_allowed_host(url: str, deny_hosts) -> None:
    if deny_hosts and host_matches(url, deny_hosts):
        raise ValidationError(f"refusing to fetch {url}: this site is never fetched automatically")


class _Deadline:
    """The total deadline of one fetch, plus its per-fetch host deny list."""

    def __init__(self, seconds: float, deny_hosts: tuple[str, ...] = ()):
        self.ends = time.monotonic() + seconds
        self.deny_hosts = tuple(deny_hosts)

    def remaining(self, url: str) -> float:
        left = self.ends - time.monotonic()
        if left <= 0:
            raise ValidationError(f"could not fetch {url}: no response within {FETCH_DEADLINE_SECONDS} s")
        return left


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    """Follow at most MAX_REDIRECTS hops, each to a public http(s) host."""

    max_redirections = MAX_REDIRECTS

    def __init__(self, deadline: _Deadline):
        super().__init__()
        self.deadline = deadline

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401 - urllib hook
        self.deadline.remaining(newurl)
        check_allowed_host(newurl, self.deadline.deny_hosts)
        check_public_host(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_url(request: urllib.request.Request, timeout: float, deadline: _Deadline):
    """Open ``request`` with no proxies and checked redirects (tests replace this)."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _CheckedRedirects(deadline))
    return opener.open(request, timeout=timeout)


def _read_capped(response, url: str, deadline: _Deadline) -> bytes:
    chunks, size = [], 0
    while True:
        deadline.remaining(url)
        chunk = response.read(READ_CHUNK_BYTES)
        if not chunk:
            return b"".join(chunks)
        chunks.append(chunk)
        size += len(chunk)
        if size > MAX_FETCH_BYTES:
            raise ValidationError(f"{url} is larger than {MAX_FETCH_BYTES} bytes; paste the JD text instead")


def decode(raw: bytes, charset: str | None) -> str:
    """Decode with the declared charset; an unknown charset falls back to UTF-8."""
    try:
        return raw.decode(charset or "utf-8", errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def fetch(url: str, accept: str = "text/html,text/plain;q=0.9,*/*;q=0.5",
          *, deny_hosts: tuple[str, ...] = ()) -> tuple[str, str]:
    """GET one URL and return (decoded body, content type)."""
    check_url(url)
    check_allowed_host(url, deny_hosts)
    check_public_host(url)
    deadline = _Deadline(FETCH_DEADLINE_SECONDS, deny_hosts)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    try:
        timeout = min(FETCH_TIMEOUT_SECONDS, deadline.remaining(url))
        with _open_url(request, timeout, deadline) as response:
            raw = _read_capped(response, url, deadline)
            content_type = response.headers.get("Content-Type", "") or ""
            charset = response.headers.get_content_charset()
    except urllib.error.HTTPError as exc:
        raise ValidationError(f"could not fetch {url}: HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise ValidationError(f"could not fetch {url}: {reason}") from exc
    return decode(raw, charset), content_type.lower()


def fetch_json(url: str):
    body, _ = fetch(url, accept="application/json")
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"{url} did not return JSON: {exc.msg}") from exc
