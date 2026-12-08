# Job Search HQ on your own Windows computer, at http://localhost:8000. See docs/local.md.
# Run it through local.cmd in the job-search-hq folder (type  .\local help  in PowerShell), which gets
# past Windows' script policy. scripts/local.sh does the same on a Mac or Linux; keep the two in step.
# Windows PowerShell 5.1 and PowerShell 7 both run it. ASCII only: 5.1 misreads other characters.
param(
    [Parameter(Position = 0)][string]$Command = 'help',
    [Parameter(Position = 1)][string]$Target = ''
)

$Help = @'
  .\local setup           ask for the Google sign-in details, then start (safe to run again)
  .\local start           start it (it also starts by itself whenever Docker Desktop starts)
  .\local stop            stop it until you run start
  .\local status          is it running, and is its setup OK
  .\local logs            what it's doing (Ctrl+C to leave)
  .\local backup          copy everything, with its key, into your JobSearchHQ\backups folder
  .\local restore FOLDER  put a backup back
  .\local update          back up, get the latest version, restart
  .\local claude-login    sign in to Claude Code with your own Claude plan
  .\local chatgpt-login   sign in to Codex with your own ChatGPT plan (or do it in Settings)
  .\local uninstall       remove the app and its data from Docker (keeps your JobSearchHQ folder)
'@

# Native programs report failure through $LASTEXITCODE, which is checked after each step. 'Stop' would also
# turn Docker's progress messages on stderr into errors in Windows PowerShell 5.1.
$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'  # Invoke-WebRequest's progress bar is slow in 5.1
$Repo = Split-Path -Parent $PSScriptRoot
$Folder = if ($env:JOBHQ_LOCAL_HOME) { $env:JOBHQ_LOCAL_HOME } else { Join-Path $HOME 'JobSearchHQ' }
$Settings = Join-Path $Folder 'settings.env'
$Compose = Join-Path $Repo 'deploy\local\compose.yaml'
$Url = 'http://localhost:8000'
$Built = 'job-search-hq:local'
$Volume = 'jobhq-local_data'
$ImagePattern = '^[a-z0-9.-]+(:[0-9]+)?/[a-z0-9._/-]+(:[A-Za-z0-9._-]{1,128}|@sha256:[0-9a-f]{64})$'

function Say([string]$Text) { Write-Host ''; Write-Host $Text -ForegroundColor Cyan }
function Stop-WithMessage([string]$Text) { Write-Host ''; Write-Host $Text -ForegroundColor Yellow; exit 1 }
function Assert-Ok([string]$Text) { if ($LASTEXITCODE -ne 0) { Stop-WithMessage $Text } }

function Read-Settings {
    $values = [ordered]@{}
    if (Test-Path -LiteralPath $Settings) {
        foreach ($line in [IO.File]::ReadAllLines($Settings)) {
            if ($line -match '^([A-Z_]+)=(.*)$') { $values[$Matches[1]] = $Matches[2] }
        }
    }
    return $values
}

function Get-Setting([string]$Key) {
    $values = Read-Settings
    if ($values.Contains($Key)) { return $values[$Key] }
    return ''
}

function Write-Settings($Values) {
    $lines = @('# Job Search HQ on this computer. Written by .\local setup. Keep this file private:',
               '# JOBHQ_SECRET is the key to your data, and backups need it.')
    foreach ($key in $Values.Keys) {
        if ("$($Values[$key])" -match '[\r\n]') { Stop-WithMessage "$key can't contain a line break." }
        $lines += "$key=$($Values[$key])"
    }
    $tmp = "$Settings.tmp"
    # UTF-8 without a byte-order mark, and LF line ends: what Docker Compose reads cleanly.
    [IO.File]::WriteAllText($tmp, (($lines -join "`n") + "`n"), (New-Object Text.UTF8Encoding $false))
    Move-Item -LiteralPath $tmp -Destination $Settings -Force
}

function Invoke-Compose {
    $env:JOBHQ_REPO = $Repo  # where compose.yaml finds deploy\codex to build the Codex container
    & docker compose --project-directory $Folder --env-file $Settings -f $Compose -f (Join-Path $Repo 'deploy\local\codex.yaml') @args
}

