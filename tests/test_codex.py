"""A ChatGPT plan through Codex in its own container: the app's side, the container's shim, and jobsctl."""
import asyncio
import importlib.util
import json
import os
import stat
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

from jobhq.ai.codex import STEP_SCHEMA, CodexRunner, strict_schema
from jobhq.ai.runner import AIUnavailable, Tool, ToolRefused
from jobhq.ai.tasks import SCORE_SCHEMA
from jobhq.config import ConfigError, load
from jobhq.context import build

from .conftest import make_env

SHIM = Path(__file__).resolve().parent.parent / "deploy" / "codex" / "shim.py"
TOKEN = "t" * 40


class FakeCodex:
    """Stands in for the Codex container. `answers` are what /run returns, in order."""

    def __init__(self, signed_in=True, answers=None):
        self.signed_in, self.answers, self.prompts = signed_in, list(answers or []), []
        self.waiting, self.logouts = False, 0

    def status(self, fresh=False):
        return {"signed_in": self.signed_in, "method": "Logged in using ChatGPT" if self.signed_in else "", "error": "",
                "waiting": self.waiting}

    def login_start(self):
        self.waiting = True
        return {"url": "https://auth.openai.com/codex/device", "code": "ABCD-12345"}

    def logout(self):
        self.signed_in, self.logouts = False, self.logouts + 1
        return True

    async def run(self, prompt, schema):
        self.prompts.append((prompt, schema))
        return self.answers.pop(0)


def step(**kw):
    d = {"action": "reply", "tool": "", "arguments": "{}", "reply": "", **kw}
    return {"ok": True, "text": json.dumps(d), "usage": {"input_tokens": 10, "output_tokens": 2}}


# ------------------------------------------------------------------ schema

def test_strict_schema_meets_openai_rules():
    s = strict_schema(SCORE_SCHEMA)

    def walk(node):
        if isinstance(node, dict):
            if "properties" in node:
                assert node["additionalProperties"] is False and set(node["required"]) == set(node["properties"])
            for v in node.values():
                walk(v)
    walk(s)
    props = s["properties"]
    assert props["work_mode"]["type"] == ["string", "null"] and None in props["work_mode"]["enum"]  # was optional
    assert props["skills"]["type"] == "integer"  # was required: unchanged
    assert "additionalProperties" not in SCORE_SCHEMA  # the original isn't touched
    walk(STEP_SCHEMA)


# ------------------------------------------------------------------ runner

def test_structured_run_on_plan(ctx):
    fake = FakeCodex(answers=[{"ok": True, "text": '{"question": "Why us?", "focus": "fit"}', "usage": {"input_tokens": 5}}])
    result = asyncio.run(CodexRunner(fake, ctx.spend).run("practice_question", "SYSTEM", "PROMPT", schema={"type": "object", "properties": {
        "question": {"type": "string"}, "focus": {"type": "string"}}, "required": ["question", "focus"]}))
    assert result.ok and result.data == {"question": "Why us?", "focus": "fit"} and result.cost_usd == 0
    prompt, schema = fake.prompts[0]
    assert prompt.startswith("SYSTEM") and "<untrusted>" in prompt and prompt.endswith("PROMPT")
    assert schema["additionalProperties"] is False
    run = ctx.db.one("SELECT * FROM ai_runs ORDER BY id DESC LIMIT 1")
    assert run["model"] == "chatgpt-plan" and run["cost_usd"] == 0


def test_not_signed_in_is_a_clear_message(ctx):
    with pytest.raises(AIUnavailable, match="ChatGPT isn't signed in"):
        asyncio.run(CodexRunner(FakeCodex(signed_in=False), ctx.spend).run("test", "s", "p"))


@pytest.mark.parametrize("error, says", [("timeout", "too long"), ("unreachable", "isn't answering"),
                                         ("unexpected status 401 Unauthorized", "rejected the sign-in"),
                                         ("You've hit your usage limit", "usage limit")])
def test_errors_are_friendly(ctx, error, says):
    result = asyncio.run(CodexRunner(FakeCodex(answers=[{"ok": False, "error": error}]), ctx.spend).run("test", "s", "p"))
    assert not result.ok and says in result.error


