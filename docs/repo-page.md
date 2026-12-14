# Repo page sheet

The maintainer's checklist for the parts of the GitHub page the code can't set by itself. About 25 minutes plus the recording, once this is on `main`.

## 1. Turn on the issue forms

GitHub only reads issue forms from `.github/ISSUE_TEMPLATE/`, and they are waiting in [docs/issue-forms](issue-forms). Move all three (`bug_report.yml`, `feature_request.yml`, `config.yml`):

1. On GitHub, open the file in `docs/issue-forms` and choose the pencil (**Edit**).
2. In the file name box at the top, replace the name with `../../.github/ISSUE_TEMPLATE/` followed by the same file name. The path above the box changes as you type.
3. Choose **Commit changes**.

## 2. Description, website and topics

On the [repo page](https://github.com/grantkovich/job-search-hq), choose the gear next to **About**. Paste the description and website, add the topics (paste one, press Enter), and save.

## Description

Your own private AI job search assistant, for about $20 a month. Claude or ChatGPT reads your job alerts, scores roles against your real experience and drafts tailored resumes and cover letters. Self-hosted, and it never applies or sends for you.

## Website

https://github.com/grantkovich/job-search-hq/blob/main/docs/start-here.md

## Topics

- job-search
- job-search-assistant
- job-hunting
- job-tracker
- resume-builder
- cover-letter-generator
- interview-practice
- career
- ai-assistant
- claude
- claude-code
- chatgpt
- codex
- self-hosted
- privacy
- python
- fastapi
- htmx
- sqlite
- docker

## 3. Social preview image

This is the card people see when the link is shared. **Settings → General → Social preview → Edit → Upload an image.**

- **Size:** 1280×640 pixels, PNG or JPG, under 1 MB. Keep text and logos at least 40 pixels from every edge.
- **Words:** "Job Search HQ", then "Your own private AI job search assistant", then "About $20 a month · Claude or ChatGPT".
- **Picture:** the screenshot in `docs/images/today-and-role.png`, or part of it, large enough to read. No Claude, OpenAI, Google or LinkedIn logos.

## 4. 60-second tour GIF

**Use a copy with a made-up person.** Never record your own job search: the GIF is public. Use an invented name, employers and postings, and hide the address bar, bookmarks and notifications.

| Seconds | Show |
|---|---|
| 0–10 | **Today:** what's due and the roles ready to apply to |
| 10–22 | **Roles:** the lanes, then open one role with its fit score and checks |
| 22–34 | **Profile:** one question and answer in the AI interview |
| 34–46 | A tailored resume with its fact checks |
| 46–54 | **Practice:** one question and its score |
| 54–60 | **Chat:** "Acme moved my interview to Thursday at 2", then the update with Undo |

Cut the waiting while the AI works. Keep the file under 10 MB (about 1280 pixels wide, 10 frames a second).

To add it: on GitHub, open `docs/images`, choose **Add file → Upload files**, and upload it as `tour.gif`. Then edit `README.md` and add this line under the first screenshot:

```
![A 60-second tour of Job Search HQ with a made-up job seeker](docs/images/tour.gif)
```

## 5. Release notes, for every version

[Releases](https://github.com/grantkovich/job-search-hq/releases) → **Draft a new release** → pick the version's tag → title it with the version → paste that version's section of [CHANGELOG.md](../CHANGELOG.md) → **Publish release**. Links like `docs/local.md` don't work in release notes, so use the full address.

For **0.2.0**, pick the tag `v0.2.0`, title it `0.2.0`, and paste:

```
- **Run it on your own computer:** Docker Desktop on Windows, Mac or Linux, at `http://localhost:8000`, with no server and no domain. `local.cmd` (Windows) and `scripts/local.sh` (Mac, Linux) set it up, start, stop, back up, restore, update and sign in to Claude. [Every step](https://github.com/grantkovich/job-search-hq/blob/v0.2.0/docs/local.md).

Built by Grant Kovich. Started from Mads Lorentzen's [ai-job-search](https://github.com/ai-job-search-dev/ai-job-search) (MIT).
```

## 6. Check it

- **Settings → Code security → Private vulnerability reporting** is on, so the security link in the new issue chooser works.
- The repo page shows the description, topics and tour.
- [New issue](https://github.com/grantkovich/job-search-hq/issues/new/choose) shows **Bug report** and **Feature request**, and no blank option (as the owner you may still see one).
- Paste the repo link into a Slack message to yourself: the preview card appears.
