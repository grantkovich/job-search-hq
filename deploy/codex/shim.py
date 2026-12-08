"""Runs Codex for one person's copy of Job Search HQ, inside its own container.

This container holds only Codex and the person's own ChatGPT sign-in (CODEX_HOME). It has none of
the app's data, keys, Gmail access or other secrets, and the app container isn't reachable from here
except through its normal web port. That isolation is the safety rule: Codex has built-in tools
(a shell, a browser and more) that new versions keep adding, and switches alone can't be trusted
to turn all of them off. So they are switched off, the sandbox is read-only, the Codex version is
pinned in the Dockerfile, and even a tool that slipped through would find nothing here but the
sign-in itself.

The app sends one prompt and gets Codex's final answer back. It never gives Codex its own tools:
for chat, the app asks Codex for one step at a time and runs the tools itself (src/jobhq/ai/codex.py).

  POST /run          {"prompt": str, "schema": object|null, "model": str|null}
                     -> {"ok": bool, "text": str, "usage": {...}, "error": str}
  GET  /status       -> {"signed_in": bool, "method": str, "login": {"url", "code"} while a sign-in is waiting}
  POST /login/start  -> {"url": str, "code": str}: starts Codex's own device sign-in and returns OpenAI's
                        sign-in address and one-time code, for the person to open and enter on their own device
  POST /logout       -> {"ok": bool}

Every request needs "Authorization: Bearer $JOBHQ_CODEX_TOKEN". Signing in is always Codex's own device
flow (`codex login --device-auth`), run here: either from the person's Settings page through /login/start,
or in a terminal with `sudo jobsctl codex-login NAME`. The person approves it on OpenAI's own site;
the sign-in it produces stays in this container. Standard library only.
"""
from __future__ import annotations

import hmac
import json
import os
import re
import signal
import subprocess  # noqa: S404 - fixed argument lists, never a shell
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CODEX = os.environ.get("JOBHQ_CODEX_CLI", "codex")
TOKEN = os.environ.get("JOBHQ_CODEX_TOKEN", "")
PORT = int(os.environ.get("JOBHQ_CODEX_PORT", "8080"))
TIMEOUT_S = 280  # under the app's own 300-second limit, so the app hears why a run stopped
MAX_BODY = 2_000_000
SLOTS = threading.BoundedSemaphore(2)
LOGIN_WAIT_S = 30  # for Codex to print the address and code
LOGIN_LIFE_S = 15 * 60  # OpenAI's codes expire after 15 minutes
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
LOGIN_URL = re.compile(r"https://auth\.openai\.com/[A-Za-z0-9/_-]+")
LOGIN_CODE = re.compile(r"\b[A-Z0-9]{4}-[A-Z0-9]{4,6}\b")

# Built-in Codex features to switch off, by their names in the pinned version (`codex features list`).
# Changing the pinned version means checking this list again.
DISABLED_FEATURES = (
    "shell_tool", "unified_exec", "shell_snapshot", "view_image", "image_generation", "browser_use", "browser_use_external",
    "in_app_browser", "computer_use", "apps", "plugins", "remote_plugin", "multi_agent", "hooks", "goals", "tool_suggest",
    "skill_mcp_dependency_install", "sleep_tool", "workspace_dependencies", "code_mode_host", "in_app_local_automation",
)


def exec_args(workdir: str, last_file: str, schema_file: str | None, model: str | None) -> list[str]:
    """The one way this container runs Codex. The app can't add or change any of these."""
    args = [CODEX, "exec", "--json", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules",
            "--sandbox", "read-only", "--cd", workdir, "-c", 'approval_policy="never"', "-c", 'web_search="disabled"']
    for feature in DISABLED_FEATURES:
        args += ["--disable", feature]
    args += ["--output-last-message", last_file]
    if schema_file:
        args += ["--output-schema", schema_file]
    if model:
        args += ["--model", model]
    return [*args, "-"]  # the prompt comes on stdin


def child_env() -> dict[str, str]:
    """Codex needs only its own folder. The token that guards this shim isn't passed on."""
    home = os.environ.get("CODEX_HOME", "/codex")
    return {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "HOME": home, "CODEX_HOME": home}


def read_events(stdout: str) -> tuple[dict, str]:
    """Codex's --json event stream -> (token usage, the error that ended the turn, if any)."""
    usage, error = {}, ""
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") == "turn.completed":
            usage = event.get("usage") or {}
        elif event.get("type") == "turn.failed":
            error = str((event.get("error") or {}).get("message") or "the turn failed")
        elif event.get("type") == "error" and not str(event.get("message", "")).startswith("Reconnecting"):
            error = str(event.get("message") or "error")
    return usage, error


