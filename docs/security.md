# Security model

Job Search HQ holds sensitive things: a person's work history, job applications, read access to their Gmail, and an AI key that costs money. This page lists what it protects, from whom, and how. It also lists what it doesn't do.

## What's protected and from whom

| Asset | Threats considered |
|---|---|
| The person's records, profile and documents | Someone on the internet; another person on the same server; a malicious job posting or email |
| Gmail read access (refresh token) | Theft from the database; misuse through the AI (backups hold the key, see Data at rest) |
| Claude API key | Theft; running up costs |
| The server | Takeover through the app; access to Google Cloud from the server |

## Controls

**Sign-in and sessions**
- **Google sign-in:** OpenID Connect authorization code flow with PKCE, a one-time `state` that expires after 10 minutes and is tied to the browser that started it (a 10-minute `__Host-` cookie), a `nonce`, and checks on the token's issuer, audience, authorized party and expiry. A Gmail grant that arrives without a signed-in session is revoked, not just dropped.
- **Who can sign in:** only the owner's email, and only if Google says it's verified (the JSON value `true`, nothing looser). After the first sign-in, the Google account ID (`sub`) is pinned too, so a recycled address can't take over.
- **Session storage:** sessions live on the server. The database keeps only a SHA-256 of each session ID, so a copy of the database can't be used to sign in. They end after 7 days idle or 30 days in total. Every sign-in gets a new ID, so a planted session can't be reused. Settings has **Sign out everywhere**.
- **Session cookie:** `__Host-` prefixed, which means Secure, path `/` and no Domain. It's also HttpOnly and SameSite=Lax. The prefix stops a sibling copy on the same server from setting or reading it.

**Requests**
- **Cross-site requests:** every state-changing request must match the copy's exact origin (`Origin` and `Sec-Fetch-Site`) and carry the session's CSRF token in a header. Sibling copies count as cross-site.
- **Headers:**
  - A strict Content Security Policy: scripts only from the site itself, no inline script or style, no images from other sites, and no framing.
  - HSTS.
  - `Referrer-Policy: no-referrer`.
  - `Cache-Control: no-store` on every page.
  - The microphone is allowed for this site only.
- **Limits:** rate limits on sign-in, on every request that can start an AI run or fetch a link (matched by route pattern; saving a role is counted only when a changed posting starts a re-score, and past the limit it is saved without one), and on uploads. Bodies are limited to 1 MB, except the voice recording upload (25 MB). There's an allowlist of host names, and API docs are turned off.
- **Redirects** go only to paths on the copy itself; `//host`, `/\host` and control characters are refused.
- **Notification buttons** carry a signed token that works once: after Done or Snooze the reminder is handled and the token does nothing.
- **The sign-in page** shows only fixed messages, never text from the link.
- **Output escaping:**
  - Templates escape everything automatically.
  - AI text is rendered as Markdown with raw HTML off, images off, and links limited to http, https, mailto and this site's own paths.
  - Exports guard against spreadsheet formula injection.

**AI safety.** Most of these limits are enforced in code, not left to the prompt.
- **No built-in tools:** Claude gets no shell, no files and no web access. Its only tools are the app's own functions. They're listed per task and checked against an allowlist.
- **No local settings:** no Claude Code settings, skills or CLAUDE.md are loaded from disk.
- **Untrusted text is labeled:** postings, emails, and role titles, companies, places and timeline notes that came from job boards, alert emails or AI summaries of emails are wrapped in `<untrusted>` tags, for chat as well as scoring and drafting. Angle brackets inside are swapped for look-alike characters, so no spelling of a tag can close the wrapper early, and the system prompt says to treat that text as data.
- **Rules live in code:**
  - What an email may change is decided by fixed rules, not by the AI. It can't mark anyone hired. It can't reopen a closed role or move a role backwards.
  - Who an email is from is checked by fixed rules too. The sender's registered domain (`acme.com`, `acme.co.uk`) must be the company's whole name or a domain recorded for it (the role's own link or a contact's work email). A contract hiring system (Greenhouse, Lever, Ashby, Workday, iCIMS, SmartRecruiters and the like) counts only when the company's name is also in the sender name or subject. Tools anyone can sign up for (Calendly, HackerRank, Workable, Google Forms and the like) and every other sender go to review.
  - The chat AI can't mark a role accepted, can't reopen a rejected, withdrawn or otherwise closed role, and can add a role only as saved or applied. It tells the person to make those changes on the role page.
  - Every change is logged with Undo.
