"""Product image storage abstraction supporting PostgreSQL (default) and S3 / Cloudflare R2.

Credentials stay strictly on the backend via environment variables.
When MEDIA_STORAGE_PROVIDER is 's3' or 'r2' and credentials/boto3 are configured,
uploads are persisted in the configured bucket under a safe generated object key
(never trusting client-supplied filenames or extensions).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Optional

from fastapi import HTTPException, status

from app.core.config import settings

MIME_TO_EXT = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}


@dataclass(frozen=True)
class StoredMediaObject:
    storage_provider: str
    object_key: Optional[str]
    data: Optional[bytes]


def build_safe_object_key(seller_id: uuid.UUID, content_type: str) -> str:
    ext = MIME_TO_EXT.get(content_type)
    if ext is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported image type.")
    return f"products/{seller_id}/{uuid.uuid4().hex}.{ext}"


def _build_s3_client():
    if not (settings.S3_BUCKET and settings.S3_ACCESS_KEY_ID and settings.S3_SECRET_ACCESS_KEY):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="S3/R2 object storage is selected but credentials are not configured.",
        )
    try:
        import boto3  # type: ignore[import-untyped]
    except ImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="S3/R2 storage requires the optional 'boto3' package.",
        ) from exc

    kwargs: dict = {
        "aws_access_key_id": settings.S3_ACCESS_KEY_ID,
        "aws_secret_access_key": settings.S3_SECRET_ACCESS_KEY,
        "region_name": settings.S3_REGION or "auto",
    }
    if settings.S3_ENDPOINT_URL:
        kwargs["endpoint_url"] = settings.S3_ENDPOINT_URL
    return boto3.client("s3", **kwargs)


def store_product_image(
    seller_id: uuid.UUID,
    data: bytes,
    content_type: str,
) -> StoredMediaObject:
    provider = (settings.MEDIA_STORAGE_PROVIDER or "postgres").lower()
    if provider == "postgres":
        return StoredMediaObject(storage_provider="postgres", object_key=None, data=data)

    if provider not in {"s3", "r2"}:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Unsupported MEDIA_STORAGE_PROVIDER '{provider}'.",
        )

    object_key = build_safe_object_key(seller_id, content_type)
    client = _build_s3_client()
    client.put_object(
        Bucket=settings.S3_BUCKET,
        Key=object_key,
        Body=data,
        ContentType=content_type,
        CacheControl="public, max-age=31536000, immutable",
    )
    return StoredMediaObject(storage_provider=provider, object_key=object_key, data=None)


def load_product_image_bytes(storage_provider: str, object_key: Optional[str], db_data: Optional[bytes]) -> Optional[bytes]:
    if storage_provider == "postgres" or db_data is not None:
        return db_data
    if storage_provider in {"s3", "r2"} and object_key:
        client = _build_s3_client()
        obj = client.get_object(Bucket=settings.S3_BUCKET, Key=object_key)
        return obj["Body"].read()
    return None


def delete_product_image_object(storage_provider: str, object_key: Optional[str]) -> None:
    if storage_provider in {"s3", "r2"} and object_key:
        client = _build_s3_client()
        client.delete_object(Bucket=settings.S3_BUCKET, Key=object_key)
