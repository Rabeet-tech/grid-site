"""Applied to every response the app sends."""

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse

MAX_JSON = 64 * 1024
UPLOAD_SUFFIXES = ("/photo", "/cover")


class Guard:
    """Security headers on every response, and a hard cap on request bodies."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("x-content-type-options", "nosniff")
                headers.setdefault("x-frame-options", "DENY")
                headers.setdefault("referrer-policy", "strict-origin-when-cross-origin")
                headers.setdefault("cache-control", "no-store")
            await send(message)

        # Uploads have their own, larger limit in storage.read_image.
        if scope["path"].endswith(UPLOAD_SUFFIXES):
            return await self.app(scope, receive, send_with_headers)

        length = dict(scope["headers"]).get(b"content-length", b"0")
        body, too_big, more = b"", length.isdigit() and int(length) > MAX_JSON, True
        if scope["method"] in {"POST", "PUT", "PATCH", "DELETE"} and not too_big:
            while more:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                body += message.get("body", b"")
                more = message.get("more_body", False)
                if len(body) > MAX_JSON:
                    too_big = True
                    break
            sent = False

            async def replay():
                nonlocal sent
                if sent:
                    return await receive()
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
        else:
            replay = receive
        if too_big:
            response = JSONResponse({"detail": "That request is too large."}, 413)
            return await response(scope, receive, send_with_headers)
        await self.app(scope, replay, send_with_headers)
