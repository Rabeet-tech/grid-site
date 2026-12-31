"""Applied to every request before it reaches a route."""

import time
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import HTMLResponse, JSONResponse, Response

MAX_JSON = 64 * 1024
UPLOAD_SUFFIXES = ("/photo", "/cover")
CHANGES = {"POST", "PUT", "PATCH", "DELETE"}
API_POLICY = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
BUSY = (
    '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Too many requests | G.R.I.D</title>'
    "<main><h1>Too many requests</h1><p>This network has asked for a lot of pages at once. Try again in a minute.</p></main></html>"
)


class Burst:
    """A cheap in-memory brake on floods, per instance. The real limits are in limits.py."""

    def __init__(self, most: int = 600, window: int = 60):
        self.most, self.window, self.seen, self.start = most, window, {}, 0.0

    def over(self, key: str) -> bool:
        clock = time.monotonic()
        if clock - self.start > self.window:
            self.seen, self.start = {}, clock
        self.seen[key] = self.seen.get(key, 0) + 1
        return self.seen[key] > self.most


def from_another_site(headers: Headers, trust_proxy: bool) -> bool:
    """True when a browser says this request was started by a different website."""
    fetch_site = headers.get("sec-fetch-site")
    if fetch_site:
        return fetch_site not in {"same-origin", "none"}
    origin = headers.get("origin")
    if not origin:
        return False  # not a browser; the session cookie also needs a CSRF token
    host = (trust_proxy and headers.get("x-forwarded-host")) or headers.get("host", "")
    return urlsplit(origin).netloc.lower() != host.lower()


class Guard:
    """Security headers, flood brake, cross-site check and a cap on request bodies."""

    def __init__(self, app, config):
        self.app = app
        self.config = config
        self.burst = Burst()

    def _refusal(self, scope, headers: Headers) -> Response | None:
        client = (scope.get("client") or ("unknown",))[0]
        if self.config.trust_proxy:
            client = headers.get("x-real-ip") or headers.get("x-forwarded-for", client).split(",")[0].strip()
        # High on purpose: a whole campus can share one address, and cached pages never get this far.
        if not scope["path"].startswith("/assets/") and self.burst.over(client):
            if scope["path"].startswith("/api/"):
                return JSONResponse({"detail": "Too many requests. Try again in a minute."}, 429, {"Retry-After": "60"})
            return HTMLResponse(BUSY, 429, {"Retry-After": "60"})
        if scope["method"] in CHANGES and from_another_site(headers, self.config.trust_proxy):
            return JSONResponse({"detail": "Requests from other sites are not accepted."}, 403)
        return None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                out = MutableHeaders(scope=message)
                out.setdefault("x-content-type-options", "nosniff")
                out.setdefault("x-frame-options", "DENY")
                out.setdefault("referrer-policy", "strict-origin-when-cross-origin")
                out.setdefault("cross-origin-opener-policy", "same-origin")
                out.setdefault("permissions-policy", "camera=(self), microphone=(), geolocation=()")
                out.setdefault("cache-control", "no-store")
                if self.config.on_vercel:
                    out.setdefault("strict-transport-security", "max-age=63072000")
                if scope["path"].startswith("/api/"):
                    out.setdefault("content-security-policy", API_POLICY)
            await send(message)

        headers = Headers(scope=scope)
        refusal = self._refusal(scope, headers)
        if refusal:
            return await refusal(scope, receive, send_with_headers)

        # Uploads have their own, larger limit in storage.read_image.
        if scope["method"] not in CHANGES or scope["path"].endswith(UPLOAD_SUFFIXES):
            return await self.app(scope, receive, send_with_headers)

        body, more = bytearray(), True
        length = headers.get("content-length", "0")
        while more and len(body) <= MAX_JSON and not (length.isdigit() and int(length) > MAX_JSON):
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body += message.get("body", b"")
            more = message.get("more_body", False)
        if more or len(body) > MAX_JSON:
            too_big = JSONResponse({"detail": "That request is too large."}, 413)
            return await too_big(scope, receive, send_with_headers)

        pending = [{"type": "http.request", "body": bytes(body), "more_body": False}]

        async def replay():
            return pending.pop() if pending else await receive()

        await self.app(scope, replay, send_with_headers)
