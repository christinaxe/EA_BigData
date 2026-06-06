"""
Kaggle → Cloudflare R2 ingestion (one-time).

Downloads the TripAdvisor European Restaurant dataset from Kaggle and uploads
the raw CSV to R2, preserving it as an immutable source-of-truth layer.

Usage:
    python pipeline/ingestion.py

Requirements:
    - Kaggle API credentials in ~/.kaggle/kaggle.json  (or KAGGLE_USERNAME /
      KAGGLE_KEY env vars)
    - R2 credentials in config/.env  (R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY,
      R2_ENDPOINT, R2_BUCKET_NAME)
    - pip install kaggle boto3 python-dotenv tqdm
"""

import os
import zipfile
import tempfile
from pathlib import Path
from dotenv import load_dotenv
import boto3
from botocore.config import Config
from tqdm import tqdm

load_dotenv(Path(__file__).parent.parent / ".env")

KAGGLE_DATASET = "stefanoleone992/tripadvisor-european-restaurants"
KAGGLE_FILENAME = "tripadvisor_european_restaurants.csv"
R2_KEY = f"raw/tripadvisor/{KAGGLE_FILENAME}"


def r2_client():
    return boto3.client(
        "s3",
        endpoint_url=os.environ["R2_ENDPOINT"],
        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
        config=Config(signature_version="s3v4"),
        region_name="auto",
    )


def already_uploaded(client, bucket: str, key: str) -> bool:
    try:
        client.head_object(Bucket=bucket, Key=key)
        return True
    except client.exceptions.ClientError:
        return False


def upload_with_progress(client, local_path: Path, bucket: str, key: str):
    size = local_path.stat().st_size
    with tqdm(total=size, unit="B", unit_scale=True, desc="Uploading to R2") as bar:
        client.upload_file(
            str(local_path),
            bucket,
            key,
            Callback=lambda n: bar.update(n),
        )


def main():
    bucket = os.environ["R2_BUCKET_NAME"]
    client = r2_client()

    if already_uploaded(client, bucket, R2_KEY):
        print(f"Already exists in R2: s3://{bucket}/{R2_KEY} — skipping.")
        return

    # Import here so the script fails early if kaggle isn't installed
    from kaggle.api.kaggle_api_extended import KaggleApi

    api = KaggleApi()
    api.authenticate()

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        print(f"Downloading {KAGGLE_DATASET} from Kaggle…")
        api.dataset_download_files(KAGGLE_DATASET, path=tmp_path, quiet=False)

        zip_path = tmp_path / f"{KAGGLE_DATASET.split('/')[-1]}.zip"
        if not zip_path.exists():
            # Some datasets download without the dataset-name prefix
            zips = list(tmp_path.glob("*.zip"))
            if not zips:
                raise FileNotFoundError(f"No zip file found in {tmp_path}")
            zip_path = zips[0]

        print("Extracting…")
        with zipfile.ZipFile(zip_path) as zf:
            zf.extract(KAGGLE_FILENAME, tmp_path)

        csv_path = tmp_path / KAGGLE_FILENAME
        print(f"Uploading to s3://{bucket}/{R2_KEY}…")
        upload_with_progress(client, csv_path, bucket, R2_KEY)

    print("Done.")


if __name__ == "__main__":
    main()
