"""HTTP transport built on urllib. Swappable so tests can inject a fake."""

from __future__ import annotations

import http.client
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import urlsplit

from .safety import is_loopback_host

MAX_RESPONSE_BYTES = 1_048_576
_CHUNK = 65_536


class TransportTimeout(Exception):
    """The server did not answer in time."""


class TransportConnectionError(Exception):
    """The server could not be reached (refused, DNS failure, reset, TLS error...)."""


@dataclass
class HttpRequest:
    method: str
    url: str
    headers: dict[str, str]
    body: bytes | None
    timeout: float


@dataclass
class HttpResponse:
    status: int
    headers: dict[str, str] = field(default_factory=dict)  # lower-case names
    body: bytes = b""


Transport = Callable[[HttpRequest], HttpResponse]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow redirects: a redirect could leave the configured base URL."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


def _is_timeout(exc: BaseException) -> bool:
    return isinstance(exc, (socket.timeout, TimeoutError))


def _read_limited(resp, deadline: float) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while total < MAX_RESPONSE_BYTES:
        if time.monotonic() > deadline:
            raise TransportTimeout("response body not received before the deadline")
        chunk = resp.read(min(_CHUNK, MAX_RESPONSE_BYTES - total))
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
    return b"".join(chunks)


def urllib_transport(request: HttpRequest) -> HttpResponse:
    handlers: list = [_NoRedirect()]
    if is_loopback_host(urlsplit(request.url).hostname):
        handlers.append(urllib.request.ProxyHandler({}))  # never proxy localhost
    opener = urllib.request.build_opener(*handlers)
    req = urllib.request.Request(
        request.url, data=request.body, method=request.method, headers=request.headers
    )
    deadline = time.monotonic() + request.timeout
    try:
        try:
            resp = opener.open(req, timeout=request.timeout)
        except urllib.error.HTTPError as err:  # 3xx/4xx/5xx are still real responses
            resp = err
        with resp:
            status = getattr(resp, "status", None) or resp.code
            headers = {k.lower(): v for k, v in resp.headers.items()}
            body = _read_limited(resp, deadline)
        return HttpResponse(status=status, headers=headers, body=body)
    except TransportTimeout:
        raise
    except urllib.error.URLError as exc:
        reason = exc.reason
        if isinstance(reason, BaseException) and _is_timeout(reason):
            raise TransportTimeout(str(reason)) from None
        raise TransportConnectionError(_describe(reason)) from None
    except (socket.timeout, TimeoutError) as exc:
        raise TransportTimeout(str(exc) or "timed out") from None
    except (OSError, http.client.HTTPException) as exc:
        raise TransportConnectionError(_describe(exc)) from None


def _describe(reason: object) -> str:
    if isinstance(reason, BaseException):
        return f"{type(reason).__name__}: {reason}"
    return str(reason)
