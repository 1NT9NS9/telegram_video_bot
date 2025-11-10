import os
import time
from datetime import datetime
from dotenv import load_dotenv
from google.cloud import storage


def log(message: str) -> None:
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{now} UTC] {message}", flush=True)


def delete_all_objects(bucket_name: str, object_prefix: str) -> int:
    """
    Deletes all objects in the specified GCS bucket under the given prefix.

    Returns the number of deleted objects.
    """
    client = storage.Client()
    bucket = client.bucket(bucket_name)

    deleted_count = 0
    for blob in bucket.list_blobs(prefix=object_prefix or None):
        log(f"Deleting: gs://{bucket_name}/{blob.name}")
        blob.delete()
        deleted_count += 1

    return deleted_count


def main() -> None:
    load_dotenv()

    bucket_name = os.getenv("BUCKET_NAME", "interesting-story")
    object_prefix = os.getenv("OBJECT_PREFIX", "")  # e.g. "train/"; empty means whole bucket
    interval_seconds_str = os.getenv("CLEAN_INTERVAL_SECONDS", "3600")  # default: 1 hour

    try:
        interval_seconds = int(interval_seconds_str)
    except ValueError:
        raise RuntimeError("CLEAN_INTERVAL_SECONDS must be an integer number of seconds")

    log(f"Cleaner started for bucket='{bucket_name}', prefix='{object_prefix}', interval={interval_seconds}s")
    log("Press Ctrl+C to stop.")

    try:
        while True:
            try:
                log("Starting cleanup cycle...")
                deleted = delete_all_objects(bucket_name, object_prefix)
                log(f"Cleanup finished. Deleted objects: {deleted}")
            except Exception as e:
                log(f"Cleanup error: {e!r}")

            log(f"Sleeping for {interval_seconds} seconds...")
            time.sleep(interval_seconds)
    except KeyboardInterrupt:
        log("Cleaner stopped by user.")


if __name__ == "__main__":
    main()


