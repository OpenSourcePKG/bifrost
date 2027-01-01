# Claude Code in a throwaway container for ccbench: the agent gets the full default
# toolset (Bash included) but can only touch the task directory mounted at /work.
FROM node:22-slim
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-pytest git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
ARG CLAUDE_CODE_VERSION=latest
RUN npm install -g @anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}
RUN useradd -m -u 1001 agent
USER agent
WORKDIR /work
ENV CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 DISABLE_AUTOUPDATER=1
