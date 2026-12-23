"""Serves the web console, and decides which addresses may reach it."""

import ipaddress
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from fastapi.staticfiles import StaticFiles
from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse


COOKIE = "openmeet_session"
COOKIE_PATH = "/api/workspace"
# What Recall and the bot's page need. Everything here checks a signature or a per-meeting token of its own.
CALLBACKS = re.compile(r"/health|/transport/(recall|agent|stage)/.+|/transport/[\w-]+\.\w+")
PRIVATE_NAMES = (".localhost", ".local", ".internal", ".ts.net")


def hostname(value: str) -> str:
    try:
        return (urlsplit(f"//{value}").hostname or "").rstrip(".")
    except ValueError:
        return ""


def private(host: str) -> bool:
    """Whether a request used an address that only this machine or its private network can reach."""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        extra = {name.strip().lower() for name in os.getenv("OPENMEET_CONSOLE_HOSTS", "").split(",")}
        return bool(host) and ("." not in host or host.endswith(PRIVATE_NAMES) or host in extra)
    return not address.is_global


class Front:
    """Runs before every request.

    A tunnel or proxy often forwards the whole server when only Recall's callbacks need to be public, so a public
    address gets nothing else unless it is listed in OPENMEET_CONSOLE_HOSTS.

    The console calls /api/workspace/* with a cookie. This turns that into the operator API's own token.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request, path = Request(scope), scope["path"]
        refusal = None
        if not CALLBACKS.fullmatch(path) and not private(hostname(request.headers.get("host", ""))):
            refusal = JSONResponse({"detail": "Not available at this address. See OPENMEET_CONSOLE_HOSTS."}, 404)
        elif path.startswith(f"{COOKIE_PATH}/"):
            if scope["method"] not in ("GET", "HEAD") and not self._same_origin(request):
                refusal = JSONResponse({"detail": "Invalid request origin"}, 403)
            elif path not in (f"{COOKIE_PATH}/login", f"{COOKIE_PATH}/logout"):
                path = "/transport" + path.removeprefix(COOKIE_PATH)
                scope = {**scope, "path": path, "raw_path": path.encode(), "headers": list(scope["headers"])}
                headers = MutableHeaders(scope=scope)
                del headers["authorization"]
                if token := request.cookies.get(COOKIE):
                    headers["authorization"] = f"Bearer {token}"
        await (refusal or self.app)(scope, receive, send)

    @staticmethod
    def _same_origin(request: Request) -> bool:
        origin = urlsplit(request.headers.get("origin", ""))
        # Another site cannot add X-Forwarded-Host without the browser asking us first, so trusting it is safe.
        hosts = {request.headers.get("host"), request.headers.get("x-forwarded-host")}
        return origin.scheme in ("http", "https") and origin.netloc in hosts


class Pages(StaticFiles):
    """The built console. /console/settings is stored as console/settings.html."""

    def lookup_path(self, path):
        found = super().lookup_path(f"{path}.html")
        return found if found[1] else super().lookup_path(path)

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        # Built files have their hash in the name. Pages keep theirs, so the browser must ask again.
        built = path.startswith("_next/static/")
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable" if built else "no-cache"
        response.headers["X-Frame-Options"] = "DENY"
        return response


def pages() -> Pages | None:
    directory = Path(os.getenv("OPENMEET_WEB_DIR") or Path(__file__).parent / "../../web/out")
    return Pages(directory=directory, html=True) if directory.is_dir() else None
