"""The console served by the API: signing in, which addresses it answers on, and its pages."""

import asyncio
import time
from dataclasses import replace

import httpx
import pytest
from fastapi.testclient import TestClient

from openmeet_api.core.ai import Endpoint, chat_models
from openmeet_api.features.knowledge.content import OVERLAP, PIECE, split_text
from openmeet_api.main import create_app
from test_transport import OPERATOR, SETTINGS, FakeTransport


HOME = {"Origin": "http://testserver"}


def app(**options):
    return TestClient(create_app(options.pop("settings", SETTINGS), FakeTransport(), **options))


def sign_in(client, token="operator-example"):
    return client.post("/api/workspace/login", headers=HOME, json={"token": token, "device": "Chrome on macOS"})


def test_browser_signs_in_and_can_be_signed_out_from_elsewhere():
    with app() as client:
        assert client.get("/api/workspace/settings").status_code == 401
        assert sign_in(client, "wrong").status_code == 401
        entered = sign_in(client)
        assert entered.json()["public_url"] == SETTINGS.public_url
        cookie = entered.headers["set-cookie"]
        assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "operator-example" not in cookie
        assert client.get("/api/workspace/settings").status_code == 200

        phone = client.post("/transport/login", json={"token": "operator-example", "device": "Phone"}).json()["token"]
        listed = client.get("/api/workspace/signins").json()
        assert [(item["device"], item["current"]) for item in listed] == [("Phone", False), ("Chrome on macOS", True)]
        assert client.delete(f"/api/workspace/signins/{listed[0]['id']}", headers=HOME).status_code == 200
        assert client.get("/transport/sessions", headers={"Authorization": f"Bearer {phone}"}).status_code == 401

        kept = client.cookies["openmeet_session"]
        assert client.post("/api/workspace/logout", headers=HOME).status_code == 200
        assert client.get("/transport/sessions", headers={"Authorization": f"Bearer {kept}"}).status_code == 401
        assert client.get("/transport/sessions", headers=OPERATOR).status_code == 200


def test_other_sites_cannot_use_the_cookie():
    with app() as client:
        sign_in(client)
        for headers in ({}, {"Origin": "https://evil.example"}, {"Origin": "null"}):
            assert client.post("/api/workspace/agents", headers=headers, json={"name": "x"}).status_code == 403
        # The development server passes the browser's address on in this header.
        moved = {"Origin": "http://localhost:3000", "X-Forwarded-Host": "localhost:3000"}
        assert client.post("/api/workspace/settings/test", headers=moved, json={"provider": "x"}).status_code == 200


@pytest.mark.parametrize("host,allowed", [
    ("localhost:8000", True), ("127.0.0.1", True), ("[::1]:8000", True), ("192.168.1.9:8000", True),
    ("100.101.2.3", True), ("api:8000", True), ("box.tail1234.ts.net", True), ("console.example", True),
    ("openmeet.example", False), ("something.trycloudflare.com", False), ("8.8.8.8", False), ("localhost.evil.com", False),
])
def test_a_public_address_only_reaches_the_callbacks(monkeypatch, host, allowed):
    monkeypatch.setenv("OPENMEET_CONSOLE_HOSTS", "console.example, other.example")
    with app() as client:
        for path in ("/transport/sessions", "/transport/agents", "/docs", "/mcp", "/api/workspace/settings"):
            blocked = "OPENMEET_CONSOLE_HOSTS" in client.get(path, headers={"Host": host}).text
            assert blocked is not allowed, path
        assert client.get("/transport/agent.js", headers={"Host": host}).status_code == 200
        assert client.post("/transport/recall/lifecycle", headers={"Host": host}).status_code == 401
        assert client.get("/health", headers={"Host": host}).status_code == 200


def test_pages_are_served_beside_the_api(monkeypatch, tmp_path):
    (tmp_path / "console").mkdir()
    (tmp_path / "_next/static").mkdir(parents=True)
    for name in ("index", "console", "console/settings", "404"):
        (tmp_path / f"{name}.html").write_text(name)
    (tmp_path / "_next/static/app-1a2b.js").write_text("js")
    monkeypatch.setenv("OPENMEET_WEB_DIR", str(tmp_path))
    with app() as client:
        for path, page in (("/", "index"), ("/console", "console"), ("/console/settings", "console/settings")):
            found = client.get(path)
            assert (found.text, found.headers["cache-control"]) == (page, "no-cache")
        assert client.get("/nowhere").status_code == 404
        assert client.get("/../../etc/passwd").status_code == 404
        assert "immutable" in client.get("/_next/static/app-1a2b.js").headers["cache-control"]
        assert client.get("/transport/sessions", headers=OPERATOR).json() == []


def test_sign_ins_outlast_a_restart_but_not_a_new_operator_token(db):
    with app(database=db) as client:
        token = client.post("/transport/login", json={"token": "operator-example"}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    with app(database=db) as client:
        assert client.get("/transport/sessions", headers=headers).status_code == 200
    with app(database=db, settings=replace(SETTINGS, admin_token="another-token")) as client:
        assert client.get("/transport/sessions", headers=headers).status_code == 401
        assert client.get("/transport/signins", headers={"Authorization": "Bearer another-token"}).json() == []


def test_the_api_can_run_background_jobs_itself(db, monkeypatch):
    monkeypatch.setenv("OPENMEET_RUN_WORKER", "1")
    with app(database=db) as client:
        base = client.post("/transport/knowledge", headers=OPERATOR, json={"name": "Docs"}).json()["id"]
        client.post(f"/transport/knowledge/{base}/documents", content=b"Launch is Friday.",
                    headers={**OPERATOR, "OpenMeet-Filename": "plan.md", "Content-Type": "application/octet-stream"})
        for _ in range(60):
            document, = client.get(f"/transport/knowledge/{base}/documents", headers=OPERATOR).json()
            if document["error"]:
                break
            time.sleep(0.1)
    assert "Set up an AI provider" in document["error"]  # Picked up without a separate worker.


def test_model_list_leaves_out_what_cannot_answer():
    def respond(request):
        assert request.headers["x-api-key"] == "k"
        return httpx.Response(200, json={"data": [
            {"id": "models/chat-b"}, {"id": "chat-a"}, {"id": "text-embedding-3"}, {"id": "chat-tts"}]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            return await chat_models(client, Endpoint("anthropic", "", "k", "https://ai.example/v1"))

    assert asyncio.run(run()) == ["chat-a", "chat-b"]


def test_text_is_split_at_natural_breaks_without_losing_any():
    text = "\n\n".join(f"Section {n}. " + "word " * 60 for n in range(40)) + "x" * 3000
    pieces = split_text(text)
    assert all(0 < len(piece) <= PIECE for piece in pieces)
    assert all(f"Section {n}." in "".join(pieces) for n in range(40))
    assert sum(piece.count("x") for piece in pieces) >= 3000
    assert len(pieces) < len(text) / (PIECE / 2 - OVERLAP)
    assert split_text("short") == ["short"] and split_text("  ") == []
