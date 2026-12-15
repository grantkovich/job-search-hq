# Design: easier first setup in Google Cloud

Status: design only. Nothing in this document is built yet.

## Summary

**Recommendation:** add an "Open in Cloud Shell" button that opens Google's browser terminal with this repository already copied in, and a short guided tutorial in the side panel that walks through the installer one stage at a time. The installer, `scripts/install.sh`, is reused unchanged. The copy-paste line stays as the fallback. Building it takes about 3 days. A hosted setup page and prebuilt server images are not worth it now.

**What a helper on a Chromebook sees differently:** today they open Cloud Shell, paste one long line and read the installer's questions in a terminal. With the button they click once, Cloud Shell opens with the repository already there, and a panel on the right says "Step 1 of 7" with a **Start** button that puts the right command in the terminal. They still answer the same questions, in the same browser tab. Nothing new has to be installed.

## Option 1: Open in Cloud Shell button with a guided tutorial

A link to `https://shell.cloud.google.com/cloudshell/open` with the repository address and a tutorial file in the query string. Google clones the repository into the person's Cloud Shell and opens the tutorial beside the terminal ([Open in Cloud Shell](https://cloud.google.com/shell/docs/open-in-cloud-shell)). The tutorial is a markdown file in the repository, shown as a step-by-step panel with buttons that send a command to the terminal ([Cloud Shell tutorials](https://cloud.google.com/shell/docs/cloud-shell-tutorials/tutorials)).

Decision: chosen.

Why: it is the smallest change that removes the copy-and-paste step, it runs in the same Cloud Shell the install already uses (so the Chromebook path is unchanged), and the person signs in to their own Google account, so nobody else holds their Google Cloud access. Cloud Shell is free to use, with weekly usage limits and an idle timeout ([Cloud Shell limitations](https://cloud.google.com/shell/docs/limitations)); the install fits well inside them.

### Tutorial steps

The installer prints seven numbered stages. The tutorial has one step for each, in the same order and with the same titles, so what the panel says matches what the terminal prints. `scripts/install.sh` is reused unchanged: the tutorial only runs it and explains each stage before it appears.

1. **Google Cloud project:** explain picking an existing project or making a new one, and that billing must be linked.
2. **Size and place:** explain the trial size against the forever-free size, and the free regions.
3. **Network, static IP and firewall:** say this stage reserves an address and opens only what the app needs; nothing to answer.
4. **The server:** say the server is being created and takes a minute.
5. **Installing Docker on the server:** say this takes a few minutes and the terminal may look quiet.
6. **Web address, the first person and Google sign-in:** explain the free sslip.io address or their own domain, and who the first person is.
7. **Claude or ChatGPT:** explain choosing the AI and signing in.

A first step before stage 1 starts the installer (`bash scripts/install.sh`), and a last step says how to open the app and where to find [install.md](install.md) if something goes wrong. Because the installer is unchanged, running it again after a timeout works the same as it does today.

A test (`tests/test_cloud_shell_design.py`) reads the stage titles from the installer and fails if this section stops naming one of them, so a renamed stage cannot silently leave the tutorial behind.

## Option 2: Hosted setup page that signs into the person's own Google Cloud

A web page we host where the person clicks "Sign in with Google" and we create the project, server and firewall for them through Google's APIs.

Decision: rejected for now.

Why: it needs a Google OAuth app with the Cloud Platform scope, and that scope is restricted, so Google requires app verification and a security review before strangers can use it ([OAuth verification](https://support.google.com/cloud/answer/13463073)). We would also run a service that holds, even briefly, access to people's Google Cloud accounts, which goes against the project's rule that nobody holds a stranger's access ([design.md](design.md)). It would replace the tested installer with a second code path to keep in step. Revisit only if people regularly fail at Cloud Shell itself.

## Option 3: Prebuilt images

Ship a ready-made Google Cloud machine image, so setup becomes "create a server from this image".

Decision: later, and only for the app image.

Why: the app container images are already prebuilt per release on ghcr.io (see the Images row in [design.md](design.md)), which covers the slow part. A full machine image would have to be published and kept current for each release, would have to be shared with each person's project, and still needs the questions the installer asks (project, size, address, sign-in). It saves a few minutes of Docker setup and costs a release step every time. A custom image also does not remove the need for Cloud Shell. See [Compute Engine images](https://cloud.google.com/compute/docs/images).

## Placement

- **README:** an "Open in Cloud Shell" button in the install block of [README.md](../README.md), above the copy-paste line.
- **Landing page:** the same button. The landing page is not in this repository, so placing it there is a separate step outside this card.
- **Fallback:** the existing line stays in the README and [install.md](install.md): `git clone https://github.com/grantkovich/job-search-hq.git && cd job-search-hq && bash scripts/install.sh`. It is the path for anyone whose browser blocks the button, and the Chromebook steps in [devices.md](devices.md) keep working because the button opens the same Cloud Shell.

## Effort

About 3 days:

- 1 day: write the tutorial file (seven steps plus the first and last) and try it against a real install.
- 0.5 day: add the button to the README and `install.md`, with the fallback kept.
- 0.5 day: a test that the tutorial still matches the installer's stages and that the button link is well formed.
- 1 day: try it on a Chromebook, a Mac and a Windows PC, and fix what the panel gets wrong.

The landing page button is extra, and depends on where that page lives.

## Sources

- [Open in Cloud Shell](https://cloud.google.com/shell/docs/open-in-cloud-shell): the button link format.
- [Cloud Shell tutorials](https://cloud.google.com/shell/docs/cloud-shell-tutorials/tutorials): the tutorial file format.
- [Cloud Shell limitations](https://cloud.google.com/shell/docs/limitations): usage limits and idle timeout.
- [OAuth verification](https://support.google.com/cloud/answer/13463073): why a hosted sign-in page needs Google's review.
- [Compute Engine images](https://cloud.google.com/compute/docs/images): what a prebuilt machine image is.
