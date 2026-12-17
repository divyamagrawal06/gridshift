# The WhatsApp bot (runner.py + bridge.mjs) in one container, for an always-on server such as AWS EC2.
# Build from the repository root, because the runner reuses backend/app:
#
#   docker build -f local-bot/Dockerfile -t gridshift-bot .
#   docker run -d --name gridshift-bot --restart unless-stopped \
#     -v gridshift-auth:/app/local-bot/auth -v gridshift-data:/app/local-bot/data gridshift-bot
#   docker logs -f gridshift-bot      # scan the QR code once
FROM node:20-bookworm-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends python3 python3-venv tzdata ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/requirements.txt backend/requirements.txt
RUN python3 -m venv /venv && /venv/bin/pip install --no-cache-dir -r backend/requirements.txt

COPY local-bot/package.json local-bot/package-lock.json local-bot/
RUN cd local-bot && npm ci --omit=dev

COPY backend/app backend/app
COPY local-bot/runner.py local-bot/friendly.py local-bot/bridge.mjs local-bot/start.sh local-bot/

ENV PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8 TZ=Asia/Kolkata
# auth = the WhatsApp linked-device login, data = workspaces and language choices. Both outlive rebuilds.
VOLUME ["/app/local-bot/auth", "/app/local-bot/data"]

CMD ["bash", "local-bot/start.sh"]
