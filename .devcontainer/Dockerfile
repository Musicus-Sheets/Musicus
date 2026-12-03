# syntax=docker/dockerfile:1.7
#
# Dev container (devcontainer.json): everything AGENTS.md's commands need (cargo test/clippy/fmt,
# wasm32 clippy, dx build, pdf.js fetch, python3/uv checks, e2e in Chromium and Firefox) and
# Claude Code. The repository is mounted at /workspace.
#
# Versions follow CI: RUST_IMAGE = the Dockerfile's (RUST_TOOLCHAIN in the workflows),
# DX_VERSION = DX_VERSION, node 22 = tests.yml, PLAYWRIGHT_VERSION = e2e/package-lock.json.

ARG RUST_IMAGE=rust:1.97-bookworm
ARG NODE_IMAGE=node:22-bookworm-slim
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.9

FROM ${NODE_IMAGE} AS node
FROM ${UV_IMAGE} AS uv

# --- Dioxus CLI: its own stage, so the slow install is cached ------------------
FROM ${RUST_IMAGE} AS dx
ARG DX_VERSION=0.7.10
RUN cargo install --locked dioxus-cli --version ${DX_VERSION} --root /opt/dx

# --- The agent's build environment ----------------------------------------------
FROM ${RUST_IMAGE}
ARG PLAYWRIGHT_VERSION=1.65.1

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        zsh less file jq ripgrep fd-find unzip xz-utils \
        sqlite3 python3 python3-venv \
    && ln -s /usr/bin/fdfind /usr/local/bin/fd \
    && rm -rf /var/lib/apt/lists/* \
    && rustup target add wasm32-unknown-unknown \
    && rustup component add clippy rustfmt llvm-tools-preview

COPY --from=dx /opt/dx/bin/dx /usr/local/bin/dx
COPY --from=uv /uv /uvx /usr/local/bin/
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

# Browsers for the e2e tests (revisions of the pinned Playwright) with their system libraries,
# in a shared folder; Claude Code.
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright
RUN npx -y playwright@${PLAYWRIGHT_VERSION} install --with-deps chromium firefox \
    && npm install -g @anthropic-ai/claude-code \
    && npm cache clean --force \
    && rm -rf /var/lib/apt/lists/* /root/.npm

# Non-root user; devcontainer.json (updateRemoteUserUID) gives it the host's uid/gid on Linux,
# so files written to the bind mount belong to you.
ARG UID=1000
ARG GID=1000
RUN (getent group ${GID} >/dev/null || groupadd -g ${GID} agent) \
    && useradd -m -u ${UID} -g ${GID} -s /bin/bash agent \
    # Mount points of the named volumes (devcontainer.json): a fresh volume takes over
    # the owner of the directory it is mounted on.
    && mkdir -p /workspace/target /workspace/e2e/node_modules \
        /home/agent/.claude /home/agent/.local/share/.dx \
        /usr/local/cargo/registry /usr/local/cargo/git \
    && chown -R ${UID}:${GID} /workspace /home/agent \
    # The agent may add rustup targets/components, cargo tools and other Playwright browsers.
    && chown -R ${UID}:${GID} /usr/local/rustup /usr/local/cargo /opt/ms-playwright

ENV CARGO_TERM_COLOR=always \
    DISABLE_AUTOUPDATER=1

USER agent
WORKDIR /workspace
CMD ["bash", "-l"]
