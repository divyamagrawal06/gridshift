#!/bin/bash
# Puts the WhatsApp bot on an AWS EC2 instance (Amazon Linux 2023) and keeps it running.
#
# 1. Launch an instance: Amazon Linux 2023, t3.small (the planner needs about 1 GB), region ap-south-1.
#    Security group: no inbound rules are needed (the bot only connects out); add SSH if you use it.
# 2. Either paste this whole file as the instance's "User data" when launching it,
#    or connect (EC2 Instance Connect or SSH) and run:  sudo bash deploy-aws.sh
# 3. Connect and run:  sudo docker logs -f gridshift-bot
#    and scan the QR code with the bot phone (WhatsApp > Settings > Linked devices > Link a device).
#    The login is kept in a Docker volume, so this is needed only once.
#
# Update to the latest code later by running this script again.
set -euo pipefail

REPO="${GRIDSHIFT_REPO:-https://github.com/dumbly-smart/gridshift.git}"
BRANCH="${GRIDSHIFT_BRANCH:-main}"
DIR=/opt/gridshift

dnf install -y docker git
systemctl enable --now docker

if [ -d "$DIR/.git" ]; then
  git -C "$DIR" remote set-url origin "$REPO"
  git -C "$DIR" fetch --depth 1 origin "$BRANCH"
  git -C "$DIR" checkout -B "$BRANCH" FETCH_HEAD
else
  git clone --depth 1 --branch "$BRANCH" "$REPO" "$DIR"
fi

docker build -f "$DIR/local-bot/Dockerfile" -t gridshift-bot "$DIR"
docker rm -f gridshift-bot 2>/dev/null || true
docker run -d --name gridshift-bot --restart unless-stopped \
  -v gridshift-auth:/app/local-bot/auth \
  -v gridshift-data:/app/local-bot/data \
  gridshift-bot

echo "GridShift bot started. Scan the QR code shown by:  sudo docker logs -f gridshift-bot"
