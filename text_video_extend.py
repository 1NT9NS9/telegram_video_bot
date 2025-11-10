import requests
import time
import subprocess
import base64
from typing import Optional, Tuple
from dotenv import load_dotenv
from google.cloud import storage
from text import get_next_storage_uri, PROJECT_ID, LOCATION


load_dotenv()


MODEL_ID = "veo-2.0-generate-exp"
ASPECT_RATIO = "16:9"
SAMPLE_COUNT = 1
GENERATE_AUDIO = False
RESOLUTION = "720p"

# Разрешенные модели: только Veo 2.0 exp
ALLOWED_MODELS = [
    "veo-2.0-generate-exp",
]


# Поддерживаемые соотношения сторон по моделям (по умолчанию только 16:9)
SUPPORTED_ASPECT_RATIOS = {
    "default": {"16:9"},
    "veo-2.0-generate-exp": {"16:9"},
}


def normalize_aspect_ratio(model_id: str, requested: str) -> str:
    allowed = SUPPORTED_ASPECT_RATIOS.get(model_id, SUPPORTED_ASPECT_RATIOS["default"])
    if requested in allowed:
        return requested
    print(
        f"[aspect] Unsupported aspectRatio '{requested}' for model '{model_id}', falling back to '16:9'",
        flush=True,
    )
    return "16:9"


def generate_video_extend_from_video_bytes(
    user_prompt: str,
    video_bytes: bytes,
    video_mime: str,
    username: str,
    model_id: Optional[str] = None,
    sample_count: Optional[int] = None,
    aspect_ratio: Optional[str] = None,
    generate_audio: Optional[bool] = None,
    resolution: Optional[str] = None,
) -> Tuple[bytes, str]:
    """
    Расширяет видео по текстовому запросу и исходному видео (байты из Telegram).
    Возвращает (video_bytes, filename).
    """
    if not (video_mime and video_mime.startswith("video/")):
        raise ValueError("video_mime must be a valid video mime type, e.g. 'video/mp4'")

    PROMPT = user_prompt
    storage_uri = get_next_storage_uri(username)

    print(f"[extend_video] STORAGE_URI = {storage_uri}", flush=True)
    print(f"[extend_video] PROMPT = {PROMPT}", flush=True)
    print(f"[extend_video] VIDEO_MIME = {video_mime}", flush=True)

    provided_model = model_id or MODEL_ID
    use_model_id = provided_model if provided_model in ALLOWED_MODELS else ALLOWED_MODELS[0]
    use_sample_count = sample_count if sample_count is not None else SAMPLE_COUNT
    requested_aspect_ratio = aspect_ratio or ASPECT_RATIO
    use_aspect_ratio = normalize_aspect_ratio(use_model_id, requested_aspect_ratio)
    use_generate_audio = GENERATE_AUDIO if generate_audio is None else generate_audio
    use_resolution = resolution or RESOLUTION

    print(
        f"[extend_video] Config: model_id={use_model_id}, sample_count={use_sample_count}, "
        f"aspect_ratio={use_aspect_ratio}, generate_audio={use_generate_audio}, resolution={use_resolution}",
        flush=True,
    )

    token = subprocess.check_output(["gcloud", "auth", "print-access-token"], shell=True).strip().decode("utf-8")

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8",
    }

    api_url = (
        f"https://{LOCATION}-aiplatform.googleapis.com/v1/projects/{PROJECT_ID}/locations/"
        f"{LOCATION}/publishers/google/models/{use_model_id}:predictLongRunning"
    )

    video_b64 = base64.b64encode(video_bytes).decode("ascii")

    request_body = {
        "instances": [
            {
                "prompt": PROMPT,
                "video": {
                    "bytesBase64Encoded": video_b64,
                    "mimeType": video_mime,
                },
            }
        ],
        "parameters": {
            "storageUri": storage_uri,
            "sampleCount": use_sample_count,
            "aspectRatio": use_aspect_ratio,
            "resolution": use_resolution,
            "generateAudio": use_generate_audio,
        },
    }

    print("[extend_video] Sending generation request...", flush=True)
    response = requests.post(api_url, headers=headers, json=request_body)
    resp_json = response.json()
    print(f"[extend_video] Generation request response: {resp_json}", flush=True)
    operation_name = resp_json.get("name")
    if not operation_name:
        raise RuntimeError("Failed to get operation ID")

    fetch_api = (
        f"https://{LOCATION}-aiplatform.googleapis.com/v1/projects/{PROJECT_ID}/locations/"
        f"{LOCATION}/publishers/google/models/{use_model_id}:fetchPredictOperation"
    )
    fetch_body = {"operationName": operation_name}

    while True:
        print("[extend_video] Polling operation status...", flush=True)
        poll_response = requests.post(fetch_api, headers=headers, json=fetch_body)
        poll_json = poll_response.json()
        print(f"[extend_video] Poll result: {poll_json}", flush=True)
        if poll_json.get("done"):
            break
        time.sleep(15)

    client = storage.Client()
    uri_wo_scheme = storage_uri.replace("gs://", "", 1)
    bucket_name, _, object_prefix = uri_wo_scheme.partition("/")
    bucket = client.bucket(bucket_name)
    prefix = object_prefix

    print(f"[extend_video] Searching blobs in bucket '{bucket_name}' with prefix '{prefix}'", flush=True)
    blobs = bucket.list_blobs(prefix=prefix)
    for blob in blobs:
        if blob.name.endswith((".mp4", ".mov")):
            print(f"[extend_video] Found video blob: {blob.name}", flush=True)
            file_bytes = blob.download_as_bytes()
            filename = blob.name.rsplit("/", 1)[-1]
            print(f"[extend_video] Downloaded {filename} ({len(file_bytes)} bytes)", flush=True)
            return file_bytes, filename

    raise RuntimeError("Generated video was not found in the storage bucket")


