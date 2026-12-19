"""User journey: sign in, fill in the profile, add a role, chat about it, and get a too-long message refused."""
from __future__ import annotations

import asyncio
import re
from urllib.parse import parse_qs, urlsplit

from jobhq.ai.runner import Result
from tests.conftest import BASE, drain

POSTING = ("Northwind Health is hiring a Marketing Operations Manager to run our campaign stack, own lead routing and reporting, "
           "and work with sales on pipeline quality. You will manage Marketo and Looker, build dashboards, and keep data clean. ") * 2
REPLY = "Northwind Health, Marketing Operations Manager: it is saved and waiting for your decision."


def test_set_up_profile_add_role_chat_about_it(anon, google, ctx, runner, app):
    # Sign in through the real Google routes, with Google faked.
    start = anon.get("/auth/google")
    assert start.status_code == 303
    params = {k: v[0] for k, v in parse_qs(urlsplit(start.headers["location"]).query).items()}
    google.nonce_value = params["nonce"]
    done = anon.get("/auth/callback", params={"state": params["state"], "code": "c1"})
    assert done.status_code == 303 and done.headers["location"] == "/"
    assert "__Host-jobhq=" in done.headers["set-cookie"]
    csrf = re.search(r'name="csrf-token" content="([^"]+)"', anon.get("/").text).group(1)
    headers = {"X-CSRF-Token": csrf, "Origin": BASE, "Sec-Fetch-Site": "same-origin"}

    # Fill in every required basic on the profile.
    saved = anon.post("/profile/basics", headers=headers, data={
        "name": "Pat Rivera", "email": "pat@example.com", "city": "Denver", "target_titles": "Marketing Operations Manager",
        "work_modes": ["remote", "hybrid"], "pay_floor": "150000", "summary": "Ten years running marketing operations."})
    assert saved.status_code == 200
    assert ctx.profile.missing() == []
    profile = anon.get("/profile")
    assert profile.status_code == 200 and "Pat Rivera" in profile.text

    # Add a role from a pasted posting.
    ctx.settings.set("claude_api_key", "sk-ant-placeholder")
    added = anon.post("/roles", headers=headers,
                      data={"company": "Northwind Health", "title": "Marketing Operations Manager", "posting": POSTING})
    assert added.status_code in (302, 303)
    rid = int(re.fullmatch(r"/roles/(\d+)", added.headers["location"]).group(1))
    role = ctx.roles.get(rid)
    assert role["company"] == "Northwind Health" and role["title"] == "Marketing Operations Manager" and role["status"] == "saved"
    asyncio.run(drain(app))  # scoring of the new role finishes first

    # Chat about it. The scripted AI finds the role with the app's own tool.
    def script(system, prompt, tools, schema):
        assert "What is the status of Northwind Health" in prompt
        found = tools["find_roles"].handler({"query": "Northwind Health"})
        assert f"[role {rid}]" in found
        return Result(ok=True, text=REPLY)

    runner.script["chat"] = script
    tid = int(re.search(r"/chat/(\d+)/send", anon.get("/chat").text).group(1))
    sent = anon.post(f"/chat/{tid}/send", headers=headers, data={"text": "What is the status of Northwind Health?"})
    assert sent.status_code == 200
    asyncio.run(drain(app))
    assert runner.calls[-1]["task"] == "chat"
    chat = anon.get(f"/chat?t={tid}")
    assert chat.status_code == 200
    assert "What is the status of Northwind Health?" in chat.text and REPLY in chat.text

    # A message over 6,000 characters is refused: nothing stored, the AI never called.
    rows = len(ctx.db.all("SELECT * FROM chat_messages WHERE thread_id = ?", (tid,)))
    calls = len(runner.calls)
    refused = anon.post(f"/chat/{tid}/send", headers=headers, data={"text": "x" * 6001})
    assert refused.status_code == 400
    assert "6,000" in refused.headers["hx-trigger"] and "6,001" in refused.headers["hx-trigger"]
    asyncio.run(drain(app))
    assert len(ctx.db.all("SELECT * FROM chat_messages WHERE thread_id = ?", (tid,))) == rows
    assert len(runner.calls) == calls
