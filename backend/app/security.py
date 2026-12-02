"""Passwords, session tokens, signed screenshot links, secret encryption and target-URL safety.

Standard library only. The secret box is encrypt-then-MAC with an HMAC-SHA256 keystream (a stream
cipher in counter mode) keyed from SECRET_KEY; it protects stored integration tokens at rest.
"""
import asyncio
import base64
import hashlib
import hmac
import ipaddress
import logging
import os
import secrets
import socket
import time
from urllib.parse import urlsplit

log = logging.getLogger("security")
_EPHEMERAL = secrets.token_bytes(32)
SESSION_TTL_S = 7 * 24 * 3600
LINK_TTL_S = 3600


def _key() -> bytes:
    configured = os.environ.get("SECRET_KEY")
    return hashlib.sha256(configured.encode()).digest() if configured else _EPHEMERAL


def has_stable_key() -> bool:
    return bool(os.environ.get("SECRET_KEY"))


# --- passwords and tokens ---

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, salt, digest = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1, dklen=32)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got.hex(), digest)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_id(token: str) -> str:
    """Only the hash of a session token or invite code is stored."""
    return "t_" + hashlib.sha256(token.encode()).hexdigest()[:40]


# --- signed links (screenshots in <img> tags cannot send an Authorization header) ---

def _mac(text: str) -> str:
    return hmac.new(_key(), text.encode(), hashlib.sha256).hexdigest()[:32]


