import requests
import time
import subprocess
import base64
from typing import Optional, Tuple, List, Tuple as Tup
from dotenv import load_dotenv
from google.cloud import storage
from text import get_next_storage_uri, PROJECT_ID, LOCATION


load_dotenv()


MODEL_ID = "veo-2.0-generate-exp"
ASPECT_RATIO = "16:9"
SAMPLE_COUNT = 1
GENERATE_AUDIO = False
RESOLUTION = "720p"

# Разрешенные модели: только Veo 2.0 exp (по вашей таблице)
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


def generate_video_from_reference_images_bytes(
    user_prompt: str,
    asset_images: List[Tup[bytes, str]],
    style_images: List[Tup[bytes, str]],
    username: str,
    model_id: Optional[str] = None,
    sample_count: Optional[int] = None,
    aspect_ratio: Optional[str] = None,
    generate_audio: Optional[bool] = None,
    resolution: Optional[str] = None,
    duration_seconds: Optional[int] = None,
) -> Tuple[bytes, str]:
    """
    Генерация видео по тексту с референсными изображениями:
    - asset_images: список (bytes, mime) 1-3 изображений объекта
    - style_images: список (bytes, mime) 1-3 изображений стиля
    Возвращает (video_bytes, filename).
    """
    if not asset_images:
        raise ValueError("At least one asset image is required")
    for _, mime in asset_images:
        if not (mime and mime.startswith("image/")):
            raise ValueError("Asset image mime type must start with 'image/'")
    for _, mime in style_images:
        if not (mime and mime.startswith("image/")):
            raise ValueError("Style image mime type must start with 'image/'")

    PROMPT = user_prompt
    storage_uri = get_next_storage_uri(username)

    print(f"[ref_images] STORAGE_URI = {storage_uri}", flush=True)
    print(f"[ref_images] PROMPT = {PROMPT}", flush=True)
    print(f"[ref_images] assets={len(asset_images)}, styles={len(style_images)}", flush=True)

    provided_model = model_id or MODEL_ID
    use_model_id = provided_model if provided_model in ALLOWED_MODELS else ALLOWED_MODELS[0]
    use_sample_count = sample_count if sample_count is not None else SAMPLE_COUNT
    requested_aspect_ratio = aspect_ratio or ASPECT_RATIO
    use_aspect_ratio = normalize_aspect_ratio(use_model_id, requested_aspect_ratio)
    use_generate_audio = GENERATE_AUDIO if generate_audio is None else generate_audio
    use_resolution = resolution or RESOLUTION

    print(
        f"[ref_images] Config: model_id={use_model_id}, sample_count={use_sample_count}, "
        f"aspect_ratio={use_aspect_ratio}, generate_audio={use_generate_audio}, resolution={use_resolution}, "
        f"durationSeconds={duration_seconds}",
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

    reference_images = []
    # Some models (e.g., veo-2.0-*) do not support mixing asset and style references together.
    # If mixing is not supported, prefer using asset references only; if none, fall back to style.
    allow_mixed = not (use_model_id.startswith("veo-2.0"))
    use_assets_only = (not allow_mixed) and (len(asset_images) > 0)
    use_styles_only = (not allow_mixed) and (len(asset_images) == 0) and (len(style_images) > 0)

    if use_assets_only:
        print("[ref_images] Model does not support mixed references; using asset images only", flush=True)
        for img_bytes, mime in asset_images[:3]:
            reference_images.append({
                "image": {
                    "bytesBase64Encoded": base64.b64encode(img_bytes).decode("ascii"),
                    "mimeType": mime,
                },
                "referenceType": "asset",
            })
    elif use_styles_only:
        print("[ref_images] Model does not support mixed references; using style images only", flush=True)
        for img_bytes, mime in style_images[:3]:
            reference_images.append({
                "image": {
                    "bytesBase64Encoded": base64.b64encode(img_bytes).decode("ascii"),
                    "mimeType": mime,
                },
                "referenceType": "style",
            })
    else:
        for img_bytes, mime in asset_images[:3]:
            reference_images.append({
                "image": {
                    "bytesBase64Encoded": base64.b64encode(img_bytes).decode("ascii"),
                    "mimeType": mime,
                },
                "referenceType": "asset",
            })
        for img_bytes, mime in style_images[:3]:
            reference_images.append({
                "image": {
                    "bytesBase64Encoded": base64.b64encode(img_bytes).decode("ascii"),
                    "mimeType": mime,
                },
                "referenceType": "style",
            })

    parameters = {
        "storageUri": storage_uri,
        "sampleCount": use_sample_count,
        "aspectRatio": use_aspect_ratio,
        "resolution": use_resolution,
        "generateAudio": use_generate_audio,
    }
    if duration_seconds is not None:
        parameters["durationSeconds"] = duration_seconds

    request_body = {
        "instances": [
            {
                "prompt": PROMPT,
                "referenceImages": reference_images,
            }
        ],
        "parameters": parameters,
    }

    print("[ref_images] Sending generation request...", flush=True)
    response = requests.post(api_url, headers=headers, json=request_body)
    if not response.ok:
        raise RuntimeError(f"Generation request failed: HTTP {response.status_code} {response.text}")
    resp_json = response.json()
    print(f"[ref_images] Generation request response: {resp_json}", flush=True)
    operation_name = resp_json.get("name")
    if not operation_name:
        raise RuntimeError("Failed to get operation ID")

    fetch_api = (
        f"https://{LOCATION}-aiplatform.googleapis.com/v1/projects/{PROJECT_ID}/locations/"
        f"{LOCATION}/publishers/google/models/{use_model_id}:fetchPredictOperation"
    )
    fetch_body = {"operationName": operation_name}

    while True:
        print("[ref_images] Polling operation status...", flush=True)
        poll_response = requests.post(fetch_api, headers=headers, json=fetch_body)
        if not poll_response.ok:
            raise RuntimeError(f"Poll failed: HTTP {poll_response.status_code} {poll_response.text}")
        poll_json = poll_response.json()
        print(f"[ref_images] Poll result: {poll_json}", flush=True)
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

    client = storage.Client()
    uri_wo_scheme = storage_uri.replace("gs://", "", 1)
    bucket_name, _, object_prefix = uri_wo_scheme.partition("/")
    bucket = client.bucket(bucket_name)
    prefix = object_prefix

    print(f"[ref_images] Searching blobs in bucket '{bucket_name}' with prefix '{prefix}'", flush=True)
    for attempt in range(6):  # ~30s max
        blobs = bucket.list_blobs(prefix=prefix)
        for blob in blobs:
            if blob.name.endswith((".mp4", ".mov")):
                print(f"[ref_images] Found video blob: {blob.name}", flush=True)
                file_bytes = blob.download_as_bytes()
                filename = blob.name.rsplit("/", 1)[-1]
                print(f"[ref_images] Downloaded {filename} ({len(file_bytes)} bytes)", flush=True)
                return file_bytes, filename
        if attempt < 5:
            time.sleep(5)

    raise RuntimeError("Generated video was not found in the storage bucket")


