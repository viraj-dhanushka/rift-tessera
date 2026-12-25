"""Public demo mode: every visitor gets their own copy of the series, plans and pools.

The app is built for one coaching staff, so it keeps one state in memory. On a public link that
would let two judges overwrite each other's draft. With RIFT_PUBLIC=1 a random cookie picks the
visitor's own state. The match data and the trained model never change, so they are shared.

A copy is kept only for visitors who send the cookie back. Uptime checks and crawlers never do,
so they cannot push real visitors out of the limited space.
"""
from __future__ import annotations

import asyncio
import re
import secrets
import threading
from collections import OrderedDict
from contextvars import ContextVar
from typing import Any, Callable
from weakref import WeakValueDictionary

from fastapi import HTTPException
from fastapi.responses import JSONResponse
from starlette.requests import cookie_parser

COOKIE = "rt_visitor"
MAX_BODY = 4 * 1024 * 1024  # bytes; the largest real request sends back the rows of a file: 1,000,000 characters of up to 3 bytes each
TOO_LARGE = "That request is too large for this demo."
AT_ONCE = 4  # requests one visitor can have running; more wait their turn without holding a worker thread
_ID = re.compile(r"[A-Za-z0-9_-]{22}")  # what token_urlsafe(16) makes
_current: ContextVar[tuple[str, Any]] = ContextVar("visitor")  # (visitor ID, their state)


class VisitorStates:
    """Stands in for the app's state: each attribute is read from the current visitor's own state."""

    def __init__(self, base: Any, make: Callable[[], Any], limit: int = 200) -> None:
        self._base, self._make, self._limit = base, make, limit
        self._states: OrderedDict[str, Any] = OrderedDict()  # least recently used first
        self._guard = threading.Lock()

    def __getattr__(self, name: str) -> Any:
        return getattr(_current.get(("", self._base))[1], name)

    def for_visitor(self, visitor: str, keep: bool = True) -> Any:
        with self._guard:
            if visitor not in self._states:
                fresh = self._make()
                if not keep:
                    return fresh
                self._states[visitor] = fresh
            self._states.move_to_end(visitor)
            while len(self._states) > self._limit:  # the visitor idle longest starts again from the demo
                self._states.popitem(last=False)
            return self._states[visitor]

    def keep(self, visitor: str, state: Any) -> None:
        with self._guard:
            self._states[visitor] = state
            while len(self._states) > self._limit:
                self._states.popitem(last=False)

    def restart(self) -> None:
        """Forget the current visitor's copy, so their next request starts from the demo again."""
        with self._guard:
            self._states.pop(_current.get(("", None))[0], None)


def visitor_id(headers: list[tuple[bytes, bytes]]) -> str | None:
    raw = "; ".join(v.decode("latin-1") for k, v in headers if k == b"cookie")
    found = cookie_parser(raw).get(COOKIE, "")
    return found if _ID.fullmatch(found) else None


class VisitorMiddleware:
    """Picks the visitor's state for each request, and gives new visitors a cookie."""

    def __init__(self, app: Any, states: VisitorStates) -> None:
        self.app, self.states = app, states
        self.gates: WeakValueDictionary[str, asyncio.Semaphore] = WeakValueDictionary()

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http" or scope["path"].startswith("/static/"):
            return await self.app(scope, receive, send)
        size = dict(scope["headers"]).get(b"content-length", b"")
        if size.isdigit() and int(size) > MAX_BODY:
            return await JSONResponse({"detail": TOO_LARGE}, 413)(scope, receive, send)
        known = visitor_id(scope["headers"])
        visitor = known or secrets.token_urlsafe(16)

        got = 0

        async def limited_receive() -> dict:
            nonlocal got
            message = await receive()
            got += len(message.get("body", b""))
            if got > MAX_BODY:
                raise HTTPException(status_code=413, detail=TOO_LARGE)
            return message

        async def send_with_cookie(message: dict) -> None:
            if known is None and message["type"] == "http.response.start":
                if scope["method"] not in ("GET", "HEAD") and message["status"] < 400:
                    self.states.keep(visitor, state)  # their first request already changed something
                secure = "; Secure" if scope.get("scheme") == "https" else ""
                cookie = f"{COOKIE}={visitor}; Path=/; HttpOnly; SameSite=Lax{secure}"
                message = {**message, "headers": [*message.get("headers", []), (b"set-cookie", cookie.encode())]}
            await send(message)

        gate = self.gates.get(visitor)
        if gate is None:
            gate = self.gates[visitor] = asyncio.Semaphore(AT_ONCE)
        async with gate:
            state = self.states.for_visitor(visitor, keep=known is not None)
            token = _current.set((visitor, state))
            try:
                await self.app(scope, limited_receive, send_with_cookie)
            finally:
                _current.reset(token)