function Get-Image {
    $image = Get-Setting 'JOBHQ_IMAGE'
    if ($image) { return $image }
    return $Built
}

function Test-Running {
    $id = Invoke-Compose ps -q --status running app 2>$null
    return [bool]$id
}

function Assert-Docker {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        Stop-WithMessage "Docker Desktop isn't installed. Install it first: docs/local.md, Part 1. Then open a new PowerShell window."
    }
    docker info *> $null
    if ($LASTEXITCODE -ne 0) {
        Stop-WithMessage "Docker Desktop isn't running. Open Docker Desktop from the Start menu, wait until it says Engine running, then try again."
    }
    $os = docker info --format '{{.OSType}}' 2>$null
    if ($os -ne 'linux') {
        Stop-WithMessage "Docker Desktop is set to Windows containers. Right-click the whale icon by the clock, choose 'Switch to Linux containers...', then try again."
    }
}

function Assert-Setup {
    if (-not (Test-Path -LiteralPath $Settings)) { Stop-WithMessage 'Run setup first:  .\local setup' }
    # Copies set up before ChatGPT plans get the token between the app and its Codex container now.
    $values = Read-Settings
    if (-not $values['JOBHQ_CODEX_TOKEN']) { $values['JOBHQ_CODEX_TOKEN'] = New-Key; Write-Settings $values }
}

# The released image from deploy\release.env, or '' to build from this folder instead.
function Get-ReleaseImage {
    if ($env:JOBHQ_LOCAL_BUILD -eq '1') { return '' }
    $image = ''
    foreach ($line in [IO.File]::ReadAllLines((Join-Path $Repo 'deploy\release.env'))) {
        if ($line -match '^JOBHQ_IMAGE=(.*)$') { $image = $Matches[1].Trim() }
    }
    if ($image -and $image -cnotmatch $ImagePattern) { Stop-WithMessage "deploy\release.env has an odd JOBHQ_IMAGE: $image" }
    return $image
}

function Get-App {
    if (-not (Get-Setting 'JOBHQ_IMAGE')) {
        Say "Building the app from this folder. The first time takes 10 to 25 minutes, and the screen may sit still. That's normal."
        docker build -t $Built -f (Join-Path $Repo 'deploy\Dockerfile') $Repo
        Assert-Ok "The build didn't finish. The lines above say why. Check your internet connection, then try again."
    } else {
        Say "Downloading the app ($(Get-Setting 'JOBHQ_IMAGE')). The first time takes a few minutes."
        Invoke-Compose pull --ignore-buildable
        Assert-Ok "The download didn't finish. Check your internet connection, then try again."
    }
}

function Start-App {
    Invoke-Compose up -d
    Assert-Ok "Docker couldn't start Job Search HQ. The lines above say why. If port 8000 is in use, close the program using it."
    for ($i = 0; $i -lt 90; $i++) {
        $id = Invoke-Compose ps -aq app 2>$null
        $state = "$(docker inspect --format '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{end}}' $id 2>$null)".Trim()
        if ($state -eq 'running healthy') { break }
        if ($state -match '^(exited|dead|restarting)') { $i = 90; break }
        try {
            $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 -Uri "$Url/healthz"
            if ($r.StatusCode -eq 200) { break }
        } catch { Start-Sleep -Seconds 2 }
    }
    if ($i -ge 90) {
        Invoke-Compose logs --tail 25 app
        Stop-WithMessage "Job Search HQ didn't start. The lines above say why. Fix it (often: run setup again), then run:  .\local start"
    }
    Say "Job Search HQ is running. Open $Url in Chrome or Edge."
}

function Read-Answer([string]$Prompt, [string]$Default) {
    $shown = if ($Default) { " [$Default]" } else { '' }
    $reply = Read-Host "$Prompt$shown"
    if ($null -eq $reply) { Stop-WithMessage 'No answer given; stopping.' }
    $reply = $reply.Trim()
    if ($reply) { return $reply }
    return $Default
}

