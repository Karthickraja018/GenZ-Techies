"""The only way out of the participant's browser when it tests an external site.

A small forward proxy on 127.0.0.1. Chromium sends every connection through it (page loads, redirects, scripts,
images, fetch, WebSocket, `CONNECT` tunnels for https), so a redirect or a script cannot reach an address the
route handler never saw. For each connection the proxy resolves the host name itself, refuses it unless every
address is public, and connects to the address it checked, so a name that changes its answer between the check
and the connection (DNS rebinding) cannot reach a private address.

HTTPS is tunnelled without opening it: the browser still checks the site's certificate. Plain-http requests are
sent with `Connection: close`, so each one is checked on its own host.
"""
import asyncio
import ipaddress
import logging
import socket
from typing import Callable
from urllib.parse import urlsplit

from . import security

log = logging.getLogger("egress")
MAX_HEAD = 64 * 1024
HEAD_TIMEOUT_S = 20
CONNECT_TIMEOUT_S = 15
CLOSE_TIMEOUT_S = 2
HOP_BY_HOP = {"proxy-connection", "proxy-authorization", "proxy-authenticate", "connection", "keep-alive", "te",
              "trailer"}
Address = ipaddress.IPv4Address | ipaddress.IPv6Address


class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _public(ip: Address) -> bool:
    return security.is_public_address(ip)


class EgressProxy:
    """`public(ip)` decides which addresses may be reached; tests replace it to stand in for the internet."""

    def __init__(self, public: Callable[[Address], bool] = _public):
        self.public = public
        self.blocked: list[str] = []
        self.port = 0
        self._server: asyncio.AbstractServer | None = None
        self._tasks: set[asyncio.Task] = set()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    async def start(self) -> "EgressProxy":
        self._server = await asyncio.start_server(self._client, "127.0.0.1", 0, limit=MAX_HEAD)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def close(self):
        if self._server:
            self._server.close()
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        if self._server:
            try:  # Python 3.12 waits here for every connection; one that never ends must not hold up the run
                await asyncio.wait_for(self._server.wait_closed(), CLOSE_TIMEOUT_S)
            except asyncio.TimeoutError:
                log.warning("a connection was still open when the proxy closed")

    def _note(self, host: str, reason: str):
        entry = f"{host}: {reason}"
        if len(self.blocked) < 50 and entry not in self.blocked:
            self.blocked.append(entry)
            log.warning("blocked %s", entry)

    # --- one browser connection ---

    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        task = asyncio.current_task()
        self._tasks.add(task)
        try:
            await self._serve(reader, writer)
        except asyncio.CancelledError:
            pass
        except (ConnectionError, OSError, asyncio.IncompleteReadError):
            pass
        except Exception:
            log.exception("egress proxy error")
        finally:
            self._tasks.discard(task)
            await _close(writer)

    async def _serve(self, reader, writer):
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), HEAD_TIMEOUT_S)
        except (asyncio.LimitOverrunError, ValueError):
            return await _reply(writer, 431, "request header too large")
        except asyncio.TimeoutError:
            return await _reply(writer, 408, "no request received")
        lines = head.decode("latin-1").split("\r\n")
        try:
            method, target, version = lines[0].split(" ", 2)
        except ValueError:
            return await _reply(writer, 400, "malformed request")
        headers = [tuple(line.split(":", 1)) for line in lines[1:] if ":" in line]
        host = target
        try:
            if method.upper() == "CONNECT":
                host, port = _split_authority(target)
                upstream = await self._open(host, port)
                writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                await writer.drain()
            else:
                parts = urlsplit(target)
                if parts.scheme != "http" or not parts.hostname:
                    return await _reply(writer, 400, "this proxy only forwards absolute http URLs and CONNECT")
                host = parts.hostname
                upstream = await self._open(host, parts.port or 80)
                path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
                upstream[1].write(_forward_head(method, path, version, headers))
                await upstream[1].drain()
        except Refused as e:
            if e.status == 403:
                self._note(host, str(e))
            return await _reply(writer, e.status, str(e))
        await self._pipe_both(reader, writer, *upstream)

    async def _open(self, host: str, port: int):
        if not 0 < port < 65536:
            raise Refused(400, "invalid port")
        try:
            addresses = [ipaddress.ip_address(host.strip("[]"))]
        except ValueError:
            try:
                infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
            except socket.gaierror:
                raise Refused(502, f"the host name {host} does not resolve")
            addresses = [ipaddress.ip_address(info[4][0].split("%")[0]) for info in infos]
        bad = next((a for a in addresses if not self.public(a)), None)
        if bad is not None:
            raise Refused(403, f"blocked: {host} points to a private or reserved address")
        try:  # connect to the address that was checked, never to the name again
            return await asyncio.wait_for(asyncio.open_connection(str(addresses[0]), port), CONNECT_TIMEOUT_S)
        except asyncio.TimeoutError:
            raise Refused(504, f"timed out connecting to {host}")
        except OSError as e:
            raise Refused(502, f"cannot connect to {host}: {type(e).__name__}")

    async def _pipe_both(self, client_r, client_w, server_r, server_w):
        pipes = [asyncio.ensure_future(_pipe(client_r, server_w)), asyncio.ensure_future(_pipe(server_r, client_w))]
        try:
            await asyncio.wait(pipes, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for pipe in pipes:
                pipe.cancel()
            await asyncio.gather(*pipes, return_exceptions=True)
            await _close(server_w)


def _split_authority(target: str) -> tuple[str, int]:
    host, sep, port = target.rpartition(":")
    if not sep or not port.isdigit() or not host:
        raise Refused(400, "invalid CONNECT target")
    return host.strip("[]"), int(port)


def _forward_head(method: str, path: str, version: str, headers: list[tuple[str, str]]) -> bytes:
    """The request as the site should see it. Each connection carries one request, so the next host is checked too."""
    upgrade = any(k.strip().lower() == "upgrade" for k, _ in headers)
    out = [f"{method} {path} {version}"]
    out += [f"{k.strip()}:{v}" for k, v in headers if k.strip().lower() not in HOP_BY_HOP]
    out.append("Connection: Upgrade" if upgrade else "Connection: close")
    return ("\r\n".join(out) + "\r\n\r\n").encode("latin-1")


async def _pipe(source: asyncio.StreamReader, sink: asyncio.StreamWriter):
    try:
        while data := await source.read(65536):
            sink.write(data)
            await sink.drain()
    except (ConnectionError, OSError):
        pass


async def _reply(writer: asyncio.StreamWriter, status: int, message: str):
    body = f"PersonaPilot egress filter: {message}\n".encode()
    try:
        writer.write(f"HTTP/1.1 {status} {message[:40]}\r\nContent-Type: text/plain; charset=utf-8\r\n"
                     f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode("latin-1", "replace") + body)
        await writer.drain()
    except (ConnectionError, OSError):
        pass


async def _close(writer: asyncio.StreamWriter):
    try:
        writer.close()
        await asyncio.wait_for(writer.wait_closed(), CLOSE_TIMEOUT_S)
    except asyncio.TimeoutError:
        writer.transport.abort()  # the other side stopped reading: drop what is still unsent
    except Exception:
        pass
