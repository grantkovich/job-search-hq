"""User journey: sign in as the owner, add a role from a pasted posting, see it on Today."""
from __future__ import annotations

import asyncio
import re
from urllib.parse import parse_qs, urlsplit

from jobhq.ai.runner import Result
from tests.conftest import BASE, drain

POSTING = ("Northwind Health is hiring a Marketing Operations Manager to run our campaign stack, own lead routing and reporting, "
           "and work with sales on pipeline quality. You will manage Marketo and Looker, build dashboards, and keep data clean. ") * 2


def test_sign_in_add_role_see_it_on_today(anon, google, ctx, runner, app):
    # Sign in through the real Google routes, with Google faked.
    start = anon.get("/auth/google")
    assert start.status_code == 303
    params = {k: v[0] for k, v in parse_qs(urlsplit(start.headers["location"]).query).items()}
    assert params["state"] and params["nonce"]
    google.nonce_value = params["nonce"]
    done = anon.get("/auth/callback", params={"state": params["state"], "code": "c1"})
    assert done.status_code == 303 and done.headers["location"] == "/"
    assert "__Host-jobhq=" in done.headers["set-cookie"]

    today = anon.get("/")
    assert today.status_code == 200
    assert "No roles are ready." in today.text
    csrf = re.search(r'name="csrf-token" content="([^"]+)"', today.text).group(1)

    # Claude is connected and the AI runner is scripted.
    ctx.settings.set("claude_api_key", "sk-ant-placeholder")
    runner.script["score"] = lambda *_: Result(ok=True, data={
        "skills": 20, "experience": 20, "level": 18, "culture": 20, "why": "Strong fit.", "unknown_tools": [],
        "gates": {g: {"result": "pass", "why": "ok"} for g in ("employer", "sector", "location", "pay")},
        "pay_min": 150000, "pay_max": 180000, "location": "Remote", "work_mode": "remote"})

    # Add a role from a pasted posting, no link.
    requests_before = len(google.requests)
    added = anon.post("/roles", data={"company": "Northwind Health", "title": "Marketing Operations Manager", "posting": POSTING},
                      headers={"X-CSRF-Token": csrf, "Origin": BASE, "Sec-Fetch-Site": "same-origin"})
    assert added.status_code in (302, 303)
    location = added.headers["location"]
    assert re.fullmatch(r"/roles/\d+", location)
    rid = int(location.rsplit("/", 1)[1])
    role = ctx.roles.get(rid)
    assert role["company"] == "Northwind Health" and role["title"] == "Marketing Operations Manager"
    assert role["posting"].strip() == POSTING.strip() and role["status"] == "saved"
    assert len(google.requests) == requests_before  # nothing fetched

    # The scoring runs and the role lands on Today.
    asyncio.run(drain(app))
    assert runner.calls and runner.calls[-1]["task"] == "score"
    today = anon.get("/")
    assert today.status_code == 200
    ready = today.text.split("Ready to apply", 1)[1]
    assert "No roles are ready." not in ready.split("</section>", 1)[0]
    assert "Marketing Operations Manager" in ready and "Northwind Health" in ready and f'href="/roles/{rid}"' in ready
