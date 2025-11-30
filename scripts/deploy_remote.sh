#!/usr/bin/env bash
set -euo pipefail

# Deploys the bot to a remote host over SSH by cloning from Git.
# Usage:
#   ./scripts/deploy_remote.sh user@host [/opt/video-bot]
#   ./scripts/deploy_remote.sh user@host:/opt/video-bot
# Optional env vars:
#   GIT_REPO   (default: https://github.com/1NT9NS9/telegram_video_bot.git)
#   GIT_BRANCH (default: main)
# Requires: ssh access with sudo rights on the remote server.

usage() {
  echo "Usage: $0 user@host [/opt/video-bot] | user@host:/opt/video-bot"
  exit 1
}

if [[ $# -lt 1 ]]; then
  usage
fi

target="$1"
deploy_dir="${2:-}"
GIT_REPO="${GIT_REPO:-https://github.com/1NT9NS9/telegram_video_bot.git}"
GIT_BRANCH="${GIT_BRANCH:-main}"

# Allow single-argument form user@host:/path
if [[ -z "$deploy_dir" && "$target" == *:* ]]; then
  deploy_dir="${target#*:}"
  target="${target%%:*}"
fi

if [[ -z "$deploy_dir" ]]; then
  deploy_dir="/opt/video-bot"
fi

echo "[deploy] Target: $target"
echo "[deploy] Remote dir: $deploy_dir"
echo "[deploy] Repo: $GIT_REPO (branch $GIT_BRANCH)"

# Ensure base tooling exists on the remote host and clone/pull the repo there.
ssh "$target" "set -euo pipefail
  sudo apt-get update -y
  sudo apt-get install -y git python3 python3-venv python3-pip
  sudo mkdir -p '$deploy_dir'
  sudo chown -R \"\$USER\":\"\$USER\" '$deploy_dir'

  if [[ ! -d '$deploy_dir/.git' ]]; then
    echo '[deploy] Cloning repository...'
    git clone '$GIT_REPO' '$deploy_dir'
  else
    echo '[deploy] Repo exists, pulling latest...'
    git -C '$deploy_dir' remote set-url origin '$GIT_REPO'
    git -C '$deploy_dir' fetch origin
  fi
  git -C '$deploy_dir' checkout '$GIT_BRANCH'
  git -C '$deploy_dir' reset --hard \"origin/$GIT_BRANCH\"
  git -C '$deploy_dir' pull origin '$GIT_BRANCH'
"

# Create venv, install deps, and drop a systemd unit (disabled by default).
ssh "$target" "set -euo pipefail
  deploy_dir='$deploy_dir'

  cd \"\$deploy_dir\"
  python3 -m venv venv
  source venv/bin/activate
  pip install --upgrade pip
  pip install -r requirements.txt

  cat > /tmp/video-bot.service <<SERVICE
[Unit]
Description=Video Generation Telegram Bot
After=network.target

[Service]
Type=simple
WorkingDirectory=\$deploy_dir
EnvironmentFile=\$deploy_dir/.env
ExecStart=\$deploy_dir/venv/bin/python bot.py
Restart=on-failure
User=\$USER
Group=\$USER

[Install]
WantedBy=multi-user.target
SERVICE

  sudo mv /tmp/video-bot.service /etc/systemd/system/video-bot.service
  sudo systemctl daemon-reload

  echo
  echo 'Files synced. Next steps on the server:'
  echo \"1) Fill in $deploy_dir/.env (copy from .env.example)\"
  echo '   sudo nano '$deploy_dir'/.env'
  echo '2) Start the service: sudo systemctl start video-bot.service'
  echo '3) Enable autostart (optional): sudo systemctl enable video-bot.service'
"

echo "[deploy] Done."
