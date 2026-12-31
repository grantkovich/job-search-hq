import asyncio
import csv
import html
import io
import json
import re
import time
import zipfile

import pytest

from jobhq import practice
from jobhq.ai.runner import AIUnavailable, Result

from .conftest import drain

PAGES = ["/", "/setup", "/settings", "/profile", "/suggestions", "/chat", "/interview", "/roles", "/roles?show=pipeline", "/roles?show=closed", "/outreach",
         "/roles/new", "/documents", "/practice", "/reminders", "/intake"]


@pytest.mark.parametrize("path", PAGES)
def test_every_page_renders_signed_in(client, path):
    response = client.get(path)
    assert response.status_code == 200, response.text[:500]
    assert "<title>" in response.text and 'name="csrf-token"' in response.text
    assert "style=" not in response.text  # the CSP blocks inline styles, so none may be used


@pytest.mark.parametrize("path", PAGES)
def test_every_page_needs_sign_in(anon, path):
    assert anon.get(path).status_code == 303


def test_today_shows_a_reconnect_banner_when_gmail_access_ended(client, ctx):
    assert "Reconnect Gmail" not in client.get("/").text
    ctx.settings.set("gmail_status", "Google ended Gmail access. Connect it again on the Setup page.")
    page = client.get("/").text
    assert "Reconnect Gmail" in page and 'href="/auth/gmail"' in page


def test_role_page_and_unknown_ids(client, ctx):
    rid = ctx.roles.create({"company": "Acme <script>", "title": "Ops"})
    page = client.get(f"/roles/{rid}")
    assert page.status_code == 200 and "Acme &lt;script&gt;" in page.text
    assert client.get("/roles/9999").status_code == 404


def test_add_role_and_score(client, ctx, runner, app):
    ctx.settings.set("claude_api_key", "sk-ant-x")
    runner.script["score"] = lambda *_: Result(ok=True, data={
        "skills": 20, "experience": 20, "level": 18, "culture": 20, "why": "Strong fit.", "unknown_tools": ["Marketo", "Looker"],
        "gates": {g: {"result": "pass", "why": "ok"} for g in ("employer", "sector", "location", "pay")}, "pay_min": 150000, "pay_max": 180000,
        "location": "Remote", "work_mode": "remote"})
    response = client.post("/roles", data={"company": "Acme", "title": "Ops Lead", "posting": "Need Marketo and Looker."})
    rid = int(response.headers["hx-redirect"].rsplit("/", 1)[1])
    asyncio.run(drain(app))
    r = ctx.roles.get(rid)
    assert r["fit_score"] == 78 and r["pay_min"] == 150000 and r["work_mode"] == "remote"
    assert {q["topic"] for q in ctx.db.all("SELECT topic FROM profile_questions")} == {"Marketo", "Looker"}
    assert ctx.roles.board()["ready"][0]["id"] == rid
    client.post("/questions/1/never")
    assert ctx.profile.skill_status("Marketo") == "never"


def test_profile_forms(client, ctx):
    assert client.post("/profile/basics", data={"name": "Pat", "pay_floor": "150k", "work_modes": ["remote", "hybrid"]}).status_code == 200
    assert ctx.profile.basics()["work_modes"] == ["remote", "hybrid"]
    assert "linkedin" in client.post("/profile/basics", data={"linkedin": "javascript:alert(1)"}).headers["hx-trigger"]
    client.post("/profile/experience", data={"company": "Acme", "title": "Lead"})
    exp = ctx.profile.experience()[0]["id"]
    client.post("/profile/facts", data={"text": "Did a thing", "experience_id": str(exp)})
    assert ctx.profile.facts(exp)[0]["text"] == "Did a thing"
    assert "doesn't exist" in client.post("/profile/facts", data={"text": "x", "experience_id": "999"}).headers["hx-trigger"]


def test_editing_a_deleted_job_is_refused_and_changes_nothing(client, ctx):
    client.post("/profile/experience", data={"company": "Acme", "title": "Lead"})
    client.post("/profile/experience", data={"company": "Globex", "title": "Manager"})
    gone = next(j["id"] for j in ctx.profile.experience() if j["company"] == "Acme")
    client.post(f"/profile/experience/{gone}/delete")
    before = ctx.profile.experience()
    response = client.post("/profile/experience", data={"id": str(gone), "company": "Acme", "title": "Director"})
    assert response.status_code == 400
    assert "no longer exists" in json.loads(response.headers["hx-trigger"])["jobhq:error"]
    assert "Job saved." not in response.headers["hx-trigger"] and "hx-refresh" not in response.headers
    assert ctx.profile.experience() == before and [j["company"] for j in before] == ["Globex"]


