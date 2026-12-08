"""The person's own ChatGPT plan, through Codex running in its own container.

Codex and the person's ChatGPT sign-in live in a separate container (deploy/codex), which has none of
this copy's data or keys. This module only sends it a prompt and reads back the answer, over this
person's private network, with a per-copy token. The app never sees a ChatGPT token.

Codex never gets the app's tools. For a run with tools (chat), the app asks Codex for one step at a
time, as structured output: call a tool, or reply. The app checks the step, runs the tool itself with
the same Toolbox and rules as with Claude, and sends the result back in the next prompt. So what Codex
can change is exactly what the tools allow, and nothing in a posting or email can reach further.

On a plan there's no dollar cost: the plan's own usage limits apply, as with a Claude plan.
"""
from __future__ import annotations

import asyncio
import copy
import json
import logging
import re
import time

import httpx
import jsonschema

from .runner import UNTRUSTED_RULE, AIUnavailable, Result, Runner, Tool, ToolRefused

log = logging.getLogger("jobhq.codex")
STATUS_TTL_S = 60
RUN_LIMIT_S = 600  # a whole run, every step included; well under the job queue's 900-second lease, so a job never runs twice
PLAN_MODEL = "chatgpt-plan"  # what the AI runs list shows; Codex picks the plan's own default model

NOT_SIGNED_IN = "ChatGPT isn't signed in yet. Sign in under Claude or ChatGPT in Settings."
LOGIN_URL = re.compile(r"^https://auth\.openai\.com/[A-Za-z0-9/_-]{1,100}$")
LOGIN_CODE = re.compile(r"^[A-Z0-9]{4}-[A-Z0-9]{4,6}$")

STEP_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["call_tool", "reply"]},
        "tool": {"type": "string", "description": "the tool's name when action is call_tool, otherwise empty"},
        "arguments": {"type": "string", "description": "the tool's arguments as a JSON object when action is call_tool, otherwise {}"},
        "reply": {"type": "string", "description": "your reply to the user when action is reply, otherwise empty"},
    },
    "required": ["action", "tool", "arguments", "reply"],
    "additionalProperties": False,
}


class CodexClient:
    """Talks to this copy's Codex container."""

    def __init__(self, url: str, token: str, timeout_s: float = 300):
        self.url, self._headers, self.timeout_s = url.rstrip("/"), {"Authorization": f"Bearer {token}"}, timeout_s
        self._status: tuple[float, dict] | None = None

    def status(self, fresh: bool = False) -> dict:
        """{"signed_in": bool, "method": str, "error": str}."""
        if self._status and not fresh and time.time() - self._status[0] < STATUS_TTL_S:
            return self._status[1]
        try:
            r = httpx.get(f"{self.url}/status", headers=self._headers, timeout=25)
            r.raise_for_status()
            data = r.json()
            result = {"signed_in": bool(data.get("signed_in")), "method": str(data.get("method") or "")[:60], "error": "",
                      "waiting": bool(data.get("login"))}
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("codex status failed: %s", type(exc).__name__)
            result = {"signed_in": False, "method": "", "error": "The ChatGPT connection couldn't be checked.", "waiting": False}
        self._status = (time.time(), result)
        return result

    def login_start(self) -> dict | None:
        """Start Codex's own device sign-in. Returns OpenAI's sign-in address and one-time code, checked, or None."""
        self._status = None
        try:
            r = httpx.post(f"{self.url}/login/start", headers=self._headers, timeout=45)
            r.raise_for_status()
            shown = r.json()
            url, code = str(shown.get("url", "")), str(shown.get("code", ""))
        except (httpx.HTTPError, ValueError, AttributeError) as exc:
            log.warning("codex login start failed: %s", type(exc).__name__)
            return None
        return {"url": url, "code": code} if LOGIN_URL.match(url) and LOGIN_CODE.match(code) else None

    def logout(self) -> bool:
        self._status = None
        try:
            return bool(httpx.post(f"{self.url}/logout", headers=self._headers, timeout=25).json().get("ok"))
        except (httpx.HTTPError, ValueError, AttributeError):
            return False

    async def run(self, prompt: str, schema: dict | None) -> dict:
        try:
            async with httpx.AsyncClient(timeout=self.timeout_s) as client:
                r = await client.post(f"{self.url}/run", headers=self._headers, json={"prompt": prompt, "schema": schema})
            r.raise_for_status()
            return r.json()
        except httpx.TimeoutException:
            return {"ok": False, "error": "timeout"}
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("codex run failed: %s", type(exc).__name__)
            return {"ok": False, "error": "unreachable"}


def strict_schema(schema: dict) -> dict:
    """OpenAI's structured output needs every property listed as required and no extra properties.
    A property that was optional becomes required but may be null, which the tasks already treat as missing."""
    def fix(node):
        if not isinstance(node, dict):
            return node
        if node.get("type") == "object" or "properties" in node:
            props = node.get("properties", {})
            optional = set(props) - set(node.get("required", []))
            for key, value in props.items():
                fix(value)
                if key in optional:
                    _nullable(value)
            node["required"] = list(props)
            node["additionalProperties"] = False
        if isinstance(node.get("items"), dict):
            fix(node["items"])
        return node
    return fix(copy.deepcopy(schema))


def _nullable(node: dict) -> None:
    kind = node.get("type")
    if isinstance(kind, str) and kind != "null":
        node["type"] = [kind, "null"]
    elif isinstance(kind, list) and "null" not in kind:
        node["type"] = [*kind, "null"]
    if "enum" in node and None not in node["enum"]:
        node["enum"] = [*node["enum"], None]