- **Profile changes wait for approval:** the profile is the source for every resume claim, so the AI can't change it. It files suggestions the person approves.
- **Document checks:** each claim must cite profile facts, tools marked "never used" are blocked, and a second AI pass compares claims with the facts they cite.
- **Spending limits:** a dollar cap per run and per month, and a cap on steps. A run that times out or crashes without Claude's cost report is charged its whole per-run cap, so failures can't slip past the monthly limit.
- **Minimal credentials:** the Claude subprocess gets only its own credential. The app's secrets are removed from the environment at startup and blanked for the subprocess.
- **No Claude.ai credentials in the app:** a person using their own Claude plan signs in to Claude Code itself, in a terminal, through Anthropic's own flow. Claude Code keeps that sign-in in its own folder; the app never reads, stores or passes it on, and only asks Claude Code whether it's signed in. A pasted plan token is refused, and a migration deletes any an early version stored.
- **ChatGPT plans in their own container:** every copy can use Claude or ChatGPT. A person using their own ChatGPT plan signs in to OpenAI's Codex through its own device sign-in, started from their Settings page (or `jobsctl codex-login`), inside a separate Codex container for their copy (`deploy/codex`). The page only shows OpenAI's sign-in address and one-time code, checked against OpenAI's address and code format; the person approves it on OpenAI's site, and the sign-in it produces stays in the container. That container holds only Codex and the sign-in. It gets none of the app's data, keys, Gmail access or settings, runs read-only with no capabilities, and the app reaches it on the person's own network with a per-copy token. Codex's built-in tools (shell, browser, computer use and others) are switched off, its sandbox is read-only, and its version is pinned. Codex never gets the app's tools: for chat, the app asks it for one step at a time and runs each tool itself, under the same rules as with Claude.

**Data at rest**
- **Encryption:** the Claude API key, Gmail refresh token and push signing key are encrypted with AES-256-GCM. The key is derived from `JOBHQ_SECRET` by HKDF. Each value is bound to its field name, so a value moved to another field won't decrypt. This protects **the database file on its own**: a copy of `app.db` without `JOBHQ_SECRET` doesn't reveal those secrets.
- **Backups and export files are not protected by that encryption.** Each backup archive holds the copy's `instance.env`, which contains `JOBHQ_SECRET`, next to the database, so anyone with the archive can decrypt everything in it, including Gmail access. An `export-server` file also holds the Google client secret. Guard backups and export files like passwords: they're written root-only (files 0600, folder 0700), `export-server` prints this warning, and an export should be moved only over SSH/IAP and deleted after the move.
- **Key rotation:** `jobsctl rotate-secret` rotates the key.
- **File permissions:** the database and PDFs are mode 0600, data folders 0700, and secrets files root-only.
- **Voice recordings:** they're processed in a private temporary folder and deleted right after transcription. Only the transcript is kept. ffmpeg may read only local files (`-protocol_whitelist file`) with the one reader that matches the recording's declared type.

**Outbound requests**
- **Pasted links:** fetching a posting from a pasted link accepts only https on port 443 to public addresses. NAT64 addresses (`64:ff9b::/96`, `64:ff9b:1::/48`) are refused, and IPv6 addresses that carry an IPv4 address (mapped, compatible, 6to4, Teredo) are checked by the IPv4 inside. Every redirect is checked again, and there are size limits.
- **Push notifications:** only the known push services are accepted (Google, Apple, Mozilla, Microsoft), so a forged subscription can't point the server elsewhere.
- **Metadata server:** containers can't reach the cloud metadata server, which is blocked with iptables. Only DNS (port 53) is allowed, because on Google Cloud that address is also the VM's DNS resolver. The VM also has no service account, so even a successful request to the metadata server would get nothing.