def sign(path: str, ttl: int = LINK_TTL_S) -> str:
    # rounded up to a quarter hour, so the same screenshot keeps one URL and the browser can cache it
    expires = (int(time.time() + ttl) // 900 + 1) * 900
    return f"{path}?exp={expires}&sig={_mac(f'{path}|{expires}')}"


def verify(path: str, exp: str | None, sig: str | None) -> bool:
    if not exp or not sig or not exp.isdigit() or int(exp) < time.time():
        return False
    return hmac.compare_digest(_mac(f"{path}|{exp}"), sig)


# --- secret box ---

def _stream(key: bytes, nonce: bytes, length: int) -> bytes:
    out, counter = b"", 0
    while len(out) < length:
        out += hmac.new(key, nonce + counter.to_bytes(8, "big"), hashlib.sha256).digest()
        counter += 1
    return out[:length]


def encrypt(plain: str) -> str:
    if not has_stable_key():
        raise RuntimeError("set SECRET_KEY on the server before storing credentials")
    key = _key()
    nonce = secrets.token_bytes(16)
    data = plain.encode()
    body = bytes(a ^ b for a, b in zip(data, _stream(key + b"enc", nonce, len(data))))
    tag = hmac.new(key + b"mac", nonce + body, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(nonce + tag + body).decode()


def decrypt(sealed: str) -> str:
    raw = base64.urlsafe_b64decode(sealed.encode())
    nonce, tag, body = raw[:16], raw[16:48], raw[48:]
    key = _key()
    if not hmac.compare_digest(tag, hmac.new(key + b"mac", nonce + body, hashlib.sha256).digest()):
        raise ValueError("stored credential cannot be decrypted (SECRET_KEY changed?)")
    return bytes(a ^ b for a, b in zip(body, _stream(key + b"enc", nonce, len(body)))).decode()


def mask(secret: str) -> str:
    return "•" * 8 + secret[-4:] if len(secret) > 8 else "•" * 8


# --- target URL safety (server-side request forgery) ---

class UnsafeURL(ValueError):
    pass


def private_targets_allowed() -> bool:
    """For local demos and tests only: lets runs reach localhost and private networks."""
    return os.environ.get("ALLOW_PRIVATE_TARGETS") == "1"


def _blocked(ip: ipaddress._BaseAddress) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return not ip.is_global or ip.is_multicast


def is_public_address(ip: ipaddress._BaseAddress) -> bool:
    """True for addresses on the public internet (not loopback, private, link-local, reserved or multicast)."""
    return not _blocked(ip)


def site_hosts(base_url: str, extra: list[str] | None = None) -> set[str]:
    """Host names a participant may stay on: the environment's host (with or without www.) and any it allows."""
    host = (urlsplit(base_url).hostname or "").lower()
    allowed = {host, host.removeprefix("www.")} | {h.lower().strip().removeprefix("www.") for h in extra or [] if h.strip()}
    return {h for h in allowed if h}


def within_site(url: str, allowed: set[str]) -> bool:
    """Is this URL on one of the allowed hosts or their subdomains? Non-web URLs (about:blank, data:) are."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        return True
    host = (parts.hostname or "").lower()
    return any(host == a or host.endswith("." + a) for a in allowed)


def check_url_shape(url: str) -> tuple[str, int]:
    """Syntax rules every target URL must meet. Returns (host, port)."""
    if len(url) > 2000:
        raise UnsafeURL("URL is too long")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise UnsafeURL("only http and https URLs can be tested")
    if parts.username or parts.password:
        raise UnsafeURL("URLs with embedded credentials are not accepted")
    if not parts.hostname:
        raise UnsafeURL("the URL has no host name")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        raise UnsafeURL("invalid port")
    return parts.hostname.lower(), port


def resolve_is_safe(host: str) -> None:
    """Raise UnsafeURL unless every address of `host` is public. Blocking: call from a thread."""
    if private_targets_allowed():
        return
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise UnsafeURL(f"{host} is a local address")
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
        addresses = [ip]
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, None)
        except socket.gaierror:
            raise UnsafeURL(f"the host name {host} does not resolve")
        addresses = [ipaddress.ip_address(info[4][0].split("%")[0]) for info in infos]
    bad = [str(a) for a in addresses if _blocked(a)]
    if bad:
        raise UnsafeURL(f"{host} points to a private or reserved address ({bad[0]})")


async def check_url(url: str) -> str:
    host, _ = check_url_shape(url)
    await asyncio.to_thread(resolve_is_safe, host)
    return url


class HostGuard:
    """Per-run cache of host decisions, used to vet every browser request (redirects and subresources too)."""

    def __init__(self):
        self.cache: dict[str, str | None] = {}
        self.blocked: list[str] = []

    async def allows(self, url: str) -> bool:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https"):
            return parts.scheme in ("data", "blob", "about")
        host = (parts.hostname or "").lower()
        if host not in self.cache:
            try:
                await asyncio.to_thread(resolve_is_safe, host)
                self.cache[host] = None
            except UnsafeURL as e:
                self.cache[host] = str(e)
        if self.cache[host]:
            if len(self.blocked) < 50:
                self.blocked.append(f"{host}: {self.cache[host]}")
            return False
        return True


async def preflight(url: str, client=None) -> dict:
    """Is the start page reachable? Follows up to 5 redirects, checking each hop. Never raises."""
    import httpx

    owned = client is None
    client = client or httpx.AsyncClient(timeout=10, follow_redirects=False,
                                         headers={"User-Agent": "PersonaPilot-preflight"})
    started = time.time()
    try:
        for _ in range(6):
            try:
                await check_url(url)
            except UnsafeURL as e:
                return {"ok": False, "url": url, "reason": str(e)}
            try:
                resp = await client.get(url)
            except httpx.HTTPError as e:
                return {"ok": False, "url": url, "reason": f"cannot connect: {type(e).__name__}"}
            if resp.is_redirect and resp.headers.get("location"):
                url = str(resp.url.join(resp.headers["location"]))
                continue
            ms = int((time.time() - started) * 1000)
            if resp.status_code >= 400:
                return {"ok": False, "url": url, "status": resp.status_code, "ms": ms,
                        "reason": f"the page answered HTTP {resp.status_code}"}
            return {"ok": True, "url": url, "status": resp.status_code, "ms": ms,
                    "content_type": resp.headers.get("content-type", "")[:80]}
        return {"ok": False, "url": url, "reason": "too many redirects"}
    finally:
        if owned:
            await client.aclose()
