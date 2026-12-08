# Codex for one person's copy, in its own container (see shim.py for why).
# Holds only Codex and that person's ChatGPT sign-in, in the /codex volume.
# jobsctl runs it with a read-only root filesystem, no capabilities and no-new-privileges.
# CODEX_VERSION is pinned: shim.py's list of switched-off features matches this version.
FROM node:22-bookworm-slim
ARG CODEX_VERSION=0.174.0
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && apt-get install -y --no-install-recommends ca-certificates tini python3 \
 && rm -rf /var/lib/apt/lists/* \
 && npm install -g --no-fund --no-audit "@openai/codex@${CODEX_VERSION}" \
 && npm cache clean --force \
 && useradd --uid 10002 --user-group --home-dir /codex --no-create-home --shell /usr/sbin/nologin codex \
 && mkdir -p /codex && chown codex:codex /codex && chmod 700 /codex
COPY shim.py /opt/shim.py
ENV CODEX_HOME=/codex HOME=/codex PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER codex
WORKDIR /codex
EXPOSE 8080
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python3", "-I", "/opt/shim.py"]
