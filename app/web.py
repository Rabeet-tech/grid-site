"""Rendering: templates, page headers, and what every page needs to know."""

import hashlib
from functools import lru_cache
from urllib.parse import urlsplit

import segno
from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from markdown_it import MarkdownIt
from markupsafe import Markup

from . import site
from .config import ROOT
from .teams import TEAMS

templates = Jinja2Templates(directory=ROOT / "app" / "templates")
templates.env.trim_blocks = templates.env.lstrip_blocks = True

NAV = [
    ("/events", "Events"),
    ("/hackathons", "Hackathons"),
    ("/projects", "Projects"),
    ("/team", "Team"),
    ("/log", "Log"),
]


@lru_cache(maxsize=512)
def identicon(seed: str) -> Markup:
    """A mirrored 7x7 pattern that is always the same for the same name."""
    bits = int.from_bytes(hashlib.sha256(seed.strip().lower().encode()).digest(), "big")
    path = ""
    for y in range(7):
        for x in range(4):
            if bits >> (y * 4 + x) & 1:
                path += f"M{x + 1} {y + 1}h1v1h-1z" + (f"M{7 - x} {y + 1}h1v1h-1z" if x < 3 else "")
    return Markup(f'<svg viewBox="0 0 9 9" shape-rendering="crispEdges" aria-hidden="true"><path fill="currentColor" d="{path}"/></svg>')


_markdown = MarkdownIt("js-default", {"html": False}).disable("image")


def markdown(text: str) -> Markup:
    """Markdown from the admin area. Raw HTML is shown as text and script links are dropped."""
    return Markup(_markdown.render(text))


def qr(text: str) -> Markup:
    return Markup(segno.make(text, error="m", micro=False).svg_inline(border=2, dark="#10234a", light="#ffffff", omitsize=True))


def photo_url(photo: str) -> str:
    return photo if photo.startswith("https://") else f"/{photo}"


templates.env.globals.update(TEAMS=TEAMS, NAV=NAV, identicon=identicon, qr=qr)
templates.env.filters["markdown"] = markdown
templates.env.filters["photo"] = photo_url


def base_url(request: Request) -> str:
    config = request.app.state.config
    if config.site_url:
        return config.site_url
    host = request.headers.get("host", "localhost")
    return f"{'https' if config.on_vercel else request.url.scheme}://{host}"


def _policy(request: Request) -> str:
    images = "'self' data: blob:"
    if request.app.state.config.supabase_url:
        parts = urlsplit(request.app.state.config.supabase_url)
        images += f" {parts.scheme}://{parts.netloc}"
    return (
        "default-src 'self'; script-src 'self'; style-src 'self'; style-src-attr 'unsafe-inline'; "
        f"img-src {images}; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    )


def render(request: Request, template: str, title: str = "", about: str = "", status: int = 200, private: bool = False, **data) -> HTMLResponse:
    """Render a page. Public pages are cached for 30 seconds at Vercel's edge, so a rush of visitors costs one query."""
    config = request.app.state.config
    path = request.url.path
    order = ["/", *(href for href, _ in NAV)]
    context = {
        "site": site.DEFAULTS,
        "title": f"{title} | G.R.I.D" if title else "G.R.I.D, the student tech society at NUST PNEC",
        "name": title or "Home",
        "about": about or "G.R.I.D is a student society at NUST PNEC for people who research, code and ship. Open to every department.",
        "path": path,
        "url": base_url(request) + path,
        "base": base_url(request),
        "sheet": order.index(path) + 1 if path in order else None,
        "sheets": len(order),
        "release": config.release,
        "private": private,
        **data,
    }
    response = templates.TemplateResponse(request, template, context, status_code=status)
    response.headers["content-security-policy"] = _policy(request)
    if status == 200 and not private:
        response.headers["cache-control"] = "public, max-age=0, must-revalidate"
        response.headers["vercel-cdn-cache-control"] = "public, max-age=30, stale-while-revalidate=600"
    return response


def render_admin(request: Request) -> HTMLResponse:
    """Works without a database, because the same page walks through first-time setup."""
    response = templates.TemplateResponse(request, "admin.html", {"release": request.app.state.config.release})
    response.headers["content-security-policy"] = _policy(request)
    return response


def error_page(request: Request, status: int, detail: str) -> HTMLResponse:
    text = {
        404: ("Nothing on this sheet", "That page doesn't exist, or it has been taken down."),
        429: ("Slow down a little", detail),
        503: ("Almost ready", "The site is up, but its database isn't connected or set up yet. If you run this site, finish setup in the admin area."),
    }
    title, message = text.get(status, ("That didn't work", detail))
    return render(request, "error.html", title, status=status, private=True, code=status, message=message)
