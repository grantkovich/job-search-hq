"""Google's Workspace AI Tools Addendum (effective 2027-02-01): the decision on record, and the stored-mail rules."""
import re
import time
from pathlib import Path

import httpx
import pytest

from jobhq.crypto import token_hash
from jobhq.intake import Gmail

ROOT = Path(__file__).resolve().parents[1]


def seed_mail_data(ctx):
    ctx.settings.set("gmail_refresh_token", "rt")
    ctx.settings.set("gmail_last_check", 1.0)
    ctx.settings.set("gmail_status", "old status")
    for i in range(2):
        ctx.db.run("INSERT INTO inbox_items (message_id, received, sender, subject, kind, outcome, status, created) "
                   "VALUES (?, 1, 'a@b.com', 'Hi', 'employer', 'x', 'done', 1)", (f"mid{i}aaaa",))


def test_decision_comment_is_in_intake_source():  # AC1
    text = (ROOT / "src" / "jobhq" / "intake.py").read_text()
    assert (("Decision: (a)" in text) != ("Decision: (b)" in text))
    assert re.search(r"^Reason: ", text, re.M)
    for url in ("workspace.google.com/terms/ai-tools", "developers.google.com/workspace/guides/quota-usage-tiers",
                "developers.google.com/workspace/guides/configure-mcp-servers"):
        assert url in text
    assert re.search(r"Re-read: 20\d\d-\d\d-\d\d", text)
    assert re.search(r"never[^.\n]*Scaled", text, re.I) and "Standard" in text


def test_disconnect_deletes_saved_mail_data(client, ctx, google):  # AC2
    seed_mail_data(ctx)
    role_id = ctx.roles.create({"company": "Acme", "title": "Ops"})
    r = client.post("/setup/gmail/disconnect")
    assert r.status_code < 400
    assert ctx.db.one("SELECT COUNT(*) AS n FROM inbox_items")["n"] == 0
    assert not ctx.settings.has("gmail_refresh_token")
    assert ctx.settings.get("gmail_last_check") is None
    assert not ctx.settings.get("gmail_status")
    assert any("oauth2.googleapis.com/revoke" in str(q.url) for q in google.requests)
    assert ctx.roles.get(role_id)["company"] == "Acme"


def test_disconnect_when_never_connected_is_harmless(client, ctx):  # AC2
    assert client.post("/setup/gmail/disconnect").status_code < 400


def test_revoked_access_deletes_saved_mail_data(ctx, google):  # AC3
    seed_mail_data(ctx)
    original = google.handler

    def handler(request):
        if "oauth2.googleapis.com/token" in str(request.url):
            return httpx.Response(400, json={"error": "invalid_grant"})
        return original(request)
    ctx.http = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(Exception, match="revoked"):
        Gmail(ctx).search("x")
    assert ctx.db.one("SELECT COUNT(*) AS n FROM inbox_items")["n"] == 0
    assert ctx.settings.get("gmail_last_check") is None
    assert "Connect it again" in ctx.settings.get("gmail_status")


def test_disconnect_keeps_only_fingerprints_of_handled_mail(client, ctx, google):  # HQ-240
    now = time.time()
    ctx.settings.set("gmail_refresh_token", "rt")
    ctx.settings.set("gmail_complete_check", now)
    rows = [("handledid01", now, "done"), ("expiredid02", now - 40 * 86400, "done"), ("reviewid003", now, "review")]
    for message_id, received, status in rows:
        ctx.db.run("INSERT INTO inbox_items (message_id, received, sender, subject, kind, outcome, status, created) "
                   "VALUES (?, ?, 'zebra-sender@quokka.example', 'Zebra subject', 'employer', 'Zebra outcome', ?, 1)",
                   (message_id, received, status))
    assert client.post("/setup/gmail/disconnect").status_code < 400
    stored = str(ctx.db.all("SELECT * FROM settings")).lower()
    for private in ("zebra", "quokka", "handledid01", "expiredid02", "reviewid003"):
        assert private not in stored
    assert ctx.settings.get("gmail_handled") == {token_hash("handledid01"): now}
    assert ctx.settings.get("gmail_complete_check") == now


def test_install_guide_says_stay_on_standard(): # AC4
    text = (ROOT / "docs" / "install.md").read_text()
    part = re.search(r"^## 4\..*?(?=^## )", text, re.M | re.S).group(0)
    assert "Standard" in part
    assert re.search(r"[Nn]ever[^.\n]*Scaled", part)