def test_tool_loop_runs_the_apps_own_tools(ctx):
    seen = []

    def find(args):
        seen.append(args)
        return "[role 1] PM at Acme"

    def refuse(_args):
        raise ToolRefused("you can't mark a role accepted")

    tools = [Tool("find_roles", "Search roles.", {"type": "object", "properties": {"query": {"type": "string"}}}, find),
             Tool("update_role", "Change a role.", {"type": "object", "properties": {}}, refuse)]
    fake = FakeCodex(answers=[
        step(action="call_tool", tool="find_roles", arguments='{"query": "Acme"}'),
        step(action="call_tool", tool="read_file", arguments='{"path": "/data/app.db"}'),  # not one of its tools
        step(action="call_tool", tool="update_role", arguments='{"status": "accepted"}'),
        step(action="call_tool", tool="find_roles", arguments='["not", "an", "object"]'),
        step(action="reply", reply="You have one role at Acme."),
    ])
    result = asyncio.run(CodexRunner(fake, ctx.spend).run("chat", "SYSTEM", "PROMPT", tools=tools, max_turns=8))
    assert result.ok and result.text == "You have one role at Acme."
    assert seen == [{"query": "Acme"}]
    assert [c["name"] for c in result.tool_calls] == ["find_roles", "read_file", "update_role"]
    last = fake.prompts[-1][0]
    assert "[role 1] PM at Acme" in last and "Refused: there's no tool called read_file" in last
    assert "Refused: you can't mark a role accepted" in last and "weren't a JSON object" in last
    assert all(schema == STEP_SCHEMA for _, schema in fake.prompts)
    assert "find_roles: Search roles." in fake.prompts[0][0]


def test_tool_loop_stops_at_the_turn_cap(ctx):
    fake = FakeCodex(answers=[step(action="call_tool", tool="x", arguments="{}")] * 3)
    result = asyncio.run(CodexRunner(fake, ctx.spend).run("chat", "s", "p", tools=[Tool("x", "x", {}, lambda a: "ok")], max_turns=3))
    assert not result.ok and "too many steps" in result.error and len(fake.prompts) == 3


def test_tool_loop_bad_step_format(ctx):
    fake = FakeCodex(answers=[{"ok": True, "text": "not json"}])
    result = asyncio.run(CodexRunner(fake, ctx.spend).run("chat", "s", "p", tools=[Tool("x", "x", {}, lambda a: "ok")]))
    assert not result.ok and "expected format" in result.error


# ------------------------------------------------------------- app wiring

def test_settings_offer_chatgpt_only_with_a_codex_container(client, ctx):
    assert "My own ChatGPT plan" not in client.get("/settings").text
    r = client.post("/settings/claude", data={"mode": "codex_login"})
    assert ctx.claude_mode() == "api_key"  # ignored: this copy has no Codex container
    ctx.codex = FakeCodex(signed_in=False)
    assert "Sign in with ChatGPT" in client.get("/settings").text
    r = client.post("/settings/claude", data={"mode": "codex_login"})
    assert "ChatGPT plan isn't signed in" in r.headers["hx-trigger"] and ctx.claude_mode() == "api_key"
    ctx.codex.signed_in = True
    client.post("/settings/claude", data={"mode": "codex_login"})
    assert ctx.claude_mode() == "codex_login" and ctx.claude_ready() and ctx.claude_credentials() == {}
    ctx.codex = None  # container removed later: the copy falls back instead of breaking
    assert ctx.claude_mode() == "api_key"


def test_runs_go_to_codex_in_chatgpt_mode(tmp_path):
    fake = FakeCodex(answers=[{"ok": True, "text": "ready", "usage": {}}])
    c = build(load(make_env(tmp_path), scrub=False), codex=fake)
    try:
        c.settings.set("claude_mode", "codex_login")
        result = asyncio.run(c.runner.run("test", "Reply with exactly: ready", "Are you there?", max_turns=1, budget_usd=0.05))
        assert result.ok and result.text == "ready" and fake.prompts
    finally:
        c.db.close()


def test_config_checks_and_scrubs_the_codex_token(tmp_path, monkeypatch):
    with pytest.raises(ConfigError):
        load(make_env(tmp_path, JOBHQ_CODEX_URL="http://codex-me:8080", JOBHQ_CODEX_TOKEN="short"), scrub=False)
    with pytest.raises(ConfigError):
        load(make_env(tmp_path, JOBHQ_CODEX_URL="https://evil.example", JOBHQ_CODEX_TOKEN=TOKEN), scrub=False)
    assert load(make_env(tmp_path, JOBHQ_CODEX_URL="http://codex:8080", JOBHQ_CODEX_TOKEN=TOKEN), scrub=False).codex_url  # own computer
    for k, v in make_env(tmp_path, JOBHQ_CODEX_URL="http://codex-me:8080", JOBHQ_CODEX_TOKEN=TOKEN).items():
        monkeypatch.setenv(k, v)
    cfg = load()
    assert cfg.codex_url == "http://codex-me:8080" and cfg.codex_token == TOKEN and TOKEN not in repr(cfg)
    assert "JOBHQ_CODEX_TOKEN" not in os.environ


