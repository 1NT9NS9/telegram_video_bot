# Deploy Guide (Google Cloud + Remote Server)

This walkthrough shows how to run the Telegram bot on a Linux VM in Google Cloud. It covers IAM, auth, environment variables, code sync, and service startup. All commands are expected to be run in a shell.

## 1) Prepare Google Cloud
1. Create a project (or pick an existing one) and note `PROJECT_ID`.
2. Enable APIs:
```
gcloud services enable \
  aiplatform.googleapis.com \
  storage.googleapis.com
```
3. Create a service account for the bot:
```
gcloud iam service-accounts create video-bot \
  --display-name="Video Bot"
```
4. Grant it roles (minimum):
```
gcloud projects add-iam-policy-binding $PROJECT_ID \
  --member="serviceAccount:video-bot@$PROJECT_ID.iam.gserviceaccount.com" \
  --role="roles/aiplatform.user"
gcloud projects add-iam-policy-binding $PROJECT_ID \
  --member="serviceAccount:video-bot@$PROJECT_ID.iam.gserviceaccount.com" \
  --role="roles/storage.objectAdmin"
```
5. Create and download a key (store securely):
```
gcloud iam service-accounts keys create video-bot-key.json \
  --iam-account=video-bot@$PROJECT_ID.iam.gserviceaccount.com
```

## 2) Prep your local machine
```
git clone <your-repo>
cd <repo>

 sudo apt-get update
  sudo apt-get install -y python3 python3-venv python3-pip
  # опционально, чтобы python указывал на python3:
  sudo apt-get install -y python-is-python3

python -m venv venv
source venv/bin/activate  # or venv\Scripts\activate on Windows
pip install -r requirements.txt
```

## 3) Choose a VM on Google Cloud
- Create a small e2-medium (or similar) VM with Ubuntu/Debian.
- Allow SSH access.
- Copy `video-bot-key.json` and your `.env` contents later to the VM (do NOT commit them).

## 4) Deploy to the VM (SSH)
1. Copy the repo to the server (rsync/zip/scp). From your local machine:
```
rsync -av --exclude 'venv' --exclude '__pycache__' --exclude 'counters' --exclude '.env' \
  ./ user@host:/opt/video-bot/
```
2. SSH into the VM:
```
ssh user@host
cd /opt/video-bot
```
3. Install system deps:
```
sudo apt-get update -y
sudo apt-get install -y python3 python3-venv python3-pip
```
4. Create venv and install Python deps:
```
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```
5. Configure Google auth (service account key):
```
gcloud auth activate-service-account --key-file /path/to/video-bot-key.json --project $PROJECT_ID
gcloud config set project $PROJECT_ID
```

## 5) Create the environment file
On the VM, create `.env` (not tracked in git):
```
cp .env.example .env
nano .env
```
Fill:
- `TELEGRAM_BOT_TOKEN=<token from @BotFather>`
- `PROJECT_ID=<your project id>`
- `LOCATION=<e.g., us-central1>`
- Optional cleaner settings: `BUCKET_NAME`, `OBJECT_PREFIX`, `CLEAN_INTERVAL_SECONDS`

## 6) Run the bot as a service (systemd)
Create `/etc/systemd/system/video-bot.service`:
```
[Unit]
Description=Video Generation Telegram Bot
After=network.target

[Service]
Type=simple
WorkingDirectory=/opt/video-bot
EnvironmentFile=/opt/video-bot/.env
ExecStart=/opt/video-bot/venv/bin/python bot.py
Restart=on-failure
User=user
Group=user

[Install]
WantedBy=multi-user.target
```
Reload and start:
```
sudo systemctl daemon-reload
sudo systemctl start video-bot.service
sudo systemctl status video-bot.service
```
Enable autostart (optional):
```
sudo systemctl enable video-bot.service
```
Logs:
```
journalctl -u video-bot.service -f
```

## 7) (Optional) Use the deploy script
Instead of manual steps 4–6, you can run from your local machine:
```
bash scripts/deploy_remote.sh user@host:/opt/video-bot
```
Then SSH in, create `.env`, and start the service:
```
sudo systemctl start video-bot.service
sudo systemctl enable video-bot.service  # optional
```

## 8) Updating the bot
- Pull latest changes locally, then resync with rsync or rerun `scripts/deploy_remote.sh`.
- `.env` on the server is excluded from sync; keep it there.
- Restart service after updates:
```
sudo systemctl restart video-bot.service
```

## 9) Cleaning GCS outputs (optional)
Run on the server if you want to wipe generated files periodically:
```
source venv/bin/activate
python clean_storage.py
```
It uses `BUCKET_NAME`, `OBJECT_PREFIX`, and `CLEAN_INTERVAL_SECONDS` from `.env`.
