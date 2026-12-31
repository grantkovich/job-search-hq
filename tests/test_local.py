"""Job Search HQ on your own computer (docs/local.md): the app's local mode, the restore helper, the compose
file, and scripts/local.sh's setup against a stand-in for Docker. CI runs the real thing in Docker too."""
import errno
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from jobhq.config import load
from jobhq.context import build

from .conftest import FakeClaudeCode, make_env

REPO = Path(__file__).resolve().parents[1]
LOCAL = "http://localhost:8000"


@pytest.fixture
def local_client(tmp_path, runner, google):
    cfg = load(make_env(tmp_path, JOBHQ_BASE_URL=LOCAL, JOBHQ_LOCAL="on"), scrub=False)
    ctx = build(cfg, runner=runner, http=httpx.Client(transport=httpx.MockTransport(google.handler)),
                push_sender=lambda *_: None, claude_code=FakeClaudeCode(tmp_path))
    from jobhq.app import create_app
    token, session = ctx.sessions.create("pytest", "127.0.0.1")
    with TestClient(create_app(ctx, run_worker=False), base_url=LOCAL, follow_redirects=False) as c:
        c.cookies.set("jobhq", token, domain="localhost.local")
        c.headers.update({"X-CSRF-Token": session.csrf, "Origin": LOCAL, "Sec-Fetch-Site": "same-origin", "HX-Request": "true"})
        yield c
    ctx.db.close()


@pytest.mark.parametrize("value, local", [(None, False), ("", False), ("on", True), ("1", True), ("off", False)])
def test_local_mode_is_off_unless_asked_for(tmp_path, value, local):
    extra = {} if value is None else {"JOBHQ_LOCAL": value}
    assert load(make_env(tmp_path, **extra), scrub=False).local is local


def test_local_pages_give_this_computers_commands(local_client):
    settings = local_client.get("/settings").text
    assert "local claude-login" in settings and "scripts/local.sh claude-login" in settings and "sudo jobsctl" not in settings
    setup = local_client.get("/setup").text
    assert "Running it on this computer" in setup and f"{LOCAL}/auth/callback" in setup
    assert "Google Cloud free trial" not in setup and "move-to-free" not in setup and "LinkedIn Premium trial" in setup
    r = local_client.post("/settings/claude", data={"mode": "claude_login"})
    assert "on this computer" in json.loads(r.headers["hx-trigger"])["jobhq:error"]


def test_local_sign_in_uses_plain_cookies_and_no_hsts(local_client):
    r = local_client.get("/auth/google")
    assert "redirect_uri=http%3A%2F%2Flocalhost%3A8000%2Fauth%2Fcallback" in r.headers["location"]
    assert "Secure" not in r.headers["set-cookie"] and "strict-transport-security" not in r.headers


def test_server_pages_are_unchanged(client):
    assert "sudo jobsctl claude-login me" in client.get("/settings").text
    setup = client.get("/setup").text
    assert "Google Cloud free trial" in setup and "For whoever runs your server" in setup and "Running it on this computer" not in setup


@pytest.mark.parametrize("local", [False, True])
def test_forwarded_headers_are_trusted_only_behind_caddy(tmp_path, monkeypatch, local):
    import uvicorn

    from jobhq import cli
    seen = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **kw: seen.update(kw))
    for key, value in make_env(tmp_path, **({"JOBHQ_LOCAL": "on", "JOBHQ_BASE_URL": LOCAL} if local else {})).items():
        monkeypatch.setenv(key, value)
    assert cli.main(["serve"]) == 0
    assert seen["proxy_headers"] is (not local)


def _restore_module():
    sys.path.insert(0, str(REPO / "deploy" / "local"))
    try:
        import restore
    finally:
        sys.path.pop(0)
    return restore


def test_restore_swaps_in_the_backup_and_keeps_what_it_replaced(tmp_path):
    restore = _restore_module()
    data, backup = tmp_path / "data", tmp_path / "backup"
    (data / "files").mkdir(parents=True)
    (data / "app.db").write_text("current")
    (data / "app.db-wal").write_text("wal")
    (data / "work").mkdir()
    (backup / "files").mkdir(parents=True)
    (backup / "app.db").write_text("backed up")
    (backup / "files" / "resume.pdf").write_text("pdf")
    kept = restore.restore(data, backup)
    assert (data / "app.db").read_text() == "backed up" and (data / "files" / "resume.pdf").read_text() == "pdf"
    assert not (data / "app.db-wal").exists() and (data / "work").is_dir()  # the Claude sign-in in work/ stays
    assert (kept / "app.db").read_text() == "current" and (kept / "app.db-wal").exists()


def _tree(folder: Path) -> dict:
    return {p.relative_to(folder).as_posix(): p.read_bytes() if p.is_file() else None for p in folder.rglob("*")}


def _old_data_and_backup(tmp_path):
    data, backup = tmp_path / "data", tmp_path / "backup"
    (data / "files").mkdir(parents=True)
    (data / "work").mkdir()
    for name in ("app.db", "app.db-wal", "app.db-shm", "files/old.pdf"):
        (data / name).write_text(f"current {name}")
    (backup / "files").mkdir(parents=True)
    (backup / "app.db").write_text("backed up")
    (backup / "files" / "resume.pdf").write_text("pdf")
    return data, backup


