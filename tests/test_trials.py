import json
from datetime import date, datetime, timedelta

import pytest

from jobhq import trials


def app_today(ctx):
    """Today in the app's time zone, the day trials counts from. The machine's own date differs for part of each day (CI runs in UTC)."""
    return datetime.now(ctx.config.tz).date()


def test_trial_dates_and_reminders(ctx):
    start = (app_today(ctx) - timedelta(days=20)).isoformat()
    result = trials.save(ctx, "gcp", start)
    assert result["end"] == (app_today(ctx) + timedelta(days=70)).isoformat() and result["reminders"] == 2
    texts = [r["text"] for r in ctx.reminders.pending()]
    assert all("Google Cloud free trial ends" in t and len(t) <= 200 for t in texts)
    gcp = next(t for t in trials.get(ctx) if t["name"] == "gcp")
    assert gcp["left"] == 70


def test_saving_again_replaces_the_reminders(ctx):
    trials.save(ctx, "linkedin", app_today(ctx).isoformat())
    trials.save(ctx, "linkedin", app_today(ctx).isoformat(), 14)
    assert len(ctx.reminders.pending()) == 2
    trials.save(ctx, "linkedin", "")
    assert ctx.reminders.pending() == [] and next(t for t in trials.get(ctx) if t["name"] == "linkedin")["start"] == ""


def test_past_warning_days_are_skipped(ctx):
    start = (app_today(ctx) - timedelta(days=28)).isoformat()  # LinkedIn ends in 2 days: the 5-day warning has passed
    assert trials.save(ctx, "linkedin", start)["reminders"] == 1


@pytest.mark.parametrize("start, days", [("soon", None), (date.today().isoformat(), "x"), (date.today().isoformat(), 0),
                                         ((date.today() + timedelta(days=90)).isoformat(), None)])
def test_bad_input(ctx, start, days):
    with pytest.raises(trials.TrialError):
        trials.save(ctx, "gcp", start, days)


def test_setup_form_and_today_banner(client, ctx):
    r = client.post("/setup/trials", data={"name": "gcp", "start": (app_today(ctx) - timedelta(days=85)).isoformat(), "days": "90"})
    assert r.status_code == 204 and "1 reminder set" in r.headers["hx-trigger"]
    assert "5 days left" in client.get("/").text
    assert "Ends" in client.get("/setup").text
    assert "Use a date" in client.post("/setup/trials", data={"name": "gcp", "start": "nope"}).headers["hx-trigger"]


def save_gcp(client, ctx, days_ago, length=90):
    """Post the Setup form for a Google Cloud trial begun `days_ago` days ago; return the toast and the end date."""
    start = app_today(ctx) - timedelta(days=days_ago)
    r = client.post("/setup/trials", data={"name": "gcp", "start": start.isoformat(), "days": str(length)})
    assert r.status_code == 204
    assert ctx.settings.get("trial_gcp_start") == start.isoformat()
    return json.loads(r.headers["hx-trigger"])["jobhq:toast"], (start + timedelta(days=length)).isoformat()


def test_toast_for_one_reminder(client, ctx):
    toast, end = save_gcp(client, ctx, 85)
    assert end in toast and "1 reminder set" in toast and "1 reminders" not in toast
    assert len(ctx.reminders.pending()) == 1


def test_toast_when_warning_days_have_passed(client, ctx):
    toast, end = save_gcp(client, ctx, 88)
    assert end in toast and "no reminders set" in toast.lower() and "already passed" in toast
    assert "0 reminders" not in toast
    assert ctx.reminders.pending() == []


def test_toast_for_two_reminders(client, ctx):
    toast, end = save_gcp(client, ctx, 20)
    assert end in toast and "2 reminders set" in toast
    assert len(ctx.reminders.pending()) == 2


def test_toast_when_warnings_are_over_a_year_away(client, ctx):
    toast, end = save_gcp(client, ctx, 0, 400)
    assert end in toast and "no reminders set" in toast.lower() and "more than a year away" in toast
    assert "passed" not in toast and "0 reminders" not in toast
    assert ctx.reminders.pending() == []
