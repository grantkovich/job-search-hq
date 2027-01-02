#!/usr/bin/env bash
# Job Search HQ on your own computer (Mac or Linux), at http://localhost:8000. See docs/local.md.
# local.cmd and scripts/local.ps1 do the same on Windows; keep the two in step.
#
#   scripts/local.sh setup           ask for the Google sign-in details, then start (safe to run again)
#   scripts/local.sh start | stop | status | logs
#   scripts/local.sh backup          copy everything, with its key, into ~/JobSearchHQ/backups
#   scripts/local.sh restore FOLDER  put a backup back
#   scripts/local.sh update          back up, get the latest version, restart
#   scripts/local.sh claude-login    sign in to Claude Code with your own Claude plan
#   scripts/local.sh chatgpt-login   sign in to Codex with your own ChatGPT plan (or do it in Settings)
#   scripts/local.sh uninstall       remove the app and its data from Docker (keeps ~/JobSearchHQ)
#
# Settings live in ~/JobSearchHQ/settings.env (or $JOBHQ_LOCAL_HOME), readable only by you.
# setup takes its answers from JOBHQ_GOOGLE_CLIENT_ID, JOBHQ_GOOGLE_CLIENT_SECRET, JOBHQ_OWNER_EMAIL and
# JOBHQ_TIMEZONE when they're set, without asking. JOBHQ_LOCAL_BUILD=1 builds the app from this folder
# instead of downloading the released image.
set -euo pipefail

REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
FOLDER=${JOBHQ_LOCAL_HOME:-$HOME/JobSearchHQ}
SETTINGS="$FOLDER/settings.env"
URL=http://localhost:8000
BUILT=job-search-hq:local
VOLUME=jobhq-local_data
ME="scripts/local.sh"
# shellcheck source=scripts/lib-gcp.sh
. "$REPO/scripts/lib-gcp.sh"  # ask, ask_valid, read_secret, pick_timezone: the same prompts as the cloud setup

die() { printf '\n%s\n' "$*" >&2; exit 1; }
get() { [ -f "$SETTINGS" ] && sed -n "s/^$1=//p" "$SETTINGS" | tail -1 || true; }
dc() { JOBHQ_REPO="$REPO" docker compose --project-directory "$FOLDER" --env-file "$SETTINGS" -f "$REPO/deploy/local/compose.yaml" \
  -f "$REPO/deploy/local/codex.yaml" "$@"; }
new_key() { head -c 32 /dev/urandom | base64 | tr '+/' '-_' | tr -d '=\n'; }
image() { local i; i=$(get JOBHQ_IMAGE); printf '%s' "${i:-$BUILT}"; }
running() { [ -n "$(dc ps -q --status running app 2>/dev/null)" ]; }

need_docker() {
  command -v docker >/dev/null || die "Docker isn't installed. Install it first: docs/local.md, Part 1."
  docker info >/dev/null 2>&1 || die "Docker isn't running. Open Docker Desktop (on Linux: sudo systemctl start docker), wait a minute, then try again."
  docker compose version >/dev/null 2>&1 || die "Docker Compose is missing. Install Docker Desktop, or the docker-compose-plugin package on Linux."
}
need_setup() {
  [ -f "$SETTINGS" ] || die "Run setup first:  $ME setup"
  # Copies set up before ChatGPT plans get the token between the app and its Codex container now.
  [ -n "$(get JOBHQ_CODEX_TOKEN)" ] || (umask 077; printf 'JOBHQ_CODEX_TOKEN=%s\n' "$(new_key)" >> "$SETTINGS")
}

# The released image from deploy/release.env, or nothing to build from this folder instead.
release_image() {
  local i=""
  [ "${JOBHQ_LOCAL_BUILD:-}" = 1 ] || i=$(sed -n 's/^JOBHQ_IMAGE=//p' "$REPO/deploy/release.env" | tail -1)
  [[ -z "$i" || "$i" =~ ^[a-z0-9.-]+(:[0-9]+)?/[a-z0-9._/-]+(:[A-Za-z0-9._-]{1,128}|@sha256:[0-9a-f]{64})$ ]] || die "deploy/release.env has an odd JOBHQ_IMAGE: $i"
  printf '%s' "$i"
}

fetch_image() {
  if [ -z "$(get JOBHQ_IMAGE)" ]; then
    say "Building the app from this folder. The first time takes 10 to 25 minutes, and the screen may sit still. That's normal."
    docker build -t "$BUILT" -f "$REPO/deploy/Dockerfile" "$REPO"
  else
    say "Downloading the app ($(get JOBHQ_IMAGE)). The first time takes a few minutes."
    dc pull --ignore-buildable
  fi
}

