import requests
import time
import subprocess
import base64
from typing import Optional, Tuple
from dotenv import load_dotenv
from google.cloud import storage
from text import get_next_storage_uri, PROJECT_ID, LOCATION


# Load env (in case used independently)
load_dotenv()


# Default configuration (can be overridden per-call)
MODEL_ID = "veo-3.0-generate-preview"
ASPECT_RATIO = "16:9"
SAMPLE_COUNT = 1
GENERATE_AUDIO = False
RESOLUTION = "720p"

# Разрешенные модели: только линейка Veo 3.0 preview
ALLOWED_MODELS = [
    "veo-3.0-generate-preview",
    "veo-2.0-generate-001",
]


def generate_video_from_image(
    user_prompt: str,
    image_gcs_uri: str,
    username: str,
    model_id: Optional[str] = None,
    sample_count: Optional[int] = None,
    aspect_ratio: Optional[str] = None,
    generate_audio: Optional[bool] = None,
    resolution: Optional[str] = None,
) -> Tuple[bytes, str]:
    """
    Генерирует видео на основе текста и изображения (GCS URI).

    Возвращает кортеж (video_bytes, filename).
    """
    if not image_gcs_uri.startswith("gs://"):
        raise ValueError("image_gcs_uri must be a valid GCS URI starting with gs://")

    PROMPT = user_prompt

    # Per-user output location in GCS
    storage_uri = get_next_storage_uri(username)
    print(f"[generate_video_from_image] STORAGE_URI = {storage_uri}", flush=True)
    print(f"[generate_video_from_image] PROMPT = {PROMPT}", flush=True)
    print(f"[generate_video_from_image] IMAGE_GCS_URI = {image_gcs_uri}", flush=True)

    # Resolve config overrides
    provided_model = model_id or MODEL_ID
    use_model_id = provided_model if provided_model in ALLOWED_MODELS else ALLOWED_MODELS[0]
    use_sample_count = sample_count if sample_count is not None else SAMPLE_COUNT
    use_aspect_ratio = aspect_ratio or ASPECT_RATIO
    use_generate_audio = GENERATE_AUDIO if generate_audio is None else generate_audio
    use_resolution = resolution or RESOLUTION

    print(
        f"[generate_video_from_image] Config: model_id={use_model_id}, sample_count={use_sample_count}, "
        f"aspect_ratio={use_aspect_ratio}, generate_audio={use_generate_audio}, resolution={use_resolution}",
        flush=True,
    )

    # Get OAuth token via gcloud
    token = subprocess.check_output(
        ["gcloud", "auth", "print-access-token"],
        shell=True,
    ).strip().decode("utf-8")
    print("[generate_video_from_image] Got OAuth token via gcloud", flush=True)

    # Prepare request body
    request_body = {
        "instances": [
            {
                "prompt": PROMPT,
                "image": {"gcsUri": image_gcs_uri},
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

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8",
    }

    api_url = (
        f"https://{LOCATION}-aiplatform.googleapis.com/v1/projects/{PROJECT_ID}/locations/"
        f"{LOCATION}/publishers/google/models/{use_model_id}:predictLongRunning"
    )

    print("[generate_video_from_image] Sending generation request...", flush=True)
    response = requests.post(api_url, headers=headers, json=request_body)
    if not response.ok:
        raise RuntimeError(f"Generation request failed: HTTP {response.status_code} {response.text}")
    resp_json = response.json()
    print(f"[generate_video_from_image] Generation request response: {resp_json}", flush=True)
    operation_name = resp_json.get("name")
    if not operation_name:
        raise RuntimeError("Failed to get operation ID")

    # Poll until done
    fetch_api = (
        f"https://{LOCATION}-aiplatform.googleapis.com/v1/projects/{PROJECT_ID}/locations/"
        f"{LOCATION}/publishers/google/models/{use_model_id}:fetchPredictOperation"
    )
    fetch_body = {"operationName": operation_name}

    while True:
        print("[generate_video_from_image] Polling operation status...", flush=True)
        poll_response = requests.post(fetch_api, headers=headers, json=fetch_body)
        if not poll_response.ok:
            raise RuntimeError(f"Poll failed: HTTP {poll_response.status_code} {poll_response.text}")
        poll_json = poll_response.json()
        print(f"[generate_video_from_image] Poll result: {poll_json}", flush=True)
        if poll_json.get("done"):
            break
        time.sleep(15)

    # Handle operation result (errors or RAI filtering)
    if "error" in poll_json:
        err = poll_json["error"]
        raise RuntimeError(f"Generation failed: code={err.get('code')} message={err.get('message')}")
    op_resp = poll_json.get("response") or {}
    if isinstance(op_resp, dict):
        filtered_count = op_resp.get("raiMediaFilteredCount") or 0
        filtered_reasons = op_resp.get("raiMediaFilteredReasons")
        if filtered_count:
            reasons_str = ", ".join(filtered_reasons) if isinstance(filtered_reasons, list) else str(filtered_reasons)
            raise RuntimeError(f"Generation was blocked by safety filters: {reasons_str}")

    # Download generated video from GCS memory
    client = storage.Client()
    # Parse bucket + prefix from storage_uri, like gs://bucket/path/
    uri_wo_scheme = storage_uri.replace("gs://", "", 1)
    bucket_name, _, object_prefix = uri_wo_scheme.partition("/")
    bucket = client.bucket(bucket_name)
    prefix = object_prefix  # e.g., train/<username>/<NN>/

    print(
        f"[generate_video_from_image] Searching blobs in bucket '{bucket_name}' with prefix '{prefix}'",
        flush=True,
    )
    # Retry a few times to account for GCS listing eventual consistency
    for attempt in range(6):  # ~30s max
        blobs = bucket.list_blobs(prefix=prefix)
        for blob in blobs:
            if blob.name.endswith((".mp4", ".mov")):
                print(f"[generate_video_from_image] Found video blob: {blob.name}", flush=True)
                file_bytes = blob.download_as_bytes()
                filename = blob.name.rsplit("/", 1)[-1]
                print(
                    f"[generate_video_from_image] Downloaded {filename} ({len(file_bytes)} bytes)",
                    flush=True,
                )
                return file_bytes, filename
        if attempt < 5:
            time.sleep(5)

    raise RuntimeError("Generated video was not found in the storage bucket")


def generate_video_from_image_bytes(
    user_prompt: str,
    image_bytes: bytes,
    mime_type: str,
    username: str,
    model_id: Optional[str] = None,
    sample_count: Optional[int] = None,
    aspect_ratio: Optional[str] = None,
    generate_audio: Optional[bool] = None,
    resolution: Optional[str] = None,
) -> Tuple[bytes, str]:
    """
    Генерирует видео на основе текста и байтов изображения (Telegram upload).

    Возвращает (video_bytes, filename).
    """
    if not mime_type or not mime_type.startswith("image/"):
        raise ValueError("mime_type must be a valid image mime type, e.g. 'image/png'")

    PROMPT = user_prompt

    storage_uri = get_next_storage_uri(username)
    print(f"[generate_video_from_image_bytes] STORAGE_URI = {storage_uri}", flush=True)
    print(f"[generate_video_from_image_bytes] PROMPT = {PROMPT}", flush=True)
    print(f"[generate_video_from_image_bytes] MIME = {mime_type}", flush=True)

    # Resolve config overrides
    provided_model = model_id or MODEL_ID
    use_model_id = provided_model if provided_model in ALLOWED_MODELS else ALLOWED_MODELS[0]
    use_sample_count = sample_count if sample_count is not None else SAMPLE_COUNT
    use_aspect_ratio = aspect_ratio or ASPECT_RATIO
    use_generate_audio = GENERATE_AUDIO if generate_audio is None else generate_audio
    use_resolution = resolution or RESOLUTION

    print(
        f"[generate_video_from_image_bytes] Config: model_id={use_model_id}, sample_count={use_sample_count}, "
        f"aspect_ratio={use_aspect_ratio}, generate_audio={use_generate_audio}, resolution={use_resolution}",
        flush=True,
    )

    # Get OAuth token via gcloud
    token = subprocess.check_output(
        ["gcloud", "auth", "print-access-token"],
        shell=True,
    ).strip().decode("utf-8")
    print("[generate_video_from_image_bytes] Got OAuth token via gcloud", flush=True)

    # Base64 encode image bytes
    image_b64 = base64.b64encode(image_bytes).decode("ascii")

    # Prepare request body with inline bytes
    request_body = {
        "instances": [
            {
                "prompt": PROMPT,
                "image": {
                    "bytesBase64Encoded": image_b64,
                    "mimeType": mime_type,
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

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=utf-8",
    }

    api_url = (
        f"https://{LOCATION}-aiplatform.googleapis.com/v1/projects/{PROJECT_ID}/locations/"
        f"{LOCATION}/publishers/google/models/{use_model_id}:predictLongRunning"
    )

    print("[generate_video_from_image_bytes] Sending generation request...", flush=True)
    response = requests.post(api_url, headers=headers, json=request_body)
    if not response.ok:
        raise RuntimeError(f"Generation request failed: HTTP {response.status_code} {response.text}")
    resp_json = response.json()
    print(f"[generate_video_from_image_bytes] Generation request response: {resp_json}", flush=True)
    operation_name = resp_json.get("name")
    if not operation_name:
        raise RuntimeError("Failed to get operation ID")

    # Poll until done
    fetch_api = (
        f"https://{LOCATION}-aiplatform.googleapis.com/v1/projects/{PROJECT_ID}/locations/"
        f"{LOCATION}/publishers/google/models/{use_model_id}:fetchPredictOperation"
    )
    fetch_body = {"operationName": operation_name}

    while True:
        print("[generate_video_from_image_bytes] Polling operation status...", flush=True)
        poll_response = requests.post(fetch_api, headers=headers, json=fetch_body)
        if not poll_response.ok:
            raise RuntimeError(f"Poll failed: HTTP {poll_response.status_code} {poll_response.text}")
        poll_json = poll_response.json()
        print(f"[generate_video_from_image_bytes] Poll result: {poll_json}", flush=True)
        if poll_json.get("done"):
            break
        time.sleep(15)

    # Handle operation result (errors or RAI filtering)
    if "error" in poll_json:
        err = poll_json["error"]
        raise RuntimeError(f"Generation failed: code={err.get('code')} message={err.get('message')}")
    op_resp = poll_json.get("response") or {}
    if isinstance(op_resp, dict):
        filtered_count = op_resp.get("raiMediaFilteredCount") or 0
        filtered_reasons = op_resp.get("raiMediaFilteredReasons")
        if filtered_count:
            reasons_str = ", ".join(filtered_reasons) if isinstance(filtered_reasons, list) else str(filtered_reasons)
            raise RuntimeError(f"Generation was blocked by safety filters: {reasons_str}")

    # Download generated video from GCS
    client = storage.Client()
    uri_wo_scheme = storage_uri.replace("gs://", "", 1)
    bucket_name, _, object_prefix = uri_wo_scheme.partition("/")
    bucket = client.bucket(bucket_name)
    prefix = object_prefix

    print(
        f"[generate_video_from_image_bytes] Searching blobs in bucket '{bucket_name}' with prefix '{prefix}'",
        flush=True,
    )
    for attempt in range(6):  # ~30s max
        blobs = bucket.list_blobs(prefix=prefix)
        for blob in blobs:
            if blob.name.endswith((".mp4", ".mov")):
                print(f"[generate_video_from_image_bytes] Found video blob: {blob.name}", flush=True)
                file_bytes = blob.download_as_bytes()
                filename = blob.name.rsplit("/", 1)[-1]
                print(
                    f"[generate_video_from_image_bytes] Downloaded {filename} ({len(file_bytes)} bytes)",
                    flush=True,
                )
                return file_bytes, filename
        if attempt < 5:
            time.sleep(5)

    raise RuntimeError("Generated video was not found in the storage bucket")


