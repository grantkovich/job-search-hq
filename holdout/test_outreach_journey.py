"""User journey: sign in, add a role and a contact, draft a note, mark it sent, see the follow-up reminder."""
from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit

from jobhq.ai.runner import Result
from jobhq.outreach import FOLLOW_UP_DAYS
from tests.conftest import BASE, drain

POSTING = ("Northwind Health is hiring a Marketing Operations Manager to run our campaign stack, own lead routing and reporting, "
           "and work with sales on pipeline quality. You will manage Marketo and Looker, build dashboards, and keep data clean. ") * 2
NOTE = "Hi Dana, I am applying for the Marketing Operations Manager role at Northwind and would value connecting."


def test_draft_outreach_mark_sent_and_get_a_follow_up_reminder(anon, google, ctx, runner, app):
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

    # Add a role from a pasted posting.
    ctx.settings.set("claude_api_key", "sk-ant-placeholder")
    added = anon.post("/roles", headers=headers,
                      data={"company": "Northwind Health", "title": "Marketing Operations Manager", "posting": POSTING})
    assert added.status_code in (302, 303)
    rid = int(re.fullmatch(r"/roles/(\d+)", added.headers["location"]).group(1))
    role = ctx.roles.get(rid)
    assert role["company"] == "Northwind Health" and role["title"] == "Marketing Operations Manager"
    asyncio.run(drain(app))  # scoring of the new role finishes first (no script: it may fail, which is fine here)

    # Add a contact to the role.
    person = anon.post(f"/roles/{rid}/contacts", headers=headers,
                       data={"name": "Dana Okafor", "title": "Director of Marketing", "relation": "cold"})
    assert person.status_code < 400 and "Person added." in person.headers["hx-trigger"]
    contacts = ctx.db.all("SELECT * FROM contacts WHERE role_id = ?", (rid,))
    assert len(contacts) == 1 and contacts[0]["status"] == "to_contact"
    cid = contacts[0]["id"]
    assert "Dana Okafor" in anon.get(f"/roles/{rid}").text

    # Ask for a connection note. The scripted AI writes it in the background.
    runner.script["outreach_connection_note"] = lambda *_: Result(ok=True, data={"body": NOTE})
    asked = anon.post(f"/contacts/{cid}/draft/connection_note", headers=headers)
    assert asked.status_code == 200
    asyncio.run(drain(app))
    assert runner.calls[-1]["task"] == "outreach_connection_note"
    messages = ctx.db.all("SELECT * FROM outreach_messages WHERE contact_id = ?", (cid,))
    assert len(messages) == 1 and messages[0]["body"] == NOTE and messages[0]["status"] != "sent"
    assert NOTE in anon.get(f"/roles/{rid}").text
    mid = messages[0]["id"]

    # Mark it sent.
    sent = anon.post(f"/outreach/messages/{mid}/sent", headers=headers)
    assert sent.status_code < 400
    assert "Marked sent. Follow-up reminder set for" in json.loads(sent.headers["hx-trigger"])["jobhq:toast"]
    today = datetime.now(ctx.config.tz).date()
    contact = ctx.db.one("SELECT * FROM contacts WHERE id = ?", (cid,))
    assert contact["status"] == "sent" and contact["last_contacted"] == today.isoformat()
    assert ctx.db.one("SELECT * FROM outreach_messages WHERE id = ?", (mid,))["status"] == "sent"
    events = ctx.db.all("SELECT * FROM role_events WHERE role_id = ? AND kind = 'followup'", (rid,))
    assert len(events) == 1 and "Dana Okafor" in events[0]["text"]

    # The follow-up reminder is due FOLLOW_UP_DAYS from today at 9:00.
    pending = ctx.reminders.pending()
    assert len(pending) == 1
    assert "Follow up with Dana Okafor" in pending[0]["text"] and pending[0]["role_id"] == rid
    when = today + timedelta(days=FOLLOW_UP_DAYS)
    assert pending[0]["due"] == datetime(when.year, when.month, when.day, 9, 0, tzinfo=ctx.config.tz).timestamp()
