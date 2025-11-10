# Video Generation Telegram Bot

This project is a multi‑mode Telegram bot that generates videos using Google Veo models. It supports multiple input modes, 10 UI languages, and configurable options like aspect ratio, resolution, audio generation, and sample count.

## Features

- 5 generation modes: Text → Video, Text+Image, Text+First/Last Image, Text+Reference Images, Text → Extend Video
- 10 languages: ru, en, zh, hi, es, fr, ar, bn, pt, id
- Multiple Veo models with capability-aware options
- Configurable: samples (1–4), aspect ratio (16:9 / 9:16), optional audio, and quality (720p/1080p on supported models)
- Privacy note: generated content is delivered to users; permanent storage not required by default

## Prerequisites

- Python 3.11+
- `gcloud` CLI installed and authenticated to your Google Cloud project (`gcloud auth login` and `gcloud config set project <PROJECT_ID>`)
- A Telegram bot token from @BotFather

## Setup

1. Create a virtual environment and install dependencies:
   - `python -m venv venv`
   - `source venv/bin/activate` (Linux/macOS) or `venv\Scripts\activate` (Windows)
   - `pip install -r requirements.txt`

2. Configure environment variables:
   - Copy `.env.example` to `.env` and fill in values
   - Required: `TELEGRAM_BOT_TOKEN`
   - Optional: `PROJECT_ID`, `LOCATION`, and cleaner settings used by `clean_storage.py`

3. Ensure Google Cloud auth is available for API calls:
   - The code retrieves OAuth tokens via `gcloud auth print-access-token`
   - Run `gcloud auth application-default login` if needed for client libraries

## Run

- Start the bot: `python bot.py`
- Optional utility: periodically clean a GCS bucket prefix: `python clean_storage.py`

## Notes

- Do not commit your `.env` file; this repo provides `.env.example` for reference.
- Local folders like `venv/`, `__pycache__/`, and `counters/` are ignored via `.gitignore`.
- See `description.md` for a deeper feature overview.