function Read-Valid([string]$Prompt, [string]$Default, [string]$Pattern, [string]$Hint) {
    while ($true) {
        $reply = Read-Answer $Prompt $Default
        if ($reply -cmatch $Pattern) { return $reply }
        Write-Host $Hint
    }
}

function Read-Secret {
    while ($true) {
        $secure = Read-Host 'Paste the Client secret (it stays hidden as you paste, then press Enter)' -AsSecureString
        $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
        try { $reply = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr).Trim() }
        finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
        if (-not $reply) { Write-Host "Nothing was pasted. Copy the Client secret from the box Google showed."; continue }
        if (([regex]::Matches($reply, 'GOCSPX-')).Count -gt 1) { Write-Host 'That looks like the secret pasted twice. Paste it once.'; continue }
        if ($reply -match '\s') { Write-Host "That has a space in it, so it isn't just the secret. Copy only the Client secret and paste it once."; continue }
        if (-not $reply.StartsWith('GOCSPX-')) { Write-Host '(Client secrets usually start with GOCSPX-. Using what you pasted.)' }
        return $reply
    }
}

# This computer's time zone, as the name the app uses. Windows has its own names, so the US ones are mapped.
function Get-DefaultTimeZone {
    $names = @{
        'Eastern Standard Time' = 'America/New_York'; 'Central Standard Time' = 'America/Chicago'
        'Mountain Standard Time' = 'America/Denver'; 'US Mountain Standard Time' = 'America/Phoenix'
        'Pacific Standard Time' = 'America/Los_Angeles'; 'Alaskan Standard Time' = 'America/Anchorage'
        'Hawaiian Standard Time' = 'Pacific/Honolulu'; 'GMT Standard Time' = 'Europe/London'
        'W. Europe Standard Time' = 'Europe/Berlin'; 'Romance Standard Time' = 'Europe/Paris'
    }
    $id = (Get-TimeZone).Id
    if ($names.ContainsKey($id)) { return $names[$id] }
    return 'America/New_York'
}

function New-Key {
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    $rng.GetBytes($bytes)
    $rng.Dispose()
    return [Convert]::ToBase64String($bytes).Replace('+', '-').Replace('/', '_').TrimEnd('=')
}

function Invoke-Setup {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
        Stop-WithMessage "Docker Desktop isn't installed. Install it first: docs/local.md, Part 1. Then open a new PowerShell window and run this again."
    }
    New-Item -ItemType Directory -Force -Path (Join-Path $Folder 'backups') | Out-Null
    $old = Read-Settings
    Say 'Job Search HQ setup for this computer'
    Write-Host "Have the Google Client ID and Client secret ready (docs/local.md, Part 3). Your sign-in client's"
    Write-Host "redirect URI must be exactly:  $Url/auth/callback"
    Write-Host "Your answers are saved in $Settings. Press Enter to keep a value shown in [brackets]."

    $clientId = $env:JOBHQ_GOOGLE_CLIENT_ID
    if (-not $clientId) {
        $clientId = Read-Valid 'Google Client ID' $old['JOBHQ_GOOGLE_CLIENT_ID'] '^[0-9]+-[a-z0-9]+\.apps\.googleusercontent\.com$' `
            "Client IDs look like 1234567890-abc123.apps.googleusercontent.com. Copy it from Google's box."
    }
    $secret = $env:JOBHQ_GOOGLE_CLIENT_SECRET
    if (-not $secret -and $old['JOBHQ_GOOGLE_CLIENT_SECRET']) {
        if (-not (Read-Answer 'Client secret is saved. Press Enter to keep it, or type new to paste another' '')) { $secret = $old['JOBHQ_GOOGLE_CLIENT_SECRET'] }
    }
    if (-not $secret) { $secret = Read-Secret }
    $email = $env:JOBHQ_OWNER_EMAIL
    if (-not $email) {
        $email = Read-Valid 'Your Gmail address (the Google account that signs in)' $old['JOBHQ_OWNER_EMAIL'] `
            '^[^@\s]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}$' "That isn't an email address, like pat@gmail.com."
    }
    $tz = $env:JOBHQ_TIMEZONE
    if (-not $tz) {
        $default = if ($old['JOBHQ_TIMEZONE']) { $old['JOBHQ_TIMEZONE'] } else { Get-DefaultTimeZone }
        $tz = Read-Valid 'Time zone' $default '^[A-Za-z_]+(/[A-Za-z0-9_+-]+)*$' 'Names look like America/Chicago or Europe/London.'
    }
    $key = $old['JOBHQ_SECRET']  # the key to your data: made once, never changed by setup
    if (-not $key) { $key = New-Key }
    $codex = $old['JOBHQ_CODEX_TOKEN']
    if (-not $codex) { $codex = New-Key }

    Write-Settings ([ordered]@{
        JOBHQ_OWNER_EMAIL = $email; JOBHQ_BASE_URL = $Url; JOBHQ_GOOGLE_CLIENT_ID = $clientId
        JOBHQ_GOOGLE_CLIENT_SECRET = $secret; JOBHQ_SECRET = $key; JOBHQ_TIMEZONE = $tz; JOBHQ_VOICE = 'on'
        JOBHQ_IMAGE = (Get-ReleaseImage); JOBHQ_CODEX_TOKEN = $codex
    })
    $secret = $null
    Write-Host 'Saved.'
    Assert-Docker
    Get-App
    Start-App
    Write-Host 'Next:'
    Write-Host "  1. Open $Url and choose 'Sign in with Google', with $email."
    Write-Host '  2. In Settings, pick Claude or ChatGPT. A ChatGPT plan signs in right there; for a Claude plan, run:  .\local claude-login'
    Write-Host '  3. Work down the Setup page in the app.'
}