**Isolation between people on one server**
- Each person gets a separate container, database, encryption key, Docker network and data folder.
- Containers run as an unprivileged user with a read-only root filesystem, no Linux capabilities and no-new-privileges, plus memory, CPU and process limits.
- Only Caddy is reachable from outside.

**Server**
- **Network:** only ports 80 and 443 are open. SSH works only through Google's IAP tunnel, with OS Login, and project-wide SSH keys are blocked.
- **VM:** Shielded VM (secure boot, vTPM, integrity monitoring) and deletion protection.
- **Updates:** automatic security updates, with a reboot window.
- **Docker:** installed from Docker's signed apt repository, with log rotation.
- **Backups:** nightly, root-only (umask 077, files 0600 in a 0700 folder), kept 14 per person. The backup reads the container's snapshot folder without following links, so a compromised container can't make root copy other files into an archive. Each archive holds its copy's key; see Data at rest.
- **Caddy settings:** every host name and email written into the Caddyfile is checked first, including ones that come from an `import-server` file.

**Supply chain**
- **Python packages:** pinned with hashes (`requirements.lock`, installed with `--require-hashes`).
- **htmx:** vendored at a fixed version, with its SHA-384 in `docs/design.md`.
- **CI:** runs the tests, `ruff`, `bandit` and `pip-audit`, and builds the image for both architectures. Dependabot raises updates.

## Known limits