# ------------------------------------------------------------- the shim

@pytest.fixture
def shim(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location("codex_shim_under_test", SHIM)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fake = tmp_path / "codex"  # a stand-in Codex: echoes its arguments as the answer
    fake.write_text(f"""#!{sys.executable}
import json, sys
args = sys.argv[1:]
if args[:2] == ["login", "status"]:
    import os
    if os.path.exists(sys.argv[0] + ".signed-in"):
        print("Logged in using ChatGPT"); sys.exit(0)
    print("Not logged in"); sys.exit(1)
if args[:2] == ["login", "--device-auth"]:
    import subprocess, time
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])  # like the real binary under npm's wrapper
    open(sys.argv[0] + ".child", "w").write(str(child.pid))
    print("\x1b[94mhttps://auth.openai.com/codex/device\x1b[0m", flush=True)
    print("2. Enter this one-time code", flush=True)
    print("   \x1b[94mWXYZ-98765\x1b[0m", flush=True)
    time.sleep(30); sys.exit(0)
if args == ["logout"]:
    sys.exit(0)
prompt = sys.stdin.read()
out = args[args.index("--output-last-message") + 1]
open(out, "w").write(json.dumps({{"args": args, "prompt": prompt}}))
print(json.dumps({{"type": "turn.completed", "usage": {{"input_tokens": 7, "output_tokens": 3}}}}))
""")
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    (tmp_path / "codex.signed-in").touch()
    monkeypatch.setattr(module, "CODEX", str(fake))
    monkeypatch.setattr(module, "TOKEN", TOKEN)
    server = ThreadingHTTPServer(("127.0.0.1", 0), module.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield module, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def test_shim_needs_the_token(shim):
    _, url = shim
    assert httpx.get(f"{url}/status").status_code == 401
    assert httpx.get(f"{url}/status", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert httpx.post(f"{url}/run", json={"prompt": "hi"}).status_code == 401


def test_shim_runs_codex_locked_down(shim):
    module, url = shim
    auth = {"Authorization": f"Bearer {TOKEN}"}
    assert httpx.get(f"{url}/status", headers=auth).json() == {"signed_in": True, "method": "Logged in using ChatGPT"}
    r = httpx.post(f"{url}/run", headers=auth, json={"prompt": "PROMPT", "schema": {"type": "object"}}, timeout=30).json()
    assert r["ok"] and r["usage"] == {"input_tokens": 7, "output_tokens": 3}
    seen = json.loads(r["text"])
    args = seen["args"]
    assert seen["prompt"] == "PROMPT" and args[-1] == "-"  # the prompt goes on stdin, never as an argument
    for flag in ("--ephemeral", "--ignore-user-config", "--ignore-rules", "--output-schema"):
        assert flag in args
    assert args[args.index("--sandbox") + 1] == "read-only"
    disabled = {args[i + 1] for i, a in enumerate(args) if a == "--disable"}
    assert {"shell_tool", "unified_exec", "browser_use", "computer_use", "apps", "plugins"} <= disabled
    assert 'web_search="disabled"' in args and 'approval_policy="never"' in args


def test_shim_refuses_odd_requests(shim):
    _, url = shim
    auth = {"Authorization": f"Bearer {TOKEN}"}
    assert httpx.post(f"{url}/run", headers=auth, json={"prompt": 5}).status_code == 400
    assert httpx.post(f"{url}/run", headers=auth, json={"prompt": "x", "model": "gpt; rm -rf /"}).status_code == 400
    assert httpx.post(f"{url}/other", headers=auth, json={"prompt": "x"}).status_code == 404


def test_shim_reads_codex_failures(shim):
    module, _ = shim
    usage, error = module.read_events("\n".join([
        json.dumps({"type": "error", "message": "Reconnecting... 1/5"}),
        json.dumps({"type": "turn.failed", "error": {"message": "You've hit your usage limit"}}),
    ]))
    assert usage == {} and error == "You've hit your usage limit"


def test_tool_arguments_must_fit_the_schema(ctx):
    seen = []
    tools = [Tool("get_role", "One role.", {"type": "object", "properties": {"role_id": {"type": "integer"}}, "required": ["role_id"]},
                  lambda a: seen.append(a) or "role")]
    fake = FakeCodex(answers=[step(action="call_tool", tool="get_role", arguments='{"role_id": "abc"}'), step(reply="done")])
    result = asyncio.run(CodexRunner(fake, ctx.spend).run("chat", "s", "p", tools=tools))
    assert result.ok and seen == [] and "don't fit get_role's schema" in fake.prompts[-1][0]


def test_a_whole_run_has_a_time_limit(ctx, monkeypatch):
    import jobhq.ai.codex as codex_module

    class Slow(FakeCodex):
        async def run(self, prompt, schema):
            await asyncio.sleep(5)

    monkeypatch.setattr(codex_module, "RUN_LIMIT_S", 0.05)
    result = asyncio.run(CodexRunner(Slow(), ctx.spend).run("chat", "s", "p", tools=[Tool("x", "x", {}, lambda a: "ok")]))
    assert not result.ok and "too long" in result.error


def test_people_sign_in_to_chatgpt_from_settings(client, ctx):
    ctx.codex = FakeCodex(signed_in=False)
    page = client.get("/settings").text
    assert "Sign in with ChatGPT" in page and "Test the AI" in page
    r = client.post("/settings/chatgpt/login")
    assert "https://auth.openai.com/codex/device" in r.text and "ABCD-12345" in r.text and 'hx-trigger="every 5s"' in r.text
    poll = {"HX-Request": "true"}
    assert client.get("/settings/chatgpt/status", headers=poll).status_code == 204  # still waiting: keep polling
    ctx.codex.signed_in = True
    assert ctx.claude_mode() == "api_key"
    client.get("/settings/chatgpt/status", headers={"HX-Request": "", "Sec-Fetch-Site": "cross-site"})  # a link from another site
    assert ctx.claude_mode() == "api_key"
    r = client.get("/settings/chatgpt/status", headers=poll)
    assert r.headers.get("hx-refresh") == "true" and ctx.claude_mode() == "codex_login"  # switches by itself
    assert "Sign my ChatGPT plan out" in client.get("/settings").text
    client.post("/settings/chatgpt/logout")
    assert ctx.codex.logouts == 1 and ctx.claude_mode() == "api_key"


def test_a_sign_in_not_started_here_never_switches_the_ai(client, ctx):
    ctx.codex = FakeCodex(signed_in=True)  # signed in from the server, or long ago
    r = client.get("/settings/chatgpt/status", headers={"HX-Request": "true"})
    assert "choose" in r.text.lower() and ctx.claude_mode() == "api_key"


def test_a_failed_sign_out_changes_nothing(client, ctx):
    ctx.codex = FakeCodex(signed_in=True)
    ctx.settings.set("claude_mode", "codex_login")
    ctx.codex.logout = lambda: False
    r = client.post("/settings/chatgpt/logout")
    assert "couldn't be signed out" in r.headers["hx-trigger"] and ctx.claude_mode() == "codex_login"


def test_an_expired_chatgpt_code_stops_polling(client, ctx):
    ctx.codex = FakeCodex(signed_in=False)
    r = client.get("/settings/chatgpt/status")
    assert "expired" in r.text and "every 5s" not in r.text


def test_sign_in_needs_a_codex_container(client, ctx):
    r = client.post("/settings/chatgpt/login")
    assert "no ChatGPT connection" in r.headers["hx-trigger"]


def test_odd_sign_in_addresses_are_never_shown(monkeypatch):
    from jobhq.ai import codex as codex_module

    class Reply:
        def __init__(self, body):
            self.body = body

        def raise_for_status(self):
            pass

        def json(self):
            return self.body

    client = codex_module.CodexClient("http://codex-me:8080", TOKEN)
    for body in ({"url": "https://evil.example/codex/device", "code": "ABCD-12345"},
                 {"url": "https://auth.openai.com/codex/device", "code": "<script>"},
                 {"url": "javascript:alert(1)", "code": "ABCD-12345"}):
        monkeypatch.setattr(codex_module.httpx, "post", lambda *a, b=body, **k: Reply(b))
        assert client.login_start() is None


def test_shim_device_sign_in(shim):
    module, url = shim
    Path(module.CODEX + ".signed-in").unlink()  # the fake Codex starts signed out here
    auth = {"Authorization": f"Bearer {TOKEN}"}
    r = httpx.post(f"{url}/login/start", headers=auth, timeout=40)
    assert r.json() == {"url": "https://auth.openai.com/codex/device", "code": "WXYZ-98765"}
    assert httpx.get(f"{url}/status", headers=auth).json()["login"]["code"] == "WXYZ-98765"
    child = int(Path(module.CODEX + ".child").read_text())
    assert httpx.post(f"{url}/logout", headers=auth).json() == {"ok": True}
    assert module.LOGIN.waiting() is None  # signing out stops a waiting sign-in
    import time
    for _ in range(50):  # and everything it started, not just the first process
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        pytest.fail("the sign-in's child process outlived sign-out")
