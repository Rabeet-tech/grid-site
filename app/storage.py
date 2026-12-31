"""Photo storage: a public Supabase bucket in production, a local folder during development."""

import re
import secrets

import httpx
from fastapi import HTTPException, Request

from .config import Config

MAX_BYTES = 2 * 1024 * 1024
TYPES = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}
SAFE_NAME = re.compile(r"[A-Za-z0-9_-]{16,}\.(jpg|png|webp)")


def sniff(data: bytes) -> str:
    """Trust the bytes, not the name or the Content-Type header."""
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    raise HTTPException(415, "Use a JPEG, PNG or WebP image.")


async def read_image(request: Request) -> bytes:
    """Read the upload, stopping as soon as it passes the limit."""
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "Images can be at most 2 MB.")
    return bytes(data)


class Storage:
    def __init__(self, config: Config):
        self.config = config
        self.remote = bool(config.supabase_url and config.supabase_key)
        self.public_base = f"{config.supabase_url}/storage/v1/object/public/{config.supabase_bucket}/"

    def save(self, data: bytes) -> str:
        """Store an image and return what goes in the photo column."""
        ext = sniff(data)
        name = f"{secrets.token_urlsafe(18)}.{ext}"
        if self.remote:
            r = self._call("POST", name, content=data, headers={"content-type": TYPES[ext], "cache-control": "max-age=31536000"})
            if r.status_code >= 300:
                raise HTTPException(502, "Supabase did not accept the image. Check the storage bucket.")
            return self.public_base + name
        if self.config.on_vercel:
            raise HTTPException(503, "Photo storage is not connected. Set SUPABASE_URL and SUPABASE_SECRET_KEY.")
        self.config.photo_dir.mkdir(parents=True, exist_ok=True)
        (self.config.photo_dir / name).write_bytes(data)
        return f"photos/{name}"

    def delete(self, photo: str) -> None:
        name = (photo or "").rsplit("/", 1)[-1]
        if not SAFE_NAME.fullmatch(name):
            return
        if photo.startswith("photos/"):
            (self.config.photo_dir / name).unlink(missing_ok=True)
        elif self.remote and photo.startswith(self.public_base):
            self._call("DELETE", name)

    def _call(self, method: str, name: str, headers: dict | None = None, **kw) -> httpx.Response:
        url = f"{self.config.supabase_url}/storage/v1/object/{self.config.supabase_bucket}/{name}"
        auth = {"authorization": f"Bearer {self.config.supabase_key}", "apikey": self.config.supabase_key}
        try:
            return httpx.request(method, url, headers={**auth, **(headers or {})}, timeout=15, **kw)
        except httpx.HTTPError:
            raise HTTPException(502, "Could not reach Supabase storage. Try again.") from None
