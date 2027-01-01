# Changelog

Security fixes are listed here as well as in each release's notes, as [SECURITY.md](SECURITY.md) promises.

## Unreleased

- **Restores that fail partway:** on your own computer, if `restore` can't finish copying a backup (a full disk, say), it now puts your old data back.
- **Jobs that keep crashing the app:** a background job that stops the app before it can finish is no longer restarted every 15 minutes without end. It gets at least one retry, then is marked failed once its attempts are used up.
- **Undoing an added role:** Undo now also deletes the role's resume and cover letter PDFs, as deleting the role does, so new backups don't include them.
- **Security fix, re-scores from posting edits are rate limited:** saving a changed posting now counts toward the AI limit of 30 requests in 10 minutes. Past the limit the role is still saved but not re-scored, and the message says so.
- **Gmail that can't be checked:** if a Gmail check fails, Inbox now says it couldn't check Gmail and that the app will try again. The note clears after the next check that works.
- **Practice grading that fails:** if grading breaks, or is still running after 15 minutes, the question page now says so and asks you to submit your answer again, instead of showing **Grading…** for good.
- **Job boards that can't be read:** if a watched company's job board fails its check, Inbox now says so under **Companies to watch** and asks you to check the careers link. The note clears after the next check that works.
- **Emails the AI couldn't read:** a failed AI run no longer marks an employer email as ignored, and a used-up AI budget no longer stops job alerts from being added. The email is tried again at later checks, for up to 30 days.
- **Catching up on missed email:** after Gmail is reconnected, or checks have been failing, the next check now reaches back to the last one that read everything (at least 8 days after a reconnect, at most 30), reads every matching email rather than the newest 50 (up to 5,000; with more than that the check fails and Inbox says so, instead of skipping any), and handles the oldest first. Emails already handled aren't acted on again. So that nothing is repeated, a copy that was connected before this update doesn't search back past its last check before the update (beyond the usual 2 days). Disconnecting still deletes saved emails; only the time of the last complete check and a one-way fingerprint of each handled email are kept.
- **Claude sign-out:** if signing your Claude plan out fails, Settings and `jobhq claude-logout` now say so and keep your AI choice, instead of reporting that you're signed out.
- **Fewer AI re-scores:** saving a role's details now re-scores it only when the posting text changes, not after editing notes or other details.
- **Re-score after fetch from link:** if **fetch from link** changes a posting and the AI is connected, the role is now re-scored, as after editing the posting by hand.
- **Security fix, adding roles is rate limited:** adding a role can fetch a link and start an AI scoring run, so it now counts toward the AI limit of 30 requests in 10 minutes, shared with chat, scoring and drafting.
- **Design for an Open in Cloud Shell button:** [cloud-shell-button.md](docs/cloud-shell-button.md) proposes a one-click button with a guided tutorial over the unchanged installer, and says why a hosted setup page and prebuilt images wait. Nothing is built yet.
- **Claude or ChatGPT:** every copy, on a server or your own computer, can use Claude or the person's own ChatGPT Plus or Pro plan, and switch in Settings. ChatGPT runs through OpenAI's Codex in a separate, locked-down container per person that holds only their sign-in, and they sign in themselves from Settings with OpenAI's device sign-in. Existing server copies get their Codex container on the next update. Servers set up before this release run an older `jobsctl` that can't install itself, so update them once with `sudo git -C /srv/jobhq/repo pull --ff-only && sudo install -m 0755 /srv/jobhq/repo/scripts/jobsctl /usr/local/bin/jobsctl && sudo jobsctl update`; from then on, `sudo jobsctl update` installs the new `jobsctl` by itself. On your own computer, run `update`, then `start` once. `add-user --no-chatgpt` leaves it out. See [security.md](docs/security.md#known-limits) first: OpenAI hasn't confirmed this use of a plan.
- **Notifications:** if the server doesn't save a device, the page now shows an error and says notifications are off, instead of on. A device that already says on but gets nothing needs **Turn on notifications** clicked again.
- **Test the AI:** the Settings button that was **Test Claude** checks whichever AI is chosen.
- **Outreach:** marking the same message sent twice (a repeat tap or an old page) no longer adds a second timeline entry or follow-up reminder.

## 0.2.0 (2026-12-05)

- **Run it on your own computer:** Docker Desktop on Windows, Mac or Linux, at `http://localhost:8000`, with no server and no domain. `local.cmd` (Windows) and `scripts/local.sh` (Mac, Linux) set it up, start, stop, back up, restore, update and sign in to Claude. [local.md](docs/local.md) has every step.

## 0.1.0 (unreleased)

The first public release.

- **The app:** Today, Roles with fit scores and checks, Profile with an AI interview, tailored resumes and cover letters with fact checks, outreach drafts, interview practice by typing or voice, Chat, Inbox (read-only Gmail), reminders and push notifications.
- **Every kind of search:** hourly, monthly or yearly pay in any common format and currency, commutes in miles or kilometers, licenses, certifications and projects on the resume (education first for early careers), roles scored without a posting, and schedule rules such as "no overnight shifts" in fit checks.
- **Your data:** Download my data gives spreadsheets of your records plus every document PDF; keys and tokens are left out.
- **Setup:** one line in Google Cloud Shell from a Windows PC, Mac or Chromebook. It builds a hardened server, walks through Google sign-in, signs in to Claude Code, and adds more people when run again.
- **Guides:** [start-here.md](docs/start-here.md), [devices.md](docs/devices.md), [install.md](docs/install.md), [user-guide.md](docs/user-guide.md), [cheap.md](docs/cheap.md), [security.md](docs/security.md) and [operations.md](docs/operations.md).
- **Security before release:** an AI-assisted security review (not an independent audit) found issues, now fixed, in the AI's handling of untrusted text, chat status changes, email sender checks, rate limits, spend tracking, link checks, push-button replay, sign-in state binding and backups. [security.md](docs/security.md) lists what's protected and the known limits.