def friendly(error: str) -> str:
    text = error.lower()
    if text == "timeout":
        return "The AI took too long and was stopped."
    if text == "unreachable" or "couldn't start" in text:
        return "The ChatGPT connection isn't answering. Try again in a minute; if it keeps happening, whoever runs your copy can restart it."
    if "401" in text or "unauthorized" in text or "not logged in" in text or "login" in text:
        return "ChatGPT rejected the sign-in. Sign in again under Claude or ChatGPT in Settings."
    if "usage limit" in text or "rate limit" in text or "429" in text:
        return "Your ChatGPT plan's usage limit is reached for now. Try again later."
    return "The AI run failed. Try again in a minute."


class CodexRunner(Runner):
    def __init__(self, client: CodexClient, spend, max_parallel: int = 2):
        self.client, self.spend = client, spend
        self._slots = asyncio.Semaphore(max_parallel)

    async def run(self, task, system, prompt, *, tools=None, schema=None, max_turns=6, budget_usd=0.5, model=None) -> Result:
        if not self.client.status()["signed_in"]:
            raise AIUnavailable(NOT_SIGNED_IN)
        if tools and schema:
            raise ValueError("a run with tools can't also have an output schema on a ChatGPT plan")
        started = time.monotonic()
        head = f"{system}\n\n{UNTRUSTED_RULE}"
        calls: list[dict] = []
        try:
            async with asyncio.timeout(RUN_LIMIT_S), self._slots:
                if not tools:
                    out = await self.client.run(f"{head}\n\n{prompt}", strict_schema(schema) if schema else None)
                    return self._finish(task, started, out, out.get("text", ""), [], schema is not None)
                return await self._with_tools(task, started, head, prompt, tools, max_turns, calls)
        except TimeoutError:
            return self._finish(task, started, {"ok": False, "error": "timeout"}, "", calls, False)

    async def _with_tools(self, task, started, head, prompt, tools: list[Tool], max_turns: int, calls: list[dict]) -> Result:
        by_name = {t.name: t for t in tools}
        catalog = "\n".join(f"- {t.name}: {t.description}\n  arguments (JSON Schema): {json.dumps(t.schema)}" for t in tools)
        rules = ("You work one step at a time. Each answer is either one tool call (action call_tool, the tool's name, and its "
                 "arguments as a JSON object) or your final reply to the user (action reply). After a tool call you'll see its result "
                 "and can take the next step. These are your only tools:\n" + catalog)
        steps: list[str] = []
        usage: dict = {}
        for _ in range(max_turns):
            done = "\n\n".join(steps)
            text = f"{head}\n\n{rules}\n\n{prompt}" + (f"\n\nSteps you've taken so far:\n{done}" if steps else "")
            out = await self.client.run(text, STEP_SCHEMA)
            usage = _add(usage, out.get("usage"))
            if not out.get("ok"):
                return self._finish(task, started, {**out, "usage": usage}, "", calls, False)
            try:
                step = json.loads(out.get("text") or "")
                action = step["action"]
            except (ValueError, KeyError, TypeError):
                return self._finish(task, started, {"ok": False, "error": "format", "usage": usage}, "", calls, False)
            if action == "reply":
                return self._finish(task, started, {"ok": True, "usage": usage}, str(step.get("reply") or ""), calls, False)
            name = str(step.get("tool") or "")
            try:
                args = json.loads(step.get("arguments") or "{}")
            except ValueError:
                args = None
            if not isinstance(args, dict):
                steps.append(f"You called {name}, but its arguments weren't a JSON object. Nothing ran.")
                continue
            calls.append({"name": name, "input": args})
            result = await _call(by_name.get(name), name, args)
            steps.append(f"You called {name} with {json.dumps(args)}. Result:\n{result}")
        return self._finish(task, started, {"ok": False, "error": "turns", "usage": usage}, "", calls, False)

    def _finish(self, task, started, out: dict, text: str, calls: list[dict], structured: bool) -> Result:
        error = "" if out.get("ok") else _error_text(out.get("error") or "")
        data = None
        if not error and structured:
            try:
                data = json.loads(text)
            except ValueError:
                error = "The AI's answer wasn't in the expected format."
        usage = out.get("usage") or {}
        self.spend.record(task, PLAN_MODEL, 0.0, int(usage.get("input_tokens", 0) or 0), int(usage.get("output_tokens", 0) or 0),
                          not error, error, int((time.monotonic() - started) * 1000))
        return Result(ok=not error, text="" if error else text.strip(), data=data, error=error, cost_usd=0.0, tool_calls=calls)


def _error_text(error: str) -> str:
    if error == "turns":
        return "This task took too many steps and was stopped."
    if error == "format":
        return "The AI's answer wasn't in the expected format."
    return friendly(error)


async def _call(tool: Tool | None, name: str, args: dict) -> str:
    """Run one of the app's tools for Codex, with the same refusals and error handling as the Claude path."""
    if tool is None:
        return f"Refused: there's no tool called {name}."
    try:
        jsonschema.validate(args, tool.schema)  # as the Claude path does before every tool call
    except jsonschema.ValidationError as exc:
        return f"Refused: the arguments don't fit {name}'s schema: {exc.message[:200]}"
    try:
        out = tool.handler(args)
        if asyncio.iscoroutine(out):
            out = await out
        return str(out)
    except ToolRefused as exc:
        return f"Refused: {exc}"
    except Exception:  # never leak internals to the model
        log.exception("tool %s failed", name)
        return "That didn't work because of an internal error."


def _add(total: dict, more: dict | None) -> dict:
    out = dict(total)
    for key in ("input_tokens", "output_tokens"):
        out[key] = int(out.get(key, 0) or 0) + int((more or {}).get(key, 0) or 0)
    return out
