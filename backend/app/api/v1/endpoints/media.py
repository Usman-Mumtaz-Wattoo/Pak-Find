"""Product photo upload and delivery (Batch 11).

POST /media/product-images  (seller)  multipart "file" -> {id, url}
GET  /media/{id}            (public)  the image bytes

Photos are stored in PostgreSQL (see app.models.media) because free hosting has no
persistent disk. The returned ``url`` ("/api/v1/media/<id>") is accepted as a product
``image_url`` alongside absolute https links.
"""

import hashlib
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user, get_db
from app.models.media import MediaFile
from app.models.user import User
from app.services import media_storage_service, rate_limit_service, seller_service
from app.services.storage_service import read_upload_limited

router = APIRouter()

MAX_MEDIA_BYTES = 2 * 1024 * 1024  # 2 MB per photo
MAX_FILES_PER_SELLER = 600
UPLOADS_PER_HOUR = 60
MEDIA_URL_PREFIX = "/api/v1/media/"


def detect_image_type(data: bytes) -> Optional[str]:
    """JPEG, PNG or WebP, decided by the file's own bytes (never by its name or declared type)."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


class MediaUploadResponse(BaseModel):
    id: uuid.UUID
    url: str
    content_type: str
    size_bytes: int
    storage_provider: str = "postgres"
    object_key: Optional[str] = None


@router.post(
    "/product-images",
    response_model=MediaUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a product photo (seller)",
)
async def upload_product_image(
    file: UploadFile = File(..., description="JPEG, PNG or WebP, up to 2 MB"),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> MediaUploadResponse:
    seller = await seller_service.get_seller_by_user_id(db, current_user.id)
    if seller is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only sellers with a store can upload product photos.")
    await rate_limit_service.hit(db, "media_upload", str(seller.id), limit=UPLOADS_PER_HOUR, window_seconds=3600)

    data = await read_upload_limited(file, MAX_MEDIA_BYTES)
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The file is empty.")
    content_type = detect_image_type(data)
    if content_type is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Upload a JPEG, PNG or WebP photo.")

    count = (await db.execute(select(func.count()).select_from(MediaFile).where(MediaFile.seller_id == seller.id))).scalar_one()
    if count >= MAX_FILES_PER_SELLER:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Your store has reached the photo limit.")

    stored = media_storage_service.store_product_image(seller.id, data, content_type)
    media = MediaFile(
        seller_id=seller.id,
        content_type=content_type,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        storage_provider=stored.storage_provider,
        object_key=stored.object_key,
        original_filename=(file.filename or "")[:255] or None,
        data=stored.data,
    )
    db.add(media)
    await db.commit()
    return MediaUploadResponse(
        id=media.id,
        url=f"{MEDIA_URL_PREFIX}{media.id}",
        content_type=content_type,
        size_bytes=len(data),
        storage_provider=media.storage_provider,
        object_key=media.object_key,
    )


@router.get("/{media_id}", summary="Product photo (public)", response_class=Response)
async def get_media(media_id: uuid.UUID, db: AsyncSession = Depends(get_db)) -> Response:
    media = await db.get(MediaFile, media_id)
    if media is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo not found.")
    body = media_storage_service.load_product_image_bytes(media.storage_provider, media.object_key, media.data)
    if body is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo data not found.")
    return Response(
        content=body,
        media_type=media.content_type,
        headers={
            # Content never changes for an id, so browsers and CDNs may keep it.
            "Cache-Control": "public, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "ETag": f'"{media.sha256}"',
        },
    )


@router.delete("/{media_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete an uploaded product photo (seller)")
async def delete_media(
    media_id: uuid.UUID,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    seller = await seller_service.get_seller_by_user_id(db, current_user.id)
    if seller is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only sellers can delete product photos.")
    media = await db.get(MediaFile, media_id)
    if media is None or media.seller_id != seller.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo not found.")
    media_storage_service.delete_product_image_object(media.storage_provider, media.object_key)
    await db.delete(media)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
