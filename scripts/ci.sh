#!/bin/sh
# The whole check, on this computer (nothing runs on GitHub Actions). Needs uv, shellcheck and Docker.
# Not covered here: local.ps1 and local.cmd on Windows; try those on a Windows machine before a release that changes them.
set -eu
cd "$(dirname "$0")/.."
UV=$(command -v uv || echo "$HOME/.local/bin/uv")

echo "== python"
"$UV" venv -q --allow-existing --python 3.12 .venv
"$UV" pip install -q --python .venv/bin/python --require-hashes --no-deps -r requirements.lock
"$UV" pip install -q --python .venv/bin/python --no-deps -e .
"$UV" pip install -q --python .venv/bin/python pytest ruff bandit pip-audit
.venv/bin/ruff check src tests
.venv/bin/bandit -q -r src -ll
.venv/bin/pip-audit --strict -r requirements.lock
.venv/bin/pytest

echo "== shell"
bash -n scripts/install.sh && bash -n scripts/bootstrap-vm.sh
shellcheck -S warning -x scripts/install.sh scripts/bootstrap-vm.sh scripts/move-to-free.sh scripts/lib-gcp.sh scripts/local.sh

docker info >/dev/null 2>&1 || colima start --cpu 4 --memory 8

echo "== jobsctl on the VM's Python (Debian 12)"
docker run --rm -v "$PWD":/w:ro -w /w debian:12 sh -c 'apt-get update -qq && apt-get install -y -qq python3-pytest >/dev/null && PYTHONDONTWRITEBYTECODE=1 python3 -m pytest tests/test_jobsctl.py --noconftest -p no:cacheprovider'

echo "== images"
docker build -q -f deploy/Dockerfile -t jobhq:scan . >/dev/null
docker build -q -t jobhq-codex:ci deploy/codex >/dev/null
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock aquasec/trivy:0.72.0 image --quiet --severity CRITICAL,HIGH --ignore-unfixed --exit-code 1 jobhq:scan

echo "== local install, end to end"
# Its last step uninstalls, which deletes the jobhq-local data volume: never run it over a real install.
if docker volume inspect jobhq-local_data >/dev/null 2>&1; then
  echo "skipped: a local Job Search HQ install exists on this computer"
else
  home=$(mktemp -d "$HOME/.jobhq-ci.XXXXXX")
  trap 'rm -rf "$home"' EXIT
  export JOBHQ_LOCAL_HOME="$home/My Folder/JobSearchHQ" JOBHQ_LOCAL_BUILD=1 JOBHQ_GOOGLE_CLIENT_ID=1234567890-ci.apps.googleusercontent.com \
    JOBHQ_GOOGLE_CLIENT_SECRET=GOCSPX-not-a-real-secret JOBHQ_OWNER_EMAIL=pat@example.com JOBHQ_TIMEZONE=America/Chicago
  scripts/local.sh setup
  curl -fsS http://localhost:8000/healthz | grep '"ok":true'
  curl -s -o /dev/null -D - http://localhost:8000/auth/google | tee "$home/headers" | grep -i '^location: https://accounts.google.com/'
  grep -q 'redirect_uri=http%3A%2F%2Flocalhost%3A8000%2Fauth%2Fcallback' "$home/headers"
  ! grep -qi 'strict-transport-security' "$home/headers"
  docker port jobhq-local-app-1 8000 | grep -qx '127.0.0.1:8000'
  scripts/local.sh status | grep 'OK: me at http://localhost:8000'
  (docker exec jobhq-local-app-1 python -m jobhq.cli claude-status || true) | grep 'not signed in'
  before=$(grep '^JOBHQ_SECRET=' "$JOBHQ_LOCAL_HOME/settings.env")
  scripts/local.sh setup
  [ "$before" = "$(grep '^JOBHQ_SECRET=' "$JOBHQ_LOCAL_HOME/settings.env")" ]
  scripts/local.sh backup
  backup=$(ls -d "$JOBHQ_LOCAL_HOME"/backups/* | tail -1)
  test -f "$backup/app.db" && test -f "$backup/settings.env"
  scripts/local.sh restore "$backup"
  curl -fsS http://localhost:8000/healthz
  scripts/local.sh stop
  ! curl -fsS http://localhost:8000/healthz
  scripts/local.sh start
  echo delete | scripts/local.sh uninstall
  ! docker volume inspect jobhq-local_data >/dev/null 2>&1
fi
echo "== all checks passed"