wait_ready() {
  local id state ready="" _
  for _ in $(seq 1 90); do
    id=$(dc ps -aq app)
    state=$(docker inspect --format '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}' "$id" 2>/dev/null || true)
    case "$state" in
      "running healthy") ready=1; break ;;
      exited*|dead*|restarting*) break ;;
    esac
    # The container's own check runs every 30 seconds; asking the app directly is quicker when curl is here.
    if command -v curl >/dev/null && curl -fsS -o /dev/null "$URL/healthz" 2>/dev/null; then ready=1; break; fi
    sleep 2
  done
  if [ -z "$ready" ]; then
    dc logs --tail 25 app >&2 || true
    die "Job Search HQ didn't start. The lines above say why. Fix it (often: run setup again), then run:  $ME start"
  fi
  say "Job Search HQ is running. Open $URL in Chrome or Edge."
}

cmd_setup() {
  command -v docker >/dev/null || die "Docker isn't installed. Install it first: docs/local.md, Part 1. Then run this again."
  mkdir -p "$FOLDER/backups"
  chmod 700 "$FOLDER"
  local client_id secret email tz key img
  say "Job Search HQ setup for this computer"
  cat >&2 <<EOF
Have the Google Client ID and Client secret ready (docs/local.md, Part 3). Your sign-in client's
redirect URI must be exactly:  $URL/auth/callback
Your answers are saved in $SETTINGS. Press Enter to keep a value shown in [brackets].
EOF
  client_id=${JOBHQ_GOOGLE_CLIENT_ID:-}
  [ -n "$client_id" ] || ask_valid client_id "Google Client ID" "$(get JOBHQ_GOOGLE_CLIENT_ID)" \
    '^[0-9]+-[a-z0-9]+\.apps\.googleusercontent\.com$' "Client IDs look like 1234567890-abc123.apps.googleusercontent.com. Copy it from Google's box."
  secret=${JOBHQ_GOOGLE_CLIENT_SECRET:-}
  if [ -z "$secret" ] && [ -n "$(get JOBHQ_GOOGLE_CLIENT_SECRET)" ]; then
    [ -n "$(ask "Client secret is saved. Press Enter to keep it, or type new to paste another")" ] || secret=$(get JOBHQ_GOOGLE_CLIENT_SECRET)
  fi
  [ -n "$secret" ] || read_secret secret
  email=${JOBHQ_OWNER_EMAIL:-}
  [ -n "$email" ] || ask_valid email "Your Gmail address (the Google account that signs in)" "$(get JOBHQ_OWNER_EMAIL)" \
    '^[^@[:space:]]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}$' "That isn't an email address, like pat@gmail.com."
  tz=${JOBHQ_TIMEZONE:-$(get JOBHQ_TIMEZONE)}
  if [ -z "${JOBHQ_TIMEZONE:-}" ]; then
    if [ -n "$tz" ]; then ask_valid tz "Time zone" "$tz" '^[A-Za-z_]+(/[A-Za-z0-9_+-]+)*$' "Names look like America/Chicago or Europe/London."
    else pick_timezone; tz=$TZ_NAME; fi
  fi
  key=$(get JOBHQ_SECRET)  # the key to your data: made once, never changed by setup
  [ -n "$key" ] || key=$(new_key)
  codex=$(get JOBHQ_CODEX_TOKEN)
  [ -n "$codex" ] || codex=$(new_key)
  img=$(release_image)
  (umask 077; cat > "$SETTINGS.tmp" <<EOF
# Job Search HQ on this computer. Written by $ME setup. Keep this file private:
# JOBHQ_SECRET is the key to your data, and backups need it.
JOBHQ_OWNER_EMAIL=$email
JOBHQ_BASE_URL=$URL
JOBHQ_GOOGLE_CLIENT_ID=$client_id
JOBHQ_GOOGLE_CLIENT_SECRET=$secret
JOBHQ_SECRET=$key
JOBHQ_TIMEZONE=$tz
JOBHQ_VOICE=on
JOBHQ_IMAGE=$img
JOBHQ_CODEX_TOKEN=$codex
EOF
  )
  mv "$SETTINGS.tmp" "$SETTINGS"
  unset secret
  echo "Saved." >&2
  need_docker
  fetch_image
  dc up -d
  wait_ready
  cat >&2 <<EOF
Next:
  1. Open $URL and choose "Sign in with Google", with $email.
  2. In Settings, pick Claude or ChatGPT. A ChatGPT plan signs in right there; for a Claude plan, run:  $ME claude-login
  3. Work down the Setup page in the app.
EOF
}

cmd_start() {
  need_setup; need_docker
  docker image inspect "$(image)" >/dev/null 2>&1 || fetch_image
  dc up -d
  wait_ready
}

