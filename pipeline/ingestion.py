"""
Kaggle → raw data lake ingestion (one-time).

Downloads the TripAdvisor European Restaurant dataset (CC0) from Kaggle, keeps
a local copy in data/raw/ (gitignored, used by create_sample.py) and uploads
the untouched CSV to the S3-compatible raw layer, the immutable source of truth.

The raw layer is the local SeaweedFS container by default (`make docker-up`), but
any S3-compatible store works by pointing S3_ENDPOINT at it (Cloudflare R2,
Backblaze B2, AWS S3).

Usage:
    make ingest                          # download + upload
    python pipeline/ingestion.py --skip-upload   # download only

Requirements:
    - pip install kagglehub boto3 tqdm python-dotenv (in requirements-pipeline.txt)
    - S3_ENDPOINT, S3_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY, S3_BUCKET in .env
    - No Kaggle account needed: the dataset is public, and kagglehub downloads
      public datasets anonymously. If Kaggle ever refuses that, set
      KAGGLE_API_TOKEN (kaggle.com → Settings → API) and re-run.
"""

import argparse
import os
import shutil
import zipfile
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).parent.parent
load_dotenv(PROJECT_ROOT / ".env")

KAGGLE_DATASET = "stefanoleone992/tripadvisor-european-restaurants"
KAGGLE_FILENAME = "tripadvisor_european_restaurants.csv"
LOCAL_RAW = PROJECT_ROOT / "data" / "raw" / KAGGLE_FILENAME
S3_KEY = f"raw/tripadvisor/{KAGGLE_FILENAME}"


def s3_client():
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT"],
        aws_access_key_id=os.environ["S3_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["S3_SECRET_ACCESS_KEY"],
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        region_name=os.environ.get("S3_REGION", "auto"),
    )


def already_uploaded(client, bucket: str, key: str) -> bool:
    from botocore.exceptions import ClientError

    try:
        client.head_object(Bucket=bucket, Key=key)
        return True
    except ClientError:
        return False


def download_from_kaggle(dest: Path) -> None:
    import kagglehub

    print(f"Downloading {KAGGLE_DATASET} from Kaggle (~680 MB)…")
    # Returns the directory holding the extracted dataset files (in kagglehub's
    # cache, ~/.cache/kagglehub/ by default).
    download_dir = Path(kagglehub.dataset_download(KAGGLE_DATASET))

    matches = list(download_dir.rglob(KAGGLE_FILENAME))
    if not matches:
        zips = list(download_dir.rglob("*.zip"))
        if not zips:
            raise FileNotFoundError(f"{KAGGLE_FILENAME} not found under {download_dir}")
        print("Extracting…")
        with zipfile.ZipFile(zips[0]) as zf:
            zf.extract(KAGGLE_FILENAME, download_dir)
        matches = [download_dir / KAGGLE_FILENAME]

    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(matches[0], dest)
    print(f"Saved raw CSV to {dest}")


def upload_with_progress(client, local_path: Path, bucket: str, key: str) -> None:
    from tqdm import tqdm

    size = local_path.stat().st_size
    with tqdm(total=size, unit="B", unit_scale=True, desc="Uploading") as bar:
        client.upload_file(str(local_path), bucket, key, Callback=bar.update)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--skip-upload", action="store_true",
        help="Only download to data/raw/, don't upload to object storage",
    )
    args = parser.parse_args()

    if LOCAL_RAW.exists():
        print(f"Raw CSV already present at {LOCAL_RAW} — skipping download.")
    else:
        download_from_kaggle(LOCAL_RAW)

    if args.skip_upload:
        return

    bucket = os.environ.get("S3_BUCKET", "tripadvisor-raw")
    client = s3_client()
    # Append-only raw layer: never overwrite an existing object.
    if already_uploaded(client, bucket, S3_KEY):
        print(f"Already in object storage: s3://{bucket}/{S3_KEY} — skipping upload.")
        return

    print(f"Uploading to s3://{bucket}/{S3_KEY} ({os.environ['S3_ENDPOINT']})…")
    upload_with_progress(client, LOCAL_RAW, bucket, S3_KEY)
    print("Done.")


if __name__ == "__main__":
    main()