def test_a_refused_edit_does_not_bring_back_the_only_job(client, ctx):
    client.post("/profile/experience", data={"company": "Acme", "title": "Lead"})
    gone = ctx.profile.experience()[0]["id"]
    client.post(f"/profile/experience/{gone}/delete")
    response = client.post("/profile/experience", data={"id": str(gone), "company": "Acme", "title": "Director"})
    assert response.status_code == 400 and ctx.profile.experience() == []


def test_editing_an_existing_job_saves_even_when_nothing_changed(client, ctx):
    client.post("/profile/experience", data={"company": "Acme", "title": "Lead"})
    exp = ctx.profile.experience()[0]["id"]
    for _ in range(2):
        response = client.post("/profile/experience", data={"id": str(exp), "company": "Acme", "title": "Director"})
        assert response.status_code == 204 and "Job saved." in response.headers["hx-trigger"]
        assert [j["title"] for j in ctx.profile.experience()] == ["Director"]


def test_practice_typed_answer_is_graded(client, ctx, runner, app):
    ctx.settings.set("claude_api_key", "sk-ant-x")
    runner.script["practice_grade"] = lambda *_: Result(ok=True, data={"structure": 4, "evidence": 3, "fit": 4, "length": 5, "worked": "Clear.",
                                                                        "fix": "Add a number.", "follow_up": "How did you measure it?"})
    response = client.post("/practice/question", data={"question": "Tell me about a migration you led."})
    qid = int(response.headers["hx-redirect"].rsplit("/", 1)[1])
    client.post(f"/practice/q/{qid}/answer", data={"answer": "Um, I led the HubSpot migration, like, for 75,000 contacts in six weeks.",
                                                  "seconds": "40"})
    asyncio.run(drain(app))
    attempt = ctx.db.one("SELECT * FROM practice_attempts")
    assert attempt["total"] == 16 and attempt["fillers"] == 2 and attempt["wpm"] == 21.0
    assert "How did you measure it?" in client.get(f"/practice/q/{qid}").text


@pytest.mark.parametrize("message", [
    "Claude isn't connected yet. Add an API key in Settings, or sign in to Claude Code (see Settings).",
    "This month's AI budget is used up. Raise it in Settings, or wait until next month.",
], ids=["not-connected", "budget-used-up"])
def test_practice_grade_fails_cleanly_when_the_ai_is_unavailable(client, ctx, runner, app, message):
    def unavailable(*_):
        raise AIUnavailable(message)

    ctx.settings.set("claude_api_key", "sk-ant-x")
    runner.script["practice_grade"] = unavailable
    response = client.post("/practice/question", data={"question": "Tell me about a migration you led."})
    qid = int(response.headers["hx-redirect"].rsplit("/", 1)[1])
    client.post(f"/practice/q/{qid}/answer", data={"answer": "I led the HubSpot migration in six weeks."})
    aid = ctx.db.one("SELECT id FROM practice_attempts")["id"]

    def attempt_tag(page):
        return re.search(rf'<div id="attempt-body-{aid}"[^>]*>', page).group(0)

    before = client.get(f"/practice/q/{qid}").text
    assert "hx-get=" in attempt_tag(before) and 'hx-trigger="load delay:3s"' in attempt_tag(before)

    asyncio.run(drain(app))

    attempt = ctx.db.one("SELECT * FROM practice_attempts")
    assert attempt["status"] == "failed" and json.loads(attempt["grade"]) == {"error": message}
    after = html.unescape(client.get(f"/practice/q/{qid}").text)
    assert "hx-get" not in attempt_tag(after) and "hx-trigger" not in attempt_tag(after)
    assert "Grading…" not in after
    assert f"Grading failed: {message}" in after and "I led the HubSpot migration in six weeks." in after
    assert [j["status"] for j in ctx.db.all("SELECT status FROM jobs WHERE kind = 'grade'")] == ["done"]
    assert [c["task"] for c in runner.calls].count("practice_grade") == 1


def attempt_tag(page, aid):
    return re.search(rf'<div id="attempt-body-{aid}"[^>]*>', page).group(0)


SCORES = {"structure": 4, "evidence": 3, "fit": 4, "length": 5, "worked": "Clear.", "fix": "Add a number.", "follow_up": "And then?"}


def _crash(*_):
    raise RuntimeError("secret detail")