def _disk_full():
    raise OSError(errno.ENOSPC, "No space left on device")


def _assert_restore_fails_and_changes_nothing(restore, data, backup):
    before = _tree(data)
    with pytest.raises(OSError) as failed:
        restore.restore(data, backup)
    assert failed.value.errno == errno.ENOSPC
    assert _tree(data) == before  # the originals are back, with no partial copy and no replaced-* folder


def test_restore_puts_the_old_data_back_when_copying_documents_fails(tmp_path, monkeypatch):
    restore = _restore_module()
    data, backup = _old_data_and_backup(tmp_path)

    def partial(source, target, *args, **kwargs):
        assert (data / "app.db").read_text() == "backed up"
        target.mkdir()
        (target / "resume.pdf").write_text("p")
        _disk_full()

    monkeypatch.setattr(restore.shutil, "copytree", partial)
    _assert_restore_fails_and_changes_nothing(restore, data, backup)


def test_restore_puts_the_old_data_back_when_copying_the_database_fails(tmp_path, monkeypatch):
    restore = _restore_module()
    data, backup = _old_data_and_backup(tmp_path)

    def partial(source, target, *args, **kwargs):
        target.write_text("back")
        _disk_full()

    monkeypatch.setattr(restore.shutil, "copyfile", partial)
    _assert_restore_fails_and_changes_nothing(restore, data, backup)


def test_restore_keeps_the_originals_and_raises_when_setting_them_aside_fails(tmp_path, monkeypatch):
    restore = _restore_module()
    data, backup = _old_data_and_backup(tmp_path)
    rename = Path.rename

    def fail_on_the_third(path, target):
        if path == data / "app.db-shm":
            _disk_full()
        return rename(path, target)

    monkeypatch.setattr(Path, "rename", fail_on_the_third)
    _assert_restore_fails_and_changes_nothing(restore, data, backup)


def test_restore_refuses_a_folder_that_isnt_a_backup(tmp_path):
    restore = _restore_module()
    (tmp_path / "data").mkdir()
    with pytest.raises(SystemExit, match="isn't a Job Search HQ backup"):
        restore.restore(tmp_path / "data", tmp_path)


def test_compose_keeps_the_copy_on_this_computer_and_hardened():
    app = yaml.safe_load((REPO / "deploy/local/compose.yaml").read_text())["services"]["app"]
    assert app["ports"] == ["127.0.0.1:8000:8000"]
    assert app["read_only"] and app["cap_drop"] == ["ALL"] and "no-new-privileges:true" in app["security_opt"]
    assert app["user"] == "10001:10001" and app["environment"]["JOBHQ_LOCAL"] == "on" and app["volumes"] == ["data:/data"]


def test_line_ends_are_pinned_for_windows():
    rules = (REPO / ".gitattributes").read_text()
    assert "*.sh text eol=lf" in rules and "*.ps1 text eol=crlf" in rules and "*.cmd text eol=crlf" in rules
    assert all(ord(ch) < 128 for ch in (REPO / "scripts/local.ps1").read_text())  # Windows PowerShell 5.1 misreads others


# A stand-in for docker: every command works, and the app reports healthy at once.
FAKE_DOCKER = """#!/bin/sh
echo "$*" >> "$FAKE_DOCKER_LOG"
case "$1" in
  info) [ "$2" = --format ] && echo linux ;;
  inspect) echo "running healthy" ;;
esac
exit 0
"""


@pytest.fixture
def local_sh(tmp_path):
    if not shutil.which("bash"):
        pytest.skip("needs bash")
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "docker").write_text(FAKE_DOCKER)
    (bin_dir / "docker").chmod(0o755)
    folder = tmp_path / "My Folder" / "JobSearchHQ"  # a space, as in many home folders
    env = {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "HOME": str(tmp_path), "JOBHQ_LOCAL_HOME": str(folder),
           "FAKE_DOCKER_LOG": str(tmp_path / "docker.log"), "JOBHQ_GOOGLE_CLIENT_ID": "1234567890-abc.apps.googleusercontent.com",
           "JOBHQ_GOOGLE_CLIENT_SECRET": "GOCSPX-test", "JOBHQ_OWNER_EMAIL": "pat@example.com", "JOBHQ_TIMEZONE": "America/Chicago"}

    def run(*args, **extra):
        return subprocess.run(["bash", str(REPO / "scripts/local.sh"), *args], env={**env, **extra}, capture_output=True, text=True,
                              timeout=60, stdin=subprocess.DEVNULL)
    run.folder, run.log = folder, tmp_path / "docker.log"
    return run


def _settings(folder: Path) -> dict:
    return dict(line.split("=", 1) for line in (folder / "settings.env").read_text().splitlines() if line and not line.startswith("#"))


