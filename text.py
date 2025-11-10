import requests
import json
import time
from dotenv import load_dotenv
import os
import subprocess
from google.cloud import storage
import random

# загружаем .env
load_dotenv()

# доступ к переменным
PROJECT_ID = os.getenv("PROJECT_ID")
LOCATION = os.getenv("LOCATION")

import os

# Директория для хранения пользовательских счетчиков.
COUNTERS_DIR = "counters"

# Базовый путь к хранилищу (без счетчика).
BASE_URI = "gs://interesting-story/train"

def _sanitize_username(username: str) -> str:
    """Преобразует ник в безопасный для пути вид (убирает '@', заменяет недопустимые символы)."""
    if not username:
        return "unknown"
    username = username.lstrip('@')
    safe = []
    for ch in username:
        if ch.isalnum() or ch in ['_', '-']:
            safe.append(ch)
        else:
            safe.append('_')
    return ''.join(safe) or "unknown"


def get_next_storage_uri(username: str) -> str:
    """
    Возвращает следующий пользовательский URI вида:
    gs://interesting-story/train/<username>/<NN>/
    и увеличивает индивидуальный счетчик пользователя в локальном файле.
    """
    safe_username = _sanitize_username(username)
    os.makedirs(COUNTERS_DIR, exist_ok=True)
    counter_file_path = os.path.join(COUNTERS_DIR, f"{safe_username}.txt")

    try:
        with open(counter_file_path, 'r') as f:
            counter = int(f.read().strip())
    except (FileNotFoundError, ValueError):
        counter = 1

    formatted_counter = str(counter).zfill(2)
    new_uri = f"{BASE_URI}/{safe_username}/{formatted_counter}/"

    with open(counter_file_path, 'w') as f:
        f.write(str(counter + 1))

    return new_uri

MODEL_ID = "veo-3.0-fast-generate-001"
ASPECT_RATIO = "16:9"
SAMPLE_COUNT = 1
GENERATE_AUDIO = False
RESOLUTION = "720p"

# Разрешенные модели для генерации по тексту
ALLOWED_MODELS = [
    "veo-3.0-fast-generate-preview",
    "veo-3.0-fast-generate-001",
    "veo-3.0-generate-001",
    "veo-3.0-generate-preview",
    "veo-2.0-generate-001",
]

def generate_video(
    user_prompt: str,
    username: str,
    model_id: str | None = None,
    sample_count: int | None = None,
    aspect_ratio: str | None = None,
    generate_audio: bool | None = None,
    resolution: str | None = None,
):
    """
    Генерирует видео по текстовому запросу и возвращает (bytes, filename).
    """
    # PROMPT должен равняться текстовому запросу пользователя
    PROMPT = user_prompt

    STORAGE_URI = get_next_storage_uri(username)
    print(f"[generate_video] STORAGE_URI = {STORAGE_URI}", flush=True)
    print(f"[generate_video] PROMPT = {PROMPT}", flush=True)

    # Получаем OAuth токен через gcloud
    token = subprocess.check_output(
        ["gcloud", "auth", "print-access-token"],
        shell=True
    ).strip().decode("utf-8")
    print("[generate_video] Got OAuth token via gcloud", flush=True)

    # Выбираем конфиг (персональные значения или дефолты)
    # Выбираем модель в рамках разрешенного списка
    provided_model = model_id or MODEL_ID
    use_model_id = provided_model if provided_model in ALLOWED_MODELS else ALLOWED_MODELS[0]
    use_sample_count = sample_count if sample_count is not None else SAMPLE_COUNT
    use_aspect_ratio = aspect_ratio or ASPECT_RATIO
    use_generate_audio = GENERATE_AUDIO if generate_audio is None else generate_audio
    use_resolution = resolution or RESOLUTION

    print(
        f"[generate_video] Config: model_id={use_model_id}, sample_count={use_sample_count}, "
        f"aspect_ratio={use_aspect_ratio}, generate_audio={use_generate_audio}, resolution={use_resolution}",
        flush=True,
    )

    # Формируем запрос на генерацию
    request_body = {
        "instances": [
            {
                "prompt": PROMPT
            }
        ],
        "parameters": {
            "storageUri": STORAGE_URI,
            "sampleCount": use_sample_count,
            "aspectRatio": use_aspect_ratio,
            "resolution": use_resolution,
            "generateAudio": use_generate_audio
        }
    }

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8"
    }

    api_url = f"https://{LOCATION}-aiplatform.googleapis.com/v1/projects/{PROJECT_ID}/locations/{LOCATION}/publishers/google/models/{use_model_id}:predictLongRunning"

    print("[generate_video] Sending generation request...", flush=True)
    response = requests.post(api_url, headers=headers, json=request_body)
    resp_json = response.json()
    print(f"[generate_video] Generation request response: {resp_json}", flush=True)
    operation_name = resp_json.get("name")
    if not operation_name:
        raise RuntimeError("Failed to get operation ID")

    # Ожидаем завершения операции
    fetch_api = f"https://{LOCATION}-aiplatform.googleapis.com/v1/projects/{PROJECT_ID}/locations/{LOCATION}/publishers/google/models/{MODEL_ID}:fetchPredictOperation"
    fetch_body = {"operationName": operation_name}

    while True:
        print("[generate_video] Polling operation status...", flush=True)
        poll_response = requests.post(fetch_api, headers=headers, json=fetch_body)
        poll_json = poll_response.json()
        print(f"[generate_video] Poll result: {poll_json}", flush=True)
        if poll_json.get("done"):
            break
        time.sleep(15)

    # Получаем префикс внутри бакета из STORAGE_URI вида gs://bucket/prefix/
    # и скачиваем сгенерированное видео в память
    client = storage.Client()
    # Выделяем bucket и префикс
    # STORAGE_URI: gs://interesting-story/train_XX/
    uri_wo_scheme = STORAGE_URI.replace("gs://", "", 1)
    bucket_name, _, object_prefix = uri_wo_scheme.partition("/")
    bucket = client.bucket(bucket_name)
    prefix = object_prefix  # например: train_01/

    print(f"[generate_video] Searching blobs in bucket '{bucket_name}' with prefix '{prefix}'", flush=True)
    blobs = bucket.list_blobs(prefix=prefix)
    for blob in blobs:
        if blob.name.endswith((".mp4", ".mov")):
            print(f"[generate_video] Found video blob: {blob.name}", flush=True)
            file_bytes = blob.download_as_bytes()
            filename = blob.name.rsplit("/", 1)[-1]
            print(f"[generate_video] Downloaded {filename} ({len(file_bytes)} bytes)", flush=True)
            return file_bytes, filename

    raise RuntimeError("Generated video was not found in the storage bucket")

