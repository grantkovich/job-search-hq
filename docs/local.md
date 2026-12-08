# Run it on your own computer

This guide sets up Job Search HQ on one Windows PC, Mac or Linux computer, for one person. There's no server to rent and no web address to buy. It opens at `http://localhost:8000` on that computer only.

It uses two free things: **Docker Desktop**, which runs the app, and a **Google Cloud project**, which gives you the "Sign in with Google" button and Gmail reading. The Google part needs no card and no free trial.

**Windows comes first.** Mac and Linux differences are at the end of each part, under **On a Mac** and **On Linux**.

**Know the limits before you start:**
- **It only works while that computer is on, awake and running Docker Desktop.** Reminders, the morning summary and new jobs from Gmail wait until it's on again.
- **Phones and other computers can't reach it.** It's for the computer it's installed on. For phones too, use [a cloud server](install.md) instead.
- **Google asks you to reconnect Gmail every 7 days,** as on a server. It's one click on Today.
- **Claude:** you need your own Claude Pro or Max plan ($20 a month for Pro) or an Anthropic API key.

**Contents**
1. [Check your computer](#1-check-your-computer)
2. [Install Docker Desktop and Git](#2-install-docker-desktop-and-git)
3. [Set up Google sign-in](#3-set-up-google-sign-in)
4. [Run the setup](#4-run-the-setup)
5. [Sign in and connect Gmail](#5-sign-in-and-connect-gmail)
6. [Connect your Claude plan](#6-connect-your-claude-plan)
7. [Every day](#7-every-day)
8. [Updating](#8-updating)
9. [Backing up and restoring](#9-backing-up-and-restoring)
10. [Uninstalling](#10-uninstalling)
11. [Troubleshooting](#troubleshooting)

**Allow about an hour,** including a few downloads. Nothing breaks if you stop partway: run the setup again and it keeps your earlier answers.

---

## 1. Check your computer

**Windows:** open **Start → Settings → System → About**.
- **Windows specifications → Edition** says Windows 11, or Windows 10 with **Version** 22H2.
- **Device specifications → Installed RAM** says 8 GB or more. 4 GB can work, slowly.
- **System type** says 64-bit. Note whether it says **x64-based processor** (most PCs) or **ARM-based processor**. You need it in Part 2.
- You need about **10 GB of free disk space**. Check in **File Explorer → This PC**.
- **Use a personal computer.** Work and school computers often block installing Docker Desktop.

**Done when:** you know your Windows version and whether it's x64 or ARM.

**On a Mac:** **Apple menu → About This Mac**. You need macOS 14 Sonoma or later, 8 GB of memory, and to know whether the **Chip** line says **Apple** (M1, M2 and later) or the **Processor** line says **Intel**.

**On Linux:** any current 64-bit Ubuntu, Debian or Fedora with 8 GB of memory works.

## 2. Install Docker Desktop and Git

### Docker Desktop

Docker Desktop is free for personal use. It runs the app in a sealed-off box.

1. Open [docker.com/products/docker-desktop](https://www.docker.com/products/docker-desktop/) and choose **Download Docker Desktop**, then **Download for Windows - AMD64** (for x64) or **Download for Windows - ARM64** (for ARM).
2. Open the downloaded **Docker Desktop Installer.exe**. If Windows asks "Do you want to allow this app to make changes to your device?", choose **Yes**.
3. On the **Configuration** screen, leave **Use WSL 2 instead of Hyper-V (recommended)** ticked, and choose **OK**. It takes a few minutes.
4. Choose **Close and restart**. Windows restarts.
5. After the restart, Docker Desktop opens by itself (if not, open it from the Start menu). Choose **Accept** on the Docker Subscription Service Agreement.
6. If it asks you to sign in, choose **Skip** or **Continue without signing in**. Skip any survey too.
7. If a window says WSL needs an update, press any key in it and wait. Docker Desktop carries on afterwards.
8. Open Docker Desktop's **Settings** (the gear at the top right) → **General**, tick **Start Docker Desktop when you sign in to your computer**, and choose **Apply**. This brings Job Search HQ back by itself after a restart.

**Done when:** the bottom left of the Docker Desktop window says **Engine running**, with a green dot. You can close the window: Docker keeps running, with a whale icon by the clock.

**On a Mac:** download **Download for Mac - Apple Silicon** or **Download for Mac - Intel Chip** from the same page. Open the downloaded **Docker.dmg** and drag **Docker** into **Applications**. Open Docker from Applications, choose **Open**, **Accept**, then **Use recommended settings** and enter your Mac password. Then set **Settings → General → Start Docker Desktop when you sign in to your computer**.

**On Linux:** install Docker Engine for your distribution from [docs.docker.com/engine/install](https://docs.docker.com/engine/install/), with its Compose plugin. Then run `sudo usermod -aG docker $USER` and `sudo systemctl enable --now docker`, and log out and back in. Docker Desktop for Linux works too.

### Git

Git downloads Job Search HQ and keeps it up to date.

1. Open PowerShell: choose **Start**, type `PowerShell`, and choose **Windows PowerShell**. A blue or black window opens.
2. Click in it, type this line, and press Enter:
   ```
   winget install --id Git.Git -e --source winget
   ```
3. If it asks "Do you agree to all the source agreements terms?", type `Y` and press Enter. If Windows asks to allow changes, choose **Yes**.
4. When it says **Successfully installed**, **close the PowerShell window** and open a new one, the same way as step 1. The new window knows about Git.

**Done when:** typing `git --version` in the new window prints something like `git version 2.53.0.windows.1`.

If `winget` isn't recognized, download Git from [git-scm.com/download/win](https://git-scm.com/download/win), open it, choose **Next** on every screen, then **Install**.

**Pasting into PowerShell:** copy as usual, then right-click in the PowerShell window, or press Ctrl + V. To copy from PowerShell, select the text with the mouse, then press Ctrl + C. (With nothing selected, Ctrl + C stops what's running instead.)

**On a Mac:** open **Terminal** (press ⌘ Command + Space, type `Terminal`, press Enter). Type `git --version` and press Enter. If a box offers to install the command line developer tools, choose **Install** and wait. Paste with ⌘ Command + V.

**On Linux:** install Git with your package manager, for example `sudo apt install git`.

## 3. Set up Google sign-in

This makes your own private "Sign in with Google" button and Gmail reading. It's free: you don't need a card or the Google Cloud free trial. Use **Chrome or Edge**, signed in with **the Gmail account Job Search HQ is for**. Keep this guide open next to the browser.

**Part A: agree to Google Cloud's terms and make a project.**
1. Open [console.cloud.google.com](https://console.cloud.google.com/). The first time, pick your country, tick the box agreeing to the Terms of Service, and choose **Agree and continue**. Ignore any **Start free** or **Activate** offer: you don't need it.
2. Open [console.cloud.google.com/projectcreate](https://console.cloud.google.com/projectcreate).
   - **Project name:** `Job Search HQ`
   - **Location:** leave **No organization**
   - Choose **Create**, and wait about 30 seconds.
3. At the top left of the page, the project picker must say **Job Search HQ**. If it doesn't, click it and choose **Job Search HQ**. Every page below must show it there.

**Part B: turn on Gmail reading.** Open [console.cloud.google.com/apis/library/gmail.googleapis.com](https://console.cloud.google.com/apis/library/gmail.googleapis.com) and choose **Enable**. If it says **Manage** instead, it's already on.

**Part C: register the app.** Open [console.cloud.google.com/auth/overview](https://console.cloud.google.com/auth/overview) and choose **Get started**. Fill in four screens, choosing **Next** after each:
- **App information:** App name `Job Search HQ`, and pick your email as the **User support email**.
- **Audience:** **External**.
- **Contact information:** your email.
- **Finish:** tick the box agreeing to the Google API Services: User Data Policy, then **Continue** and **Create**.

If you see an overview page with no **Get started** button, this part is already done.

**Part D: let it read Gmail.** Open [console.cloud.google.com/auth/scopes](https://console.cloud.google.com/auth/scopes) and choose **Add or remove scopes**.
1. A panel opens. At its bottom, under **Manually add scopes**, paste these three lines:
   ```
   openid
   https://www.googleapis.com/auth/userinfo.email
   https://www.googleapis.com/auth/gmail.readonly
   ```
2. Choose **Add to table**, then **Update**.
3. Back on the page, choose **Save**.

**Part E: say who can use it.** Open [console.cloud.google.com/auth/audience](https://console.cloud.google.com/auth/audience).
1. Leave **Publishing status** on **Testing**.
2. Under **Test users**, choose **Add users**, type your Gmail address, and choose **Save**.
- **Don't skip this.** Without it, **Connect Gmail** fails with "Access blocked: … has not completed the Google verification process".
- **What Testing means:** Google ends Gmail access every 7 days. Job Search HQ notices and shows **Reconnect Gmail** on Today. [install.md, Part 3](install.md#4-set-up-google-sign-in) explains why publishing isn't an option here.

**Part F: create the sign-in client.** Open [console.cloud.google.com/auth/clients](https://console.cloud.google.com/auth/clients) and choose **Create client**.
1. Fill in the form:
   - **Application type:** Web application
   - **Name:** `Job Search HQ`
   - **Authorized JavaScript origins:** leave empty
   - **Authorized redirect URIs:** choose **Add URI** and paste exactly:
     ```
     http://localhost:8000/auth/callback
     ```
     It starts with `http`, not `https`. Google allows that for `localhost`.
2. Choose **Create**. A box shows the **Client ID** and **Client secret**.
3. **Keep that box open,** or choose **Download JSON**, until Part 4 is done. Google shows the secret only this once. Treat it like a password.

**Done when:** you can see a Client ID ending in `.apps.googleusercontent.com` and a Client secret starting with `GOCSPX-`.

**Lost the secret?** On the Clients page, open **Job Search HQ**, choose **Add secret**, and use the new one.

## 4. Run the setup

1. In PowerShell, type these two lines, pressing Enter after each. The first downloads Job Search HQ into a folder called `job-search-hq` in your user folder:
   ```
   cd $HOME; git clone https://github.com/grantkovich/job-search-hq.git
   cd job-search-hq; .\local setup
   ```
2. Answer its questions. Paste with right-click or Ctrl + V, then press Enter.
   - **Google Client ID:** paste it from Google's box.
   - **Client secret:** paste it. Nothing appears as you paste; that's on purpose. Paste once, then press Enter.
   - **Your Gmail address:** the one you added as a test user.
   - **Time zone:** press Enter to accept the one shown, or type another, like `America/Chicago` or `Europe/London`.
3. It says **Saved.**, then downloads the app (about 600 MB, a few minutes the first time) and starts it.

**Done when:** it says **Job Search HQ is running. Open http://localhost:8000 in Chrome or Edge.**

It saves your answers in a folder called `JobSearchHQ` in your user folder (`C:\Users\YOURNAME\JobSearchHQ`). That folder also holds the **key to your data** and your backups. Running `.\local setup` again is safe: press Enter to keep each answer, and the key never changes.

**On a Mac or Linux:** in Terminal, type `cd ~ && git clone https://github.com/grantkovich/job-search-hq.git`, then `cd job-search-hq && scripts/local.sh setup`. Everywhere this guide says `.\local`, type `scripts/local.sh` instead, for example `scripts/local.sh backup`. The folder is `~/JobSearchHQ`. When it asks for the time zone the first time, it shows a numbered list.

## 5. Sign in and connect Gmail

1. In Chrome or Edge, open **[http://localhost:8000](http://localhost:8000)**. Type `localhost`, not `127.0.0.1`: Google sign-in only accepts the first.
2. Choose **Sign in with Google**, and pick your Gmail account.
3. Google may show "Google hasn't verified this app". That's expected for your own private app. Choose **Continue**. If you only see **Back to safety**, choose **Advanced**, then **Go to … (unsafe)**.
4. You arrive at **Today**. Open **Setup** and work down it. Its **Connect Gmail** step shows the same Google warning; choose **Continue**, then **tick the box** that allows reading email. Job Search HQ can only read: it can't send, delete or label anything.

**Done when:** the Setup page's Gmail step says **Connected.**

[user-guide.md](user-guide.md) explains every page from here.

## 6. Connect your Claude plan

Claude does the reading, scoring and writing. With your own Claude Pro or Max plan, you sign in once, in Claude's own sign-in screen. Job Search HQ never sees your Claude password or token. Plans are personal: only use your own.

1. In PowerShell, in the `job-search-hq` folder, type:
   ```
   .\local claude-login
   ```
2. It shows a long link starting with `https://claude.ai/`. Hold Ctrl and click it to open it in your browser. If that does nothing, select the whole link with the mouse, press Ctrl + C, and paste it into your browser's address bar.
3. Sign in to your Claude account and choose **Authorize**.
4. The page shows a code. Copy it, go back to PowerShell, paste it with right-click or Ctrl + V, and press Enter.
5. It says **Signed in. This copy now uses your Claude plan.**
6. In Job Search HQ, open **Settings**. Under Claude or ChatGPT, choose **My own Claude plan**, then **Save**, then **Test the AI**.

**Done when:** **Test the AI** says it works.

**Using a ChatGPT plan instead:** in Job Search HQ, open **Settings** and choose **Sign in with ChatGPT**. Open the address it shows, sign in to your own ChatGPT account and enter the code. Job Search HQ switches to your ChatGPT plan by itself; then choose **Test the AI**. The first start after setup or an update builds the small Codex container, which takes a few minutes. If you set Job Search HQ up before ChatGPT plans were added, run `update`, then `start` once. Read [security.md, Known limits](security.md#known-limits) first: OpenAI hasn't said whether it allows this use of a plan.

**Using an API key instead:** create one at [console.anthropic.com](https://console.anthropic.com/settings/keys), add $5 to $10 of credit, and paste it in **Settings**, with a monthly budget.

## 7. Every day

**Opening it:** open `http://localhost:8000`, or the app icon if you installed it (below). After a restart, Docker Desktop starts by itself when you sign in to Windows, and Job Search HQ starts with it within a minute or two.

**If the page doesn't open:**
1. Open Docker Desktop from the Start menu and wait for **Engine running**.
2. Open PowerShell and type `cd $HOME\job-search-hq; .\local start`.

**Install it as an app,** so it has its own window and icon:
- **Chrome:** open `http://localhost:8000`, then the menu **⋮ → Cast, save, and share → Install page as app**, then **Install**.
- **Edge:** the menu **… → Apps → Install this site as an app**, then **Install**.
- **Then pin it:** right-click Job Search HQ on the taskbar and choose **Pin to taskbar**.
- **Or just pin the tab:** right-click the tab and choose **Pin**.

**Notifications** work while the computer is on. Turn them on from the Setup page, as [devices.md](devices.md#windows-pc) explains for each browser.

**Stopping it:** `.\local stop` stops it until you run `.\local start`. Quitting Docker Desktop stops it too.

**Checking on it:** `.\local status` shows whether it's running and whether its settings are OK. `.\local logs` shows what it's doing; press Ctrl + C to leave.

**On a Mac:** install it as an app from Chrome the same way, or in Safari with **File → Add to Dock**. Start a stopped copy with `cd ~/job-search-hq && scripts/local.sh start`.

## 8. Updating

In PowerShell, type:
```
cd $HOME\job-search-hq; .\local update
```
It backs everything up first, downloads the newest version, and restarts. Database changes apply by themselves.

If you downloaded Job Search HQ as a ZIP instead of with Git, `update` can only update the app. For new commands, download the new ZIP, extract it in place of the old `job-search-hq` folder, and run `.\local update` from it. Your data and settings aren't in that folder, so nothing is lost.

## 9. Backing up and restoring

**Back up:**
```
.\local backup
```
It makes a folder like `C:\Users\YOURNAME\JobSearchHQ\backups\20261205-093000`, with your database, your documents and `settings.env`. Copy it somewhere safe now and then, such as a USB drive or your cloud drive.

**A backup holds the key to your data and your Google client secret.** Anyone with the folder can read everything in it. Keep it as private as a password.

**Restore** (the app stops for a moment):
```
.\local restore "$HOME\JobSearchHQ\backups\20261205-093000"
```
Use your own backup's folder name. What it replaces is kept inside the app, in case you picked the wrong one.

**Moving to a new computer:** do Parts 1, 2 and 4 on the new computer, with the same Google Client ID and secret. Copy your backup folder over, then run `.\local restore` with its path. Your Claude plan needs `.\local claude-login` again.

## 10. Uninstalling

1. Back up first if you might want your data again (Part 9), and copy the backup somewhere else.
2. In PowerShell, in the `job-search-hq` folder, type `.\local uninstall`, then type `delete` when asked. It removes the app and all its data from Docker.
3. Delete the `JobSearchHQ` and `job-search-hq` folders in your user folder.
4. If you don't use them for anything else, uninstall **Docker Desktop** and **Git** in **Settings → Apps → Installed apps** (the **…** next to each → **Uninstall**).
5. In Google Cloud, open [console.cloud.google.com/iam-admin/settings](https://console.cloud.google.com/iam-admin/settings) with **Job Search HQ** picked, choose **Shut down**, and type the project ID it shows. This removes the sign-in client.
6. Optional: open [myaccount.google.com/connections](https://myaccount.google.com/connections), choose **Job Search HQ**, and remove its access.

**On a Mac:** drag **Docker** from Applications to the Bin, after choosing **Troubleshoot → Uninstall** in Docker Desktop.

## Troubleshooting

| What you see | What to do |
|---|---|
| `.\local : The term '.\local' is not recognized` | You're not in the right folder. Type `cd $HOME\job-search-hq` first. |
| "running scripts is disabled on this system" | Type `.\local …`, not `.\scripts\local.ps1 …`. `local` gets past that setting for you. |
| `git` or `docker` "is not recognized" | Close PowerShell and open a new window. If it still says so, install it again (Part 2). |
| "Docker Desktop isn't running" | Open Docker Desktop from the Start menu, wait for **Engine running**, then try again. |
| "Docker Desktop is set to Windows containers" | Right-click the whale icon by the clock and choose **Switch to Linux containers…**. |
| Docker Desktop says "Virtualization support not detected" or "WSL 2 is not installed" | Open **Start**, type `PowerShell`, right-click **Windows PowerShell**, choose **Run as administrator**, type `wsl --install`, and restart. If it still fails, virtualization is off in your PC's firmware: search the web for your PC maker's model plus "enable virtualization". |
| "port is already allocated" or "address already in use" | Another program is using port 8000. Restart the computer, then run `.\local start`. |
| The browser says the site can't be reached | It isn't running. Open Docker Desktop, then run `.\local start`. Check you typed `http://localhost:8000`. |
| Google says `redirect_uri_mismatch` | The redirect URI in Part 3F must be exactly `http://localhost:8000/auth/callback`, and you must open `localhost`, not `127.0.0.1`. |
| Google says "The OAuth client was not found" or `invalid_client` | The Client ID or secret is wrong. Run `.\local setup` again and paste them again. |
| "This copy of Job Search HQ belongs to someone else" | You signed in with a different Google account. Use the one you gave setup, or run `.\local setup` again with the right one. |
| Connect Gmail says "Access blocked: … has not completed the Google verification process" | Your Gmail address isn't a test user. Add it (Part 3E), then connect Gmail again. |
| Gmail disconnects every week | Expected in Testing mode. Choose **Reconnect Gmail** on Today. |
| "Job Search HQ didn't start", with lines above it | Read the lines: a `Configuration problem:` line says what to fix. Usually it's a time zone typo: run `.\local setup` again. |
| Settings says your Claude plan isn't signed in | Run `.\local claude-login` again (Part 6), then **Save** in Settings. |
| Reminders or the morning summary didn't arrive | The computer was off, asleep, or Docker Desktop wasn't running. They can't arrive then. |
| Anything else | Run `.\local status` and `.\local logs`, and copy the last lines into a message to whoever helps you. Never include the Client secret or the contents of `settings.env`. |