function Invoke-Backup {
    Assert-Setup; Assert-Docker
    if (-not (Test-Running)) { Stop-WithMessage "Job Search HQ isn't running, so it can't be backed up. Run:  .\local start" }
    $made = "$(Invoke-Compose exec -T app python -m jobhq.cli backup /data/backups-tmp | Select-Object -Last 1)".Trim()
    $stamp = ($made -split '/')[-1]
    if ($stamp -notmatch '^[0-9]{8}-[0-9]{6}$') { Stop-WithMessage "The backup didn't work: $made" }
    $target = Join-Path (Join-Path $Folder 'backups') $stamp
    New-Item -ItemType Directory -Force -Path (Join-Path $Folder 'backups') | Out-Null
    Invoke-Compose cp "app:$made" $target
    Assert-Ok "The backup couldn't be copied out of Docker."
    Invoke-Compose exec -T app python -c "import shutil; shutil.rmtree('/data/backups-tmp')"
    Copy-Item -LiteralPath $Settings -Destination (Join-Path $target 'settings.env')
    Write-Host "Backed up to $target"
    Write-Host 'It holds the key to your data (settings.env): keep copies somewhere private.'
}

function Invoke-Restore([string]$From) {
    Assert-Setup; Assert-Docker
    if (-not $From -or -not (Test-Path -LiteralPath (Join-Path $From 'app.db'))) {
        Stop-WithMessage "Name a backup folder, like:  .\local restore `"$Folder\backups\20261205-093000`""
    }
    $From = (Resolve-Path -LiteralPath $From).ProviderPath
    $image = Get-Image
    docker image inspect $image *> $null
    if ($LASTEXITCODE -ne 0) { Get-App }
    Invoke-Compose up --no-start
    Invoke-Compose stop
    # docker cp, not a shared folder: it works wherever the backup is, whatever Docker's file sharing settings.
    docker rm -f jobhq-local-restore *> $null
    docker create --name jobhq-local-restore --user 0 --network none -v "${Volume}:/data" --entrypoint python $image /restore.py | Out-Null
    Assert-Ok "Docker couldn't prepare the restore."
    docker cp (Join-Path $Repo 'deploy\local\restore.py') jobhq-local-restore:/restore.py
    docker cp $From jobhq-local-restore:/restore
    docker start -a jobhq-local-restore
    $ok = $LASTEXITCODE -eq 0
    docker rm -f jobhq-local-restore *> $null
    if (-not $ok) { Invoke-Compose up -d; Stop-WithMessage "The restore didn't finish (the lines above say why). Your data is as it was." }
    # The backup's data is locked with the key it was made with, so that key comes back too.
    $backupSettings = Join-Path $From 'settings.env'
    $new = ''
    if (Test-Path -LiteralPath $backupSettings) {
        foreach ($line in [IO.File]::ReadAllLines($backupSettings)) { if ($line -match '^JOBHQ_SECRET=(.*)$') { $new = $Matches[1].Trim() } }
    }
    if ($new -and $new -cnotmatch '^[A-Za-z0-9_-]{43,}$') { Stop-WithMessage "The key in that backup's settings.env looks wrong, so nothing was changed in settings." }
    $values = Read-Settings
    if ($new -and $new -ne $values['JOBHQ_SECRET']) {
        $values['JOBHQ_SECRET'] = $new
        Write-Settings $values
        Write-Host "Took the backup's key into settings.env."
    } elseif (-not $new) {
        Write-Host "That backup has no settings.env, so the current key is kept. If the data can't be read, the key doesn't match."
    }
    Start-App
}

function Invoke-Update {
    Assert-Setup; Assert-Docker
    if (Test-Running) { Invoke-Backup }
    if ((Test-Path -LiteralPath (Join-Path $Repo '.git')) -and (Get-Command git -ErrorAction SilentlyContinue)) {
        git -C $Repo pull --ff-only
        Assert-Ok "Couldn't get the latest version with git. Your copy is unchanged."
    } else {
        Write-Host "This folder isn't a git copy, so only the app is updated. docs/local.md, Updating, says how to get new commands too."
    }
    $values = Read-Settings
    $values['JOBHQ_IMAGE'] = Get-ReleaseImage
    Write-Settings $values
    Get-App
    Start-App
    docker image prune -f *> $null
}

function Invoke-Uninstall {
    Assert-Setup; Assert-Docker
    Write-Host 'This removes Job Search HQ and all its data from Docker: your profile, roles and documents.'
    Write-Host "Your folder $Folder (settings and backups) stays. Run backup first if you might want it back."
    if ((Read-Answer 'Type delete to remove it' '') -ne 'delete') { Stop-WithMessage 'Nothing was removed.' }
    Invoke-Compose down -v --rmi all
    Write-Host "Removed. To remove the rest, delete $Folder and this job-search-hq folder."
}

switch ($Command) {
    'setup' { Invoke-Setup }
    'start' {
        Assert-Setup; Assert-Docker
        docker image inspect (Get-Image) *> $null
        if ($LASTEXITCODE -ne 0) { Get-App }
        Start-App
    }
    'stop' { Assert-Setup; Assert-Docker; Invoke-Compose stop; Write-Host 'Stopped. It stays stopped until you run:  .\local start' }
    'status' {
        Assert-Setup; Assert-Docker
        Invoke-Compose ps
        if (Test-Running) { Invoke-Compose exec -T app python -m jobhq.cli check }
    }
    'logs' { Assert-Setup; Assert-Docker; Invoke-Compose logs -f --tail 200 app }
    'backup' { Invoke-Backup }
    'restore' { Invoke-Restore $Target }
    'update' { Invoke-Update }
    'claude-login' {
        Assert-Setup; Assert-Docker
        if (-not (Test-Running)) { Stop-WithMessage 'Start it first:  .\local start' }
        Invoke-Compose exec app python -m jobhq.cli claude-login
    }
    'chatgpt-login' {
        Assert-Setup; Assert-Docker
        if (-not (Test-Running)) { Stop-WithMessage 'Start it first:  .\local start' }
        Write-Host 'Codex shows a web address and a one-time code: open it, sign in to your own ChatGPT account and enter the code.'
        Write-Host "Then, in Settings, choose 'My own ChatGPT plan' and Save."
        Invoke-Compose exec codex codex login --device-auth
    }
    'uninstall' { Invoke-Uninstall }
    default {
        Write-Host 'Job Search HQ on this computer. Type these in PowerShell, in the job-search-hq folder:'
        Write-Host $Help
        if ($Command -ne 'help') { exit 1 }
    }
}
# Failures above already exited 1. These pass on the exit code of what they ran.
if ($Command -in 'status', 'logs', 'claude-login', 'chatgpt-login') { exit $LASTEXITCODE }
exit 0
