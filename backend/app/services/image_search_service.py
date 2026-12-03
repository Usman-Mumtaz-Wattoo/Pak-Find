"""Image-Based Product Discovery Service.

Validates uploaded images securely and checks for configured visual embedding
infrastructure. When no vision embedding model / pgvector index is configured,
returns an honest BLOCKED status instead of fabricating visual similarity.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import uuid
from typing import List, Optional

from fastapi import HTTPException, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.search import ProductEmbedding
from app.schemas.search import ProductSearchSummary, SearchFilterParams
from app.services import search_service

# Colour histograms are a weak signal: unrelated photos with similar palettes can score 0.8-0.9.
# Keep only very close matches and say in the response that this is colour/tone similarity.
SIMILARITY_THRESHOLD = 0.90

ALLOWED_IMAGE_MIME_TYPES = frozenset({"image/jpeg", "image/png", "image/webp"})


class ImageSearchResponse(BaseModel):
    status: str  # "blocked_missing_embedding_model" | "ok"
    capability_status: str
    message: str
    image_sha256: str
    content_type: str
    size_bytes: int
    width: Optional[int] = None
    height: Optional[int] = None
    required_infrastructure: List[str] = Field(default_factory=list)
    items: List[ProductSearchSummary] = Field(default_factory=list)
    total: int = 0


def _detect_image_magic(data: bytes) -> Optional[str]:
    if len(data) < 12:
        return None
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _extract_dimensions(data: bytes) -> tuple[Optional[int], Optional[int]]:
    try:
        import io
        from PIL import Image

        with Image.open(io.BytesIO(data)) as img:
            return img.size
    except Exception:
        return None, None


def extract_visual_feature_vector(data: bytes) -> Optional[list[float]]:
    """Compute a 48-dimensional L2-normalised colour-histogram vector (16 soft bins per RGB channel).

    This is a colour/tone similarity signal, not object recognition. It needs Pillow to decode the
    image; when the image cannot be decoded no vector is returned (earlier code hashed the raw
    compressed bytes instead, which produced meaningless "similarity" scores).
    """
    try:
        import io
        from PIL import Image

        with Image.open(io.BytesIO(data)) as img:
            rgb = img.convert("RGB").resize((64, 64))
            hist = rgb.histogram()  # 768 bins: 256 R + 256 G + 256 B
    except Exception:
        return None
    # Soft binning: each intensity is shared between its two nearest bin centres, so near-identical
    # colours that straddle a bin edge still score as similar.
    bins: list[float] = [0.0] * 48
    for channel in range(3):
        base = channel * 16
        for value in range(256):
            count = hist[channel * 256 + value]
            if not count:
                continue
            pos = (value + 0.5) / 16.0 - 0.5
            lo = math.floor(pos)
            weight = pos - lo
            bins[base + min(max(lo, 0), 15)] += count * (1.0 - weight)
            bins[base + min(max(lo + 1, 0), 15)] += count * weight
    norm = math.sqrt(sum(v * v for v in bins))
    if norm <= 0.0:
        return None
    return [round(v / norm, 6) for v in bins]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return dot / (na * nb)


async def index_product_image_vector(db: AsyncSession, product_id: uuid.UUID, image_bytes: bytes) -> bool:
    """Persist visual feature vector onto ProductEmbedding for a product."""
    vec = extract_visual_feature_vector(image_bytes)
    if vec is None:
        return False
    emb = await db.scalar(select(ProductEmbedding).where(ProductEmbedding.product_id == product_id))
    if emb is None:
        emb = await search_service.sync_product_embedding(db, product_id)
    emb.image_vector_json = json.dumps(vec)
    await db.commit()
    return True


_OWN_MEDIA_URL = re.compile(r"^/api/v1/media/([0-9a-fA-F-]{36})$")


async def reindex_product_from_own_media(db: AsyncSession, product_id: uuid.UUID) -> bool:
    """Index the colour vector of a product's primary photo when it is a PakFind-hosted upload.

    Only photos uploaded through ``POST /media/product-images`` by the product's own seller are read;
    external URLs are never fetched (no server-side requests to seller-supplied hosts). Never raises:
    indexing must not block saving a product.
    """
    from app.models.media import MediaFile
    from app.models.product import Product, ProductImage
    from app.services import media_storage_service

    try:
        product = await db.get(Product, product_id)
        if product is None:
            return False
        images = (
            await db.execute(
                select(ProductImage)
                .where(ProductImage.product_id == product_id)
                .order_by(ProductImage.is_primary.desc(), ProductImage.display_order)
            )
        ).scalars().all()
        for image in images:
            match = _OWN_MEDIA_URL.match(image.image_url or "")
            if not match:
                continue
            media = await db.get(MediaFile, uuid.UUID(match.group(1)))
            if media is None or media.seller_id != product.seller_id:
                continue
            body = media_storage_service.load_product_image_bytes(media.storage_provider, media.object_key, media.data)
            if body:
                return await index_product_image_vector(db, product_id, body)
        return False
    except Exception:  # pragma: no cover - defensive; logged by caller context
        await db.rollback()
        return False


async def search_by_image(
    db: AsyncSession,
    file: UploadFile,
    *,
    fallback_query: Optional[str] = None,
    city: Optional[str] = None,
    limit: int = 10,
) -> ImageSearchResponse:
    content_type = (file.content_type or "").lower().strip()
    if content_type not in ALLOWED_IMAGE_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported image type '{content_type}'. Allowed: image/jpeg, image/png, image/webp.",
        )

    raw = await file.read(settings.MAX_SEARCH_IMAGE_BYTES + 1)
    if not raw:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded image is empty.")
    if len(raw) > settings.MAX_SEARCH_IMAGE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Image exceeds maximum allowed size of {settings.MAX_SEARCH_IMAGE_BYTES} bytes.",
        )

    detected_mime = _detect_image_magic(raw)
    if detected_mime is None or detected_mime != content_type:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Image file signature does not match declared JPEG/PNG/WEBP content type.",
        )

    sha256 = hashlib.sha256(raw).hexdigest()
    width, height = _extract_dimensions(raw)

    query_vec = extract_visual_feature_vector(raw)
    if query_vec is not None:
        try:
            exec_res = await db.execute(select(ProductEmbedding).where(ProductEmbedding.image_vector_json.is_not(None)))
            emb_rows = exec_res.scalars().all()
            if not isinstance(emb_rows, list):
                emb_rows = list(emb_rows)
        except Exception:
            emb_rows = []
        scored: list[tuple[float, uuid.UUID]] = []
        for row in emb_rows:
            try:
                vec = json.loads(row.image_vector_json or "[]")
                sim = cosine_similarity(query_vec, vec)
                if sim >= SIMILARITY_THRESHOLD:
                    scored.append((sim, row.product_id))
            except Exception:
                continue
        if scored:
            scored.sort(key=lambda pair: pair[0], reverse=True)
            sim_by_id = {pid: score for score, pid in scored[: min(limit, 20)]}
            # Collect the public summaries of the best-scoring products. Earlier code only looked
            # at the 50 newest listings, so older matches were silently dropped.
            matched: list[ProductSearchSummary] = []
            page = 1
            while len(matched) < len(sim_by_id) and page <= 20:
                res = await search_service.search_products(
                    db,
                    SearchFilterParams(city=city, page=page, page_size=100, listing_type="local_shop"),
                )
                matched.extend(it for it in res.items if it.id in sim_by_id)
                if page * 100 >= res.total:
                    break
                page += 1
            matched.sort(key=lambda it: sim_by_id.get(it.id, 0.0), reverse=True)
            if matched:
                return ImageSearchResponse(
                    status="ok",
                    capability_status="visual_similarity_local",
                    message=(
                        f"Found {len(matched)} listing(s) with similar colours and tones to your photo. "
                        "This compares colour histograms, not the exact item, so check each listing."
                    ),
                    image_sha256=sha256,
                    content_type=detected_mime,
                    size_bytes=len(raw),
                    width=width,
                    height=height,
                    required_infrastructure=[],
                    items=matched[:limit],
                    total=len(matched),
                )

    items: List[ProductSearchSummary] = []
    total = 0
    if fallback_query and fallback_query.strip():
        res = await search_service.search_products(
            db,
            SearchFilterParams(
                query=fallback_query.strip(),
                city=city,
                page=1,
                page_size=min(limit, 20),
            ),
        )
        items = res.items
        total = res.total

    return ImageSearchResponse(
        status="blocked_missing_embedding_model",
        capability_status="BLOCKED",
        message=(
            "Visual similarity embedding search is not active yet because no vision embedding model "
            "(e.g., CLIP/SigLIP) and pgvector image index are configured. "
            + (
                f"Returned {total} keyword-matched result(s) from your text hint instead."
                if fallback_query and fallback_query.strip()
                else "Provide a text description hint or configure a vision embedding pipeline."
            )
        ),
        image_sha256=sha256,
        content_type=detected_mime,
        size_bytes=len(raw),
        width=width,
        height=height,
        required_infrastructure=[
            "Vision embedding model (e.g., open_clip / SigLIP or external Vision Embedding API)",
            "pgvector extension enabled on PostgreSQL with product_image_embeddings vector index",
        ],
        items=items,
        total=total,
    )
