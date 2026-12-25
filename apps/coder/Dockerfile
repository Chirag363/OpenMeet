FROM node:24-bookworm-slim
RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates iptables procps python3 make g++ \
    && rm -rf /var/lib/apt/lists/* \
    && npm install -g @anthropic-ai/claude-code@2.1.358 @openai/codex@0.180.0 && npm cache clean --force \
    && for id in 10001 10002 10003; do useradd --uid $id --no-create-home --shell /bin/bash coder$id; done
ENV NODE_ENV=production DISABLE_AUTOUPDATER=1
COPY coder.mjs /app/coder.mjs
# It starts as root to give each task a user of its own, and to close the private network to them. The coding agent never
# runs as root.
CMD ["node", "/app/coder.mjs"]
