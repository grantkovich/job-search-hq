import logging
import sqlite3

import pytest

from jobhq.auth import cookie_name
from jobhq.security import RateLimiter

from .test_local import local_client  # noqa: F401  (the plain-http app, shared with the local-mode tests)


def test_security_headers_on_every_response(anon):
    response = anon.get("/login")
    csp = response.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "unsafe-inline" not in csp and "frame-ancestors 'none'" in csp
    assert "img-src 'self' data:" in csp  # no outside images: AI text can't leak data through an image URL
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "max-age=31536000" in response.headers["strict-transport-security"]
    assert response.headers["cache-control"] == "no-store"
    assert "microphone=(self)" in response.headers["permissions-policy"]


HEADER_PATHS = [("client", "/no-such-page", 404), ("anon", "/static/app.css", 200),
                ("anon", "/healthz", 200), ("anon", "/login", 200)]


def _assert_protective_headers(response):
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]


@pytest.mark.parametrize("who, path, status", HEADER_PATHS)
def test_protective_headers_on_error_and_static_responses(request, who, path, status):
    response = request.getfixturevalue(who).get(path)
    assert response.status_code == status
    _assert_protective_headers(response)
    assert "max-age=31536000" in response.headers["strict-transport-security"]


@pytest.mark.parametrize("who, path, status", HEADER_PATHS)
def test_plain_http_copy_sends_protective_headers_but_no_hsts(request, who, path, status):
    # This browser is signed in, so /login answers with a redirect (204 for an HTMX request); headers must be there either way.
    response = request.getfixturevalue("local_client").get(path)
    assert response.status_code in (status, 303, 204)
    _assert_protective_headers(response)
    assert "strict-transport-security" not in response.headers


def test_static_files_can_be_cached(anon):
    response = anon.get("/static/app.css")
    assert response.status_code == 200 and response.headers.get("cache-control") != "no-store"


def test_post_without_csrf_token_is_blocked(client):
    del client.headers["X-CSRF-Token"]
    response = client.post("/reminders", data={"text": "x", "preset": "hour"})
    assert response.status_code == 403 and "security token" in response.json()["error"]


def test_post_with_wrong_csrf_token_is_blocked(client):
    client.headers["X-CSRF-Token"] = "nope"
    assert client.post("/reminders", data={"text": "x", "preset": "hour"}).status_code == 403


@pytest.mark.parametrize("headers", [
    {"Origin": "https://evil.example"},
    {"Origin": "https://sibling.example.test"},  # another copy on the same VM
    {"Sec-Fetch-Site": "cross-site"},
    {"Sec-Fetch-Site": "same-site"},
])
def test_cross_site_posts_are_blocked(client, headers):
    client.headers.update(headers)
    assert client.post("/reminders", data={"text": "x", "preset": "hour"}).status_code == 403


def test_signed_out_posts_are_blocked(anon):
    assert anon.post("/reminders", data={"text": "x"}, headers={"Origin": "https://me.example.test"}).status_code == 403


def test_signed_out_pages_redirect_to_login(anon):
    response = anon.get("/roles")
    assert response.status_code == 303 and response.headers["location"] == "/login"
    response = anon.get("/roles", headers={"HX-Request": "true"})
    assert response.status_code == 401 and response.headers["hx-redirect"] == "/login"


@pytest.fixture
def ended(anon, ctx):
    """A browser that still sends a session cookie the server no longer accepts."""
    token, session = ctx.sessions.create("pytest", "127.0.0.1")
    anon.cookies.set(cookie_name(ctx.config), token, domain="me.example.test")
    ctx.sessions.end(token)
    return anon, session


def test_ended_session_redirects_with_reason(ended):
    anon, _ = ended
    response = anon.get("/roles")
    assert response.status_code == 303 and response.headers["location"] == "/login?error=signed_out"
    response = anon.get("/roles", headers={"HX-Request": "true"})
    assert response.status_code == 401 and response.headers["hx-redirect"] == "/login?error=signed_out"


def test_ended_session_login_page_explains(ended):
    anon, _ = ended
    anon.cookies.clear()
    response = anon.get("/login?error=signed_out")
    assert response.status_code == 200 and "Your session ended" in response.text


def test_ended_session_save_keeps_page(ended):
    anon, session = ended
    response = anon.post("/profile/facts", data={"text": "x"}, headers={
        "HX-Request": "true", "Origin": "https://me.example.test", "X-CSRF-Token": session.csrf})
    assert response.status_code == 403 and response.headers["hx-reswap"] == "none"
    assert "session ended" in response.json()["error"] and "hx-redirect" not in response.headers


def test_unknown_host_header_rejected(app):
    from fastapi.testclient import TestClient
    with TestClient(app, base_url="https://attacker.example") as c:
        assert c.get("/login").status_code == 400