def kill(proc: subprocess.Popen) -> None:
    """Stop Codex and everything it started. The `codex` command is a small Node program that runs the real one as a
    child, so killing only the first process would leave the second running. Each is started in its own group."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        pass


def run_codex(prompt: str, schema: dict | None, model: str | None) -> dict:
    with tempfile.TemporaryDirectory(prefix="run-") as tmp:
        work = Path(tmp) / "empty"
        work.mkdir()
        last = Path(tmp) / "last.txt"
        schema_file = None
        if schema is not None:
            schema_file = Path(tmp) / "schema.json"
            schema_file.write_text(json.dumps(schema))
        try:
            proc = subprocess.Popen(exec_args(str(work), str(last), str(schema_file) if schema_file else None, model),  # noqa: S603
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=child_env(),
                                    start_new_session=True)
        except OSError as exc:
            return {"ok": False, "text": "", "usage": {}, "error": f"codex couldn't start: {type(exc).__name__}"}
        try:
            stdout, stderr = proc.communicate(prompt, timeout=TIMEOUT_S)
        except subprocess.TimeoutExpired:
            kill(proc)
            return {"ok": False, "text": "", "usage": {}, "error": "timeout"}
        usage, error = read_events(stdout)
        text = last.read_text() if last.exists() else ""
        if proc.returncode != 0 and not error:
            error = (stderr.strip().splitlines() or ["codex failed"])[-1]
        ok = not error and proc.returncode == 0
        return {"ok": ok, "text": text if ok else "", "usage": usage, "error": error[:400]}


def login_status() -> dict:
    try:
        proc = subprocess.run([CODEX, "login", "status"], capture_output=True, text=True, timeout=20, env=child_env(), check=False)  # noqa: S603
    except (OSError, subprocess.TimeoutExpired):
        return {"signed_in": False, "method": "none"}
    first = (proc.stdout.strip() or proc.stderr.strip()).splitlines()
    out = {"signed_in": proc.returncode == 0, "method": (first[0] if first else "")[:60]}
    waiting = LOGIN.waiting()
    if waiting and not out["signed_in"]:
        out["login"] = waiting
    return out


class Login:
    """One device sign-in at a time: Codex's own `login --device-auth`, left running until the person approves it
    on OpenAI's site, the code expires, or a new sign-in replaces it."""

    def __init__(self):
        self.lock = threading.Lock()
        self.proc: subprocess.Popen | None = None
        self.shown: dict | None = None
        self.started = 0.0

    def waiting(self) -> dict | None:
        with self.lock:
            if self.proc and self.shown and self.proc.poll() is None and time.time() - self.started < LOGIN_LIFE_S:
                return self.shown
            return None

    def start(self) -> dict | None:
        with self.lock:  # held only to swap processes, not during the wait, so /status stays quick
            self._stop()
            proc = subprocess.Popen([CODEX, "login", "--device-auth"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,  # noqa: S603
                                    stderr=subprocess.STDOUT, text=True, env=child_env(), start_new_session=True)
            self.proc, self.shown, self.started = proc, None, time.time()
        found: dict = {}
        ready = threading.Event()

        def read():  # keeps draining Codex's output, so it never blocks on a full pipe
            for raw in proc.stdout:
                line = _ANSI.sub("", raw)
                if "url" not in found and (m := LOGIN_URL.search(line)):
                    found["url"] = m.group(0)
                elif "url" in found and "code" not in found and (m := LOGIN_CODE.search(line)):
                    found["code"] = m.group(0)
                    ready.set()
            ready.set()

        threading.Thread(target=read, daemon=True).start()
        threading.Timer(LOGIN_LIFE_S, kill, args=(proc,)).start()
        ready.wait(LOGIN_WAIT_S)
        with self.lock:
            if "code" not in found or self.proc is not proc:  # no code, or a newer sign-in or a sign-out replaced this one
                kill(proc)
                return None
            self.shown = {"url": found["url"], "code": found["code"]}
            return self.shown

    def _stop(self) -> None:
        if self.proc:
            kill(self.proc)
        self.proc, self.shown = None, None


LOGIN = Login()


def logout() -> bool:
    with LOGIN.lock:
        LOGIN._stop()
    try:
        return subprocess.run([CODEX, "logout"], capture_output=True, timeout=20, env=child_env(), check=False).returncode == 0  # noqa: S603
    except (OSError, subprocess.TimeoutExpired):
        return False


class Handler(BaseHTTPRequestHandler):
    server_version = "codex-shim"
    sys_version = ""

    def _send(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _allowed(self) -> bool:
        given = self.headers.get("Authorization", "")
        return bool(TOKEN) and hmac.compare_digest(given.encode(), f"Bearer {TOKEN}".encode())

    def do_GET(self):  # noqa: N802
        if not self._allowed():
            return self._send(401, {"error": "unauthorized"})
        if self.path == "/status":
            return self._send(200, login_status())
        return self._send(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802
        if not self._allowed():
            return self._send(401, {"error": "unauthorized"})
        if self.path == "/login/start":
            shown = LOGIN.start()
            return self._send(200, shown) if shown else self._send(502, {"error": "Codex didn't show a sign-in code"})
        if self.path == "/logout":
            return self._send(200, {"ok": logout()})
        if self.path != "/run":
            return self._send(404, {"error": "not found"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = -1
        if not 0 < length <= MAX_BODY:
            return self._send(413, {"error": "bad length"})
        try:
            body = json.loads(self.rfile.read(length))
            prompt, schema, model = body["prompt"], body.get("schema"), body.get("model")
            if not isinstance(prompt, str) or not (schema is None or isinstance(schema, dict)) \
                    or not (model is None or (isinstance(model, str) and model.replace("-", "").replace(".", "").isalnum())):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            return self._send(400, {"error": "bad request"})
        if not SLOTS.acquire(timeout=TIMEOUT_S):
            return self._send(503, {"error": "busy"})
        try:
            return self._send(200, run_codex(prompt, schema, model))
        finally:
            SLOTS.release()

    def log_message(self, fmt, *args):  # one short line per request, never a body
        print(f"{self.command} {self.path} {args[1] if len(args) > 1 else ''}", flush=True)


if __name__ == "__main__":
    if len(TOKEN) < 32:
        raise SystemExit("JOBHQ_CODEX_TOKEN is missing or too short")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()  # noqa: S104 - reachable only on this person's own network