- **Backups hold their own key:** see Data at rest. Encrypting backups with a key kept apart from the server (or keeping secrets as separate root-only files outside the archive) is a planned improvement.
- **Email sender rules match names, not ownership:** a sender's domain counts as the company's when its name is the company's whole name, on any ending. So mail from a look-alike registered under another ending (`acme.xyz` for Acme) could still update Acme's role. What it can do is limited to the fixed email rules (never hired, never reopened, never backwards), and every change has Undo. A company whose mail comes from a differently named domain goes to review until that domain is recorded for it (the role's link or a contact's email).
- **DNS rebinding:** a pasted link is checked by resolving its name before the request. A domain that changes its answer between the check and the request could still reach a private address. The metadata block and the missing service account limit what that could reach.
- **Prompt injection:** it can't be fully prevented. The defenses limit what a successful injection can do: no exfiltration path, no file or shell access, rule-bound record changes with Undo, and approval for profile changes. But a crafted email or posting could still make the AI write something misleading in a chat reply or a draft. Review drafts before sending them.
- **The free sslip.io address:** with the free address, `NAME.<ip>.sslip.io`, a free, open-source DNS service turns the name into your server's IP. Brian Cunnie and Kenneth Lakin run it, together with nip.io, on three name servers (Singapore, the US and Poland). It has been running for more than ten years, with no terms of service, privacy policy or uptime promise. (Checked November 2026: [nip.io](https://nip.io/), [github.com/cunnie/sslip.io](https://github.com/cunnie/sslip.io).)
  - **Your data doesn't pass through it.** Browsers connect straight to your server, and the HTTPS certificate is your server's own, from Let's Encrypt.
  - **What it sees:** lookups of the name, which it logs by default. The name contains the person's short name and the server's IP. That name is public anyway, because every HTTPS certificate is listed in public certificate logs; that's also true with your own domain.
  - **If it goes down,** addresses stop working until it's back. Your data is untouched.
  - **Certificates are shared:** Let's Encrypt counts every sslip.io user against one shared limit, which it has raised to 250,000 certificates a week, and it has declined to raise it further. If that limit runs out, new and renewed certificates fail until it resets. Certificates last 90 days and renew about 30 days early, so a short shortage has slack.
  - **Its blocklist:** to fight phishing, sslip.io refuses to resolve IP addresses on [its blocklist](https://github.com/cunnie/sslip.io-blocklist), which are mostly single IPs plus a few whole ranges. Google Cloud reuses IPs, so an address someone else abused could be on it. Check yours there after the installer prints it.
  - **All sslip.io addresses count as one "site":** sslip.io isn't on the Public Suffix List, so browsers treat every `*.sslip.io` address as the same site. That weakens protections that rely on SameSite cookies. Job Search HQ doesn't rely on them: it uses `__Host-` cookies, which another address can't set or overwrite, and it rejects any change that doesn't come from its own exact address (same-origin, not just same-site).
  - **Some networks may block it:** filters on school, work or other managed networks sometimes block services like this. That's unconfirmed for any particular product, so open the address once from each network the person uses.
  - **The real risk:** whoever runs sslip.io, or anyone who took over its name servers, could point a name at a different server, get a certificate for it, and catch a signed-in browser's session cookie. Gmail access would stay safe, because using it needs the client secret that only your server has. In 2015, the project accidentally published the private key of the wildcard certificate it held then; it was revoked within a week, and it holds no such certificate now.
  - **The comparison:** your own domain carries the same kind of trust, placed in the registrar you pay instead of two volunteers. It also avoids the shared certificate limit, the blocklist and the shared "site". sslip.io is fine for trying Job Search HQ, at your own risk. For a long-running server, use your own domain (about $12 a year): [install.md, step 7](install.md#7-your-own-domain-recommended).
- **On your own computer ([local.md](local.md)):** the same container hardening applies, without Caddy or HTTPS.
  - **Plain http:** the copy is published on `127.0.0.1:8000` only, so nothing else on the network can reach it, and its traffic never leaves the computer. Browsers treat `localhost` as secure, so sign-in, notifications and the microphone work. Cookies drop the `Secure` flag and the `__Host-` prefix, and there's no HSTS, because they need HTTPS. Forwarded headers are ignored, since no proxy sits in front.
  - **The computer is the boundary:** anyone who can use Docker on it, or who is an administrator, can read the data. The key is in `settings.env` in the person's `JobSearchHQ` folder, readable only by them on a Mac or Linux and private to their Windows account. Backups hold that key too, as on a server.
- **Unverified Google app:** each copy uses its own unverified Google app, which is allowed for personal use by fewer than 100 people. Hosting this for the public would need Google's verification and a security assessment for Gmail access.
- **Your Google account:** the person who runs the server, and anyone with access to their Google Cloud project, can read every copy's data on that server. Only host people who trust you, and protect your Google account with a passkey or 2-step verification.
- **Names in some scripts:** resumes and cover letters can't yet show names written in Chinese, Japanese or Korean characters, or emoji, because the PDF font has no glyphs for them and system fonts are turned off on purpose. Accented Latin names work, and the PDF's file name keeps the real name.
- **ChatGPT plans through Codex:**
  - **OpenAI's terms:** OpenAI hasn't said whether an app like this may run Codex with a person's own ChatGPT plan. Anthropic's terms allow it for Claude Code; OpenAI's are silent. Ask OpenAI before relying on it for anyone else, and use an API key or a Claude plan if they say no.
  - **Built-in tools:** Codex adds built-in tools with new versions, and no switch guarantees none are left. Hence the pinned version, the switched-off list in `deploy/codex/shim.py` and, above all, the separate container. If a tool slipped through and a crafted posting or email steered it, the most it could reach is that person's ChatGPT sign-in in that container, not their job search data.
  - **Usage limits:** the plan's own limits apply, shared with the person's other ChatGPT and Codex use. Chat takes one Codex run per step, so a chat that looks things up uses several.
  - **Sign-ins aren't backed up:** after a restore or a move to a new server, sign in to ChatGPT again from Settings.
  - **The one-time code:** OpenAI warns people never to enter a code a website gave them, because that's how device sign-in phishing works. Here the person starts the sign-in themselves, on their own signed-in copy, for their own copy's Codex; Settings says so and tells them never to enter a code someone else sends.
- **Not independently tested:** this hasn't had an outside security review or penetration test. Please report problems as described in [SECURITY.md](../SECURITY.md).