def test_local_sh_setup_writes_private_settings_and_keeps_the_key(local_sh):
    first = local_sh("setup")
    assert first.returncode == 0, first.stderr
    values = _settings(local_sh.folder)
    assert values["JOBHQ_BASE_URL"] == LOCAL and values["JOBHQ_OWNER_EMAIL"] == "pat@example.com"
    assert values["JOBHQ_IMAGE"].startswith("ghcr.io/") and len(values["JOBHQ_SECRET"]) == 43
    assert stat.S_IMODE((local_sh.folder / "settings.env").stat().st_mode) == 0o600
    load({**values, "JOBHQ_DATA_DIR": "/tmp"}, scrub=False)  # the app accepts what setup wrote
    again = local_sh("setup", JOBHQ_OWNER_EMAIL="sam@example.com", JOBHQ_LOCAL_BUILD="1")
    assert again.returncode == 0, again.stderr
    after = _settings(local_sh.folder)
    assert after["JOBHQ_SECRET"] == values["JOBHQ_SECRET"] and after["JOBHQ_OWNER_EMAIL"] == "sam@example.com"
    assert after["JOBHQ_IMAGE"] == "" and "build -t job-search-hq:local" in local_sh.log.read_text()


def test_local_sh_needs_setup_and_answers(local_sh):
    assert "Run setup first" in local_sh("start").stderr
    r = local_sh("setup", JOBHQ_GOOGLE_CLIENT_ID="")  # no answer on stdin: stops instead of looping
    assert r.returncode != 0 and not (local_sh.folder / "settings.env").exists()
    assert local_sh("help").returncode == 0 and local_sh("nonsense").returncode == 1


def _set_up_then_restore(local_sh, tmp_path, key=None):
    """Set up, then restore a backup holding app.db, and settings.env too when it has a key."""
    assert local_sh("setup").returncode == 0
    before = _settings(local_sh.folder)
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "app.db").write_text("backed up")
    if key:
        (backup / "settings.env").write_text(f"JOBHQ_SECRET={key}\n")
    local_sh.log.write_text("")  # setup ran `up -d` too
    return before, local_sh("restore", str(backup))


def _assert_started_after_restoring(log: Path):
    calls = log.read_text().splitlines()
    restored = calls.index("start -a jobhq-local-restore")
    assert any(c.startswith("compose ") and c.endswith(" up -d") for c in calls[restored + 1:]), calls


def test_local_sh_restore_without_settings_env_keeps_the_key(local_sh, tmp_path):
    before, r = _set_up_then_restore(local_sh, tmp_path)
    assert r.returncode == 0, r.stderr
    assert "the current key is kept" in r.stderr
    assert _settings(local_sh.folder) == before
    _assert_started_after_restoring(local_sh.log)


def test_local_sh_restore_takes_the_backups_key(local_sh, tmp_path):
    key = "placeholder-key-".ljust(43, "x")
    before, r = _set_up_then_restore(local_sh, tmp_path, key)
    assert r.returncode == 0, r.stderr
    assert "Took the backup's key" in r.stderr
    assert _settings(local_sh.folder) == {**before, "JOBHQ_SECRET": key}
    _assert_started_after_restoring(local_sh.log)


def test_local_codex_container_holds_only_its_token():
    base = yaml.safe_load((REPO / "deploy/local/compose.yaml").read_text())
    assert "codex" not in base["services"] and "JOBHQ_CODEX_URL" not in base["services"]["app"]["environment"]
    for service in base["services"].values():  # an older script, mid-update, must be able to use the base file alone
        assert "${" not in json.dumps(service).replace("${JOBHQ_IMAGE", "").replace("${JOBHQ_TIMEZONE", "")
    services = yaml.safe_load((REPO / "deploy/local/codex.yaml").read_text())["services"]
    codex, app = services["codex"], services["app"]
    assert app["environment"]["JOBHQ_CODEX_URL"] == "http://codex:8080"
    assert "ports" not in codex and "env_file" not in codex  # never settings.env, which holds the data key
    assert list(codex["environment"]) == ["JOBHQ_CODEX_TOKEN"] and codex["volumes"] == ["codex:/codex"]
    assert codex["read_only"] and codex["cap_drop"] == ["ALL"] and codex["user"] == "10002:10002"


def test_local_sh_adds_the_chatgpt_token_and_keeps_it(local_sh):
    assert local_sh("setup").returncode == 0
    token = _settings(local_sh.folder)["JOBHQ_CODEX_TOKEN"]
    assert len(token) == 43
    load({**_settings(local_sh.folder), "JOBHQ_DATA_DIR": "/tmp", "JOBHQ_CODEX_URL": "http://codex:8080"}, scrub=False)
    assert local_sh("setup").returncode == 0 and _settings(local_sh.folder)["JOBHQ_CODEX_TOKEN"] == token
    path = local_sh.folder / "settings.env"  # a copy set up before ChatGPT plans
    path.write_text("".join(line + "\n" for line in path.read_text().splitlines() if not line.startswith("JOBHQ_CODEX_TOKEN=")))
    local_sh("stop")
    assert len(_settings(local_sh.folder)["JOBHQ_CODEX_TOKEN"]) == 43
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