cmd_backup() {
  need_setup; need_docker
  running || die "Job Search HQ isn't running, so it can't be backed up. Run:  $ME start"
  local made stamp
  made=$(dc exec -T app python -m jobhq.cli backup /data/backups-tmp | tail -1)
  stamp=${made##*/}
  [[ "$stamp" =~ ^[0-9]{8}-[0-9]{6}$ ]] || die "The backup didn't work: $made"
  mkdir -p "$FOLDER/backups"
  dc cp "app:$made" "$FOLDER/backups/$stamp" >/dev/null
  dc exec -T app python -c "import shutil; shutil.rmtree('/data/backups-tmp')"
  cp "$SETTINGS" "$FOLDER/backups/$stamp/settings.env"
  chmod -R go-rwx "$FOLDER/backups/$stamp"
  echo "Backed up to $FOLDER/backups/$stamp" >&2
  echo "It holds the key to your data (settings.env): keep copies somewhere private." >&2
}

cmd_restore() {
  local from="${1:-}" old new
  need_setup; need_docker
  [ -n "$from" ] && [ -f "$from/app.db" ] || die "Name a backup folder, like:  $ME restore \"$FOLDER/backups/20261205-093000\""
  from=$(cd "$from" && pwd)
  docker image inspect "$(image)" >/dev/null 2>&1 || fetch_image
  dc up --no-start
  dc stop
  # docker cp, not a shared folder: it works wherever the backup is, whatever Docker's file sharing settings.
  docker rm -f jobhq-local-restore >/dev/null 2>&1 || true
  docker create --name jobhq-local-restore --user 0 --network none -v "$VOLUME:/data" --entrypoint python "$(image)" /restore.py >/dev/null
  docker cp "$REPO/deploy/local/restore.py" jobhq-local-restore:/restore.py
  docker cp "$from" jobhq-local-restore:/restore
  if ! docker start -a jobhq-local-restore; then
    docker rm -f jobhq-local-restore >/dev/null; dc up -d
    die "The restore didn't finish (the lines above say why). Your data is as it was."
  fi
  docker rm -f jobhq-local-restore >/dev/null
  # The backup's data is locked with the key it was made with, so that key comes back too.
  new=""
  [ ! -f "$from/settings.env" ] || new=$(sed -n 's/^JOBHQ_SECRET=//p' "$from/settings.env" | tail -1)
  [[ -z "$new" || "$new" =~ ^[A-Za-z0-9_-]{43,}$ ]] || die "The key in that backup's settings.env looks wrong, so nothing was changed in settings."
  old=$(get JOBHQ_SECRET)
  if [ -n "$new" ] && [ "$new" != "$old" ]; then
    (umask 077; sed "s/^JOBHQ_SECRET=.*/JOBHQ_SECRET=$new/" "$SETTINGS" > "$SETTINGS.tmp") && mv "$SETTINGS.tmp" "$SETTINGS"
    echo "Took the backup's key into settings.env." >&2
  elif [ -z "$new" ]; then
    echo "That backup has no settings.env, so the current key is kept. If the data can't be read, the key doesn't match." >&2
  fi
  dc up -d
  wait_ready
}

cmd_update() {
  need_setup; need_docker
  if running; then cmd_backup; fi
  if [ -e "$REPO/.git" ]; then
    git -C "$REPO" pull --ff-only || die "Couldn't get the latest version with git. Your copy is unchanged."
  else
    echo "This folder isn't a git copy, so only the app is updated. docs/local.md, Updating, says how to get new commands too." >&2
  fi
  local img
  img=$(release_image)
  (umask 077; sed "s|^JOBHQ_IMAGE=.*|JOBHQ_IMAGE=$img|" "$SETTINGS" > "$SETTINGS.tmp") && mv "$SETTINGS.tmp" "$SETTINGS"
  if [ -z "$img" ]; then fetch_image; else dc pull --ignore-buildable; fi
  dc up -d
  wait_ready
  docker image prune -f >/dev/null 2>&1 || true
}

cmd_uninstall() {
  need_setup; need_docker
  cat >&2 <<EOF
This removes Job Search HQ and all its data from Docker: your profile, roles and documents.
Your folder $FOLDER (settings and backups) stays. Run backup first if you might want it back.
EOF
  [ "$(ask "Type delete to remove it")" = delete ] || die "Nothing was removed."
  dc down -v --rmi all
  echo "Removed. To remove the rest, delete $FOLDER and this job-search-hq folder." >&2
}

case "${1:-help}" in
  setup) cmd_setup ;;
  start) cmd_start ;;
  stop) need_setup; need_docker; dc stop; echo "Stopped. It stays stopped until you run:  $ME start" >&2 ;;
  status) need_setup; need_docker; dc ps; ! running || dc exec -T app python -m jobhq.cli check ;;
  logs) need_setup; need_docker; dc logs -f --tail 200 app ;;
  backup) cmd_backup ;;
  restore) cmd_restore "${2:-}" ;;
  update) cmd_update ;;
  claude-login) need_setup; need_docker; running || die "Start it first:  $ME start"; dc exec app python -m jobhq.cli claude-login ;;
  chatgpt-login) need_setup; need_docker; running || die "Start it first:  $ME start"
    echo "Codex shows a web address and a one-time code: open it, sign in to your own ChatGPT account and enter the code." >&2
    echo "Then, in Settings, choose \"My own ChatGPT plan\" and Save." >&2
    dc exec codex codex login --device-auth ;;
  uninstall) cmd_uninstall ;;
  *) sed -n '2,14p' "$0" | sed 's/^# \{0,1\}//'; [ "${1:-help}" = help ] ;;
esac