def test_oversized_body_rejected(client):
    response = client.post("/chat/1/send", content=b"x" * 1_100_000, headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert response.status_code == 413


def test_rate_limit():
    limiter = RateLimiter()
    results = [limiter.allow("auth", "1.2.3.4") for _ in range(25)]
    assert results.count(True) == 20 and results[-1] is False
    assert limiter.allow("auth", "5.6.7.8")


def test_sign_in_is_rate_limited(anon):
    codes = [anon.get("/auth/google").status_code for _ in range(25)]
    assert 429 in codes


def test_no_api_docs_exposed(anon):
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert anon.get(path).status_code in (303, 404)


def test_health_check_is_public_and_minimal(anon, caplog):
    with caplog.at_level(logging.WARNING, logger="jobhq"):
        response = anon.get("/healthz")
    assert response.status_code == 200 and response.json() == {"ok": True}
    assert not [r for r in caplog.records if r.name == "jobhq"]


def test_health_check_failure_is_logged_without_details(anon, ctx, caplog, monkeypatch):
    secret = "made-up-disk-detail-7f3a"

    def broken(*_args, **_kwargs):
        raise sqlite3.OperationalError(secret)

    monkeypatch.setattr(ctx.db, "value", broken)
    with caplog.at_level(logging.WARNING, logger="jobhq"):
        response = anon.get("/healthz")
    assert response.status_code == 503 and response.json() == {"ok": False}
    exposed = response.text + str(response.headers)
    assert secret not in exposed and "OperationalError" not in exposed
    records = [r for r in caplog.records if r.name == "jobhq"]
    assert len(records) == 1 and records[0].levelno >= logging.WARNING
    message = records[0].getMessage()
    assert "health check" in message.lower() and "OperationalError" in message


def test_markdown_from_ai_is_escaped():
    from jobhq.web.common import markdown
    html = str(markdown('<script>alert(1)</script> [x](javascript:alert(1)) ![i](https://evil/x.png?d=secret) [ok](https://example.com)'))
    assert "<script>" not in html
    assert 'href="javascript' not in html  # left as plain text, never a link
    assert "<img" not in html  # images are off, so nothing loads without a click
    assert 'href="https://example.com"' in html and 'rel="noopener noreferrer nofollow"' in html


SECRET_MARKERS = ("[core]", "ref: refs/", "JOBHQ_", "SECRET")


def _assert_nothing_served(response):
    assert response.status_code in (404, 401, 303)
    if response.status_code == 303:
        assert response.headers["location"].startswith("/login")
    assert not any(marker in response.text for marker in SECRET_MARKERS)


@pytest.mark.parametrize("path", ["/.git/config", "/.git/HEAD", "/.env"])
def test_git_and_env_files_are_not_served_signed_out(anon, path):
    _assert_nothing_served(anon.get(path))


@pytest.mark.parametrize("path", ["/.git/config", "/.git/HEAD", "/.env"])
def test_git_and_env_files_are_not_served_signed_in(client, path):
    response = client.get(path)
    assert response.status_code == 404
    _assert_nothing_served(response)


@pytest.fixture
def planted_env():
    """A .env one folder above the static folder, so a path that climbs out of /static would find it."""
    from jobhq.app import STATIC
    target = STATIC.parent / ".env"
    assert not target.exists()
    target.write_text("JOBHQ_SECRET=planted-marker-do-not-serve\n")
    try:
        yield "planted-marker-do-not-serve"
    finally:
        target.unlink()


def _raw_get(app, path, cookie=None):
    """Send the path exactly as written; httpx would fold '/static/../.env' into '/.env' first."""
    import asyncio
    sent = {}
    headers = [(b"host", b"me.example.test")] + ([(b"cookie", cookie.encode())] if cookie else [])
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "https",
             "path": path, "raw_path": path.encode(), "query_string": b"", "headers": headers,
             "client": ("127.0.0.1", 1), "server": ("me.example.test", 443), "root_path": ""}

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        if message["type"] == "http.response.start":
            sent["status"] = message["status"]
        elif message["type"] == "http.response.body":
            sent["body"] = sent.get("body", b"") + message.get("body", b"")

    asyncio.run(app(scope, receive, send))
    return sent


TRAVERSAL_PATHS = ["/static/../.env", "/static/%2e%2e/.env", "/static/..%2f.env", "/static/%2e%2e%2f.env"]


@pytest.mark.parametrize("path", TRAVERSAL_PATHS)
def test_static_traversal_to_env_is_refused_signed_out(app, anon, planted_env, path):
    sent = _raw_get(app, path)
    assert sent["status"] in (404, 401, 303)
    assert planted_env.encode() not in sent.get("body", b"")
    _assert_nothing_served(anon.get(path))


@pytest.mark.parametrize("path", TRAVERSAL_PATHS)
def test_static_traversal_to_env_is_refused_signed_in(app, client, planted_env, path):
    cookie = "; ".join(f"{c.name}={c.value}" for c in client.cookies.jar)
    sent = _raw_get(app, path, cookie)
    assert sent["status"] in (404, 401, 303)
    assert planted_env.encode() not in sent.get("body", b"")
    response = client.get(path)
    assert response.status_code == 404
    _assert_nothing_served(response)
    assert planted_env not in response.text
