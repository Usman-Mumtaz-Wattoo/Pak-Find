"""Image search colour vectors: real decoding only, no byte-hash fallback (2026-12 audit)."""

import io

from PIL import Image

from app.services import image_search_service as svc


def _photo(base: tuple[int, int, int], *, brighten: int = 0, fmt: str = "PNG", size: int = 64) -> bytes:
    """A photo-like test image: a shaded gradient around ``base`` (not a flat colour)."""
    img = Image.new("RGB", (size, size))
    px = img.load()
    for x in range(size):
        for y in range(size):
            shade = (x + y) * 60 // (2 * size) - 30 + brighten
            px[x, y] = tuple(max(0, min(255, c + shade)) for c in base)
    buf = io.BytesIO()
    img.save(buf, format=fmt, **({"quality": 85} if fmt == "JPEG" else {}))
    return buf.getvalue()


def test_undecodable_bytes_give_no_vector():
    # Earlier code hashed raw bytes into a fake "visual" vector; now nothing is returned.
    assert svc.extract_visual_feature_vector(b"\x89PNG\r\n\x1a\n" + b"garbage" * 20) is None


def test_same_photo_reencoded_scores_high_and_different_colours_low():
    red = svc.extract_visual_feature_vector(_photo((190, 40, 40)))
    red2 = svc.extract_visual_feature_vector(_photo((190, 40, 40), brighten=4, fmt="JPEG", size=80))
    blue = svc.extract_visual_feature_vector(_photo((30, 50, 200)))
    assert red and red2 and blue and len(red) == 48
    assert svc.cosine_similarity(red, red2) >= svc.SIMILARITY_THRESHOLD
    assert svc.cosine_similarity(red, blue) < svc.SIMILARITY_THRESHOLD


def test_own_media_url_pattern_rejects_external_urls():
    assert svc._OWN_MEDIA_URL.match("/api/v1/media/0b6f7c1e-2f3a-4a5b-9c8d-1e2f3a4b5c6d")
    assert not svc._OWN_MEDIA_URL.match("https://evil.example/api/v1/media/0b6f7c1e-2f3a-4a5b-9c8d-1e2f3a4b5c6d")
    assert not svc._OWN_MEDIA_URL.match("/api/v1/media/../secrets")