@pytest.mark.parametrize("grader", [
    lambda *_: Result(ok=True, data={k: v for k, v in SCORES.items() if k != "evidence"}),
    lambda *_: Result(ok=True, data={**SCORES, "fit": "great"}),
    _crash,
], ids=["missing-score", "score-not-a-number", "runner-raises"])
def test_practice_grade_fails_cleanly_when_grading_breaks(client, ctx, runner, app, grader):
    ctx.settings.set("claude_api_key", "sk-ant-x")
    runner.script["practice_grade"] = grader
    response = client.post("/practice/question", data={"question": "Tell me about a migration you led."})
    qid = int(response.headers["hx-redirect"].rsplit("/", 1)[1])
    client.post(f"/practice/q/{qid}/answer", data={"answer": "I led the HubSpot migration in six weeks."})

    asyncio.run(drain(app))

    message = "Something went wrong while grading. Submit your answer to try again."
    attempt = ctx.db.one("SELECT * FROM practice_attempts")
    assert attempt["status"] == "failed" and json.loads(attempt["grade"]) == {"error": message}
    page = html.unescape(client.get(f"/practice/q/{qid}").text)
    tag = attempt_tag(page, attempt["id"])
    assert "hx-get" not in tag and "hx-trigger" not in tag and "Grading…" not in page
    assert f"Grading failed: {message}" in page and "I led the HubSpot migration in six weeks." in page
    assert "secret detail" not in page
    assert [j["status"] for j in ctx.db.all("SELECT status FROM jobs WHERE kind = 'grade'")] == ["done"]
    assert [c["task"] for c in runner.calls].count("practice_grade") == 1


def _attempt(ctx, qid, answer, age):
    aid = practice.add_attempt(ctx, qid, answer, "typed", None)
    ctx.db.run("UPDATE practice_attempts SET at = ? WHERE id = ?", (time.time() - age, aid))
    return aid


def test_practice_page_stops_an_attempt_whose_grade_job_was_lost(client, ctx):
    qid = practice.new_question(ctx, None, "Tell me about a migration you led.", "")
    aid = _attempt(ctx, qid, "I led the HubSpot migration in six weeks.", 901)

    page = html.unescape(client.get(f"/practice/q/{qid}").text)

    assert ctx.db.one("SELECT status FROM practice_attempts WHERE id = ?", (aid,))["status"] == "failed"
    assert "Grading failed:" in page and "took too long" in page and "try again" in page.lower()
    assert "I led the HubSpot migration in six weeks." in page and "Grading…" not in page
    tag = attempt_tag(page, aid)
    assert "hx-get" not in tag and "hx-trigger" not in tag


def test_practice_time_limit_leaves_recent_and_graded_attempts_alone(client, ctx):
    qid = practice.new_question(ctx, None, "Tell me about a migration you led.", "")
    graded = _attempt(ctx, qid, "I led the HubSpot migration in six weeks.", 2000)
    ctx.db.run("UPDATE practice_attempts SET status = 'graded', grade = ?, total = 16 WHERE id = ?", (json.dumps(SCORES), graded))
    recent = _attempt(ctx, qid, "I moved the whole team to a new CRM.", 60)

    page = client.get(f"/practice/q/{qid}").text

    rows = {r["id"]: r for r in ctx.db.all("SELECT * FROM practice_attempts")}
    assert rows[recent]["status"] == "grading" and "hx-get=" in attempt_tag(page, recent)
    assert rows[graded]["status"] == "graded" and "16/20" in page and "hx-get" not in attempt_tag(page, graded)


def test_voice_is_off_unless_enabled(ctx):
    with pytest.raises(practice.VoiceError, match="turned off"):
        practice.transcribe(ctx, b"x" * 2000, "audio/webm")


def test_export_has_records_but_no_secrets(client, ctx):
    ctx.settings.set("claude_api_key", "sk-ant-supersecret")
    ctx.roles.create({"company": "=HYPERLINK(\"http://evil\")", "title": "Ops"})
    response = client.get("/export")
    z = zipfile.ZipFile(io.BytesIO(response.content))
    everything = b"".join(z.read(n) for n in z.namelist())
    assert b"sk-ant-supersecret" not in everything
    rows = list(csv.DictReader(io.StringIO(z.read("roles.csv").decode())))
    assert rows[0]["company"].startswith("'=")  # spreadsheet formula injection neutralised


def test_export_includes_certifications_and_projects(client, ctx):
    """Found by the docs pass: the new profile tables were missing from Download my data."""
    ctx.db.run("INSERT INTO certifications (name, created) VALUES ('CPR/AED', 0)")
    ctx.db.run("INSERT INTO projects (name, created) VALUES ('Food pantry inventory', 0)")
    z = zipfile.ZipFile(io.BytesIO(client.get("/export").content))
    assert "CPR/AED" in z.read("certifications.csv").decode("utf-8-sig")
    assert "Food pantry inventory" in z.read("projects.csv").decode("utf-8-sig")


def test_role_page_has_delete_button(client, ctx):
    rid = ctx.roles.create({"company": "Acme", "title": "Ops"})
    html = client.get(f"/roles/{rid}").text
    button = html.split(f'hx-post="/roles/{rid}/delete"')[1].split(">")[0]
    assert "hx-confirm=" in button and "Ops" in button
