"""What people in the call see: the bot's camera tile, and the page it can share on screen."""

import html
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from openmeet_api.features.meetings.session import Session


STATIC = Path(__file__).resolve().parents[2] / "static"
ASSETS = {
    "agent.js": ("meeting-agent.js", "text/javascript"),
    "agent.css": ("meeting-agent.css", "text/css"),
    "archivo.woff2": ("archivo.woff2", "font/woff2"),
    "instrument-sans.woff2": ("instrument-sans.woff2", "font/woff2"),
}
HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
POLICY = (
    "default-src 'none'; style-src 'self'; font-src 'self'; script-src 'self'; connect-src 'self'; "
    "media-src blob:; frame-ancestors 'none'; base-uri 'none'"
)
router = APIRouter(prefix="/transport", include_in_schema=False)
bearer = HTTPBearer(auto_error=False)

DEVICE = """<svg class="device" viewBox="0 0 320 290" aria-hidden="true">
<defs>
<linearGradient id="body" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#4A4E6B"/><stop offset="1" stop-color="#1B1D31"/></linearGradient>
<linearGradient id="top" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#353952"/><stop offset="1" stop-color="#22243A"/></linearGradient>
<pattern id="grille" width="7" height="7" patternUnits="userSpaceOnUse"><circle cx="3.5" cy="3.5" r="1.5" fill="#0A0B18"/></pattern>
</defs>
<path d="M160 18 L302 262 L18 262 Z" fill="url(#body)" stroke="url(#body)" stroke-width="36" stroke-linejoin="round"/>
<path d="M160 42 L280 250 L40 250 Z" fill="url(#top)" stroke="url(#top)" stroke-width="22" stroke-linejoin="round"/>
<circle cx="160" cy="181" r="58" fill="url(#grille)"/>
<g class="leds">
<rect x="79" y="142" width="46" height="9" rx="4.5" transform="rotate(-60 102 147)"/>
<rect x="195" y="142" width="46" height="9" rx="4.5" transform="rotate(60 218 147)"/>
<rect x="137" y="243" width="46" height="9" rx="4.5"/>
</g>
</svg>"""


def page(session: Session, view: str) -> HTMLResponse:
    name = html.escape(session.name)
    bars = "<i></i>" * 9
    return HTMLResponse(
        f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{name} · OpenMeet</title>
<link rel="stylesheet" href="/transport/agent.css">
</head>
<body data-view="{view}" data-state="listening">
<main>
<header>
<div class="stand">{DEVICE}</div>
<h1>{name}</h1>
<p id="status" role="status"><span class="bars" aria-hidden="true">{bars}</span><span id="status-text">Listening</span></p>
</header>
<section id="exchange">
<p id="question"></p>
<p id="by"></p>
<p id="answer">Say “{name},” then ask.</p>
<ul id="sources"></ul>
</section>
<section id="work">
<h2 id="work-title"></h2>
<p id="work-by"></p>
<div id="work-text"></div>
</section>
<footer id="captions" aria-label="Live captions"></footer>
</main>
<audio></audio>
<script src="/transport/agent.js" defer></script>
</body>
</html>""",
        headers={**HEADERS, "Content-Security-Policy": POLICY},
    )


async def find(request: Request, session_id: UUID) -> Session:
    probe = request.app.state.probe
    session = await probe.get(session_id) if probe else None
    if session is None:
        raise HTTPException(404, "Unknown session")
    return session


@router.get("/agent/{session_id}")
async def camera_page(session: Annotated[Session, Depends(find)]) -> HTMLResponse:
    return page(session, "camera")


@router.get("/stage/{session_id}")
async def stage_page(session: Annotated[Session, Depends(find)]) -> HTMLResponse:
    return page(session, "stage")


@router.get("/agent/{session_id}/state")
@router.get("/stage/{session_id}/state")
async def screen_state(
    session: Annotated[Session, Depends(find)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Response:
    """Only what was already said aloud in the call, or approved for the screen. The stage token cannot fetch audio."""
    if credentials is None or not (
        session.authenticates(credentials.credentials) or session.authenticates_stage(credentials.credentials)
    ):
        raise HTTPException(401, "Invalid screen credentials", headers={"WWW-Authenticate": "Bearer"})
    if session.status.terminal:
        return Response(status_code=410, headers=HEADERS)
    return JSONResponse(session.screen(), headers=HEADERS)


@router.get("/{asset}")
async def static_asset(asset: str) -> FileResponse:
    if asset not in ASSETS:
        raise HTTPException(404, "Not found")
    filename, media_type = ASSETS[asset]
    return FileResponse(STATIC / filename, media_type=media_type, headers=HEADERS)
