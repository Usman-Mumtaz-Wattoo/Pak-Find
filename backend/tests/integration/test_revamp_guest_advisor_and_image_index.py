"""2026-12 revamp: guest Shopping Advisor turns and automatic image-vector indexing.

Real HTTP against the real test database (STRICT_DB=1)."""

import io

from PIL import Image
from sqlalchemy import text

from tests.integration.conftest import create_product

pytestmark = __import__("pytest").mark.integration


def _png(color: tuple[int, int, int], brighten: int = 0) -> bytes:
    """Photo-like gradient around ``color`` (flat squares are not realistic input)."""
    img = Image.new("RGB", (64, 64))
    px = img.load()
    for x in range(64):
        for y in range(64):
            shade = (x + y) * 60 // 128 - 30 + brighten
            px[x, y] = tuple(max(0, min(255, c + shade)) for c in color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


async def test_guest_advisor_turn_uses_catalogue_and_stores_nothing(api, world, db_maker):
    w = await world()
    product = await create_product(api, w["seller"], w["category_id"], title="Black Cotton Kurta", price=450_000)

    r = await api.post(
        "/api/v1/shopping-advisor/guest/turn",
        json={"message": "black kurta under 5000", "preferences": {"color": "black", "evil": "x" * 5000}},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["session_id"] is None
    assert any(rec["product_id"] == product["id"] for rec in body["recommendations"])
    assert "evil" not in body["extracted_preferences"]
    # Recommendation prices are the catalogue's, never invented.
    rec = next(rec for rec in body["recommendations"] if rec["product_id"] == product["id"])
    assert rec["price_paisa"] == 450_000

    async with db_maker() as s:
        assert (await s.execute(text("SELECT count(*) FROM shopping_advisor_sessions"))).scalar_one() == 0
        assert (await s.execute(text("SELECT count(*) FROM shopping_advisor_messages"))).scalar_one() == 0

    # Saved sessions still require an account.
    assert (await api.get("/api/v1/shopping-advisor/sessions")).status_code == 401
    bad = await api.post("/api/v1/shopping-advisor/guest/turn", json={"message": "x"})
    assert bad.status_code == 422


async def test_guest_advisor_is_rate_limited(api, world):
    await world()
    codes = [
        (await api.post("/api/v1/shopping-advisor/guest/turn", json={"message": "lawn suit"})).status_code
        for _ in range(31)
    ]
    assert codes[:30] == [200] * 30
    assert codes[30] == 429


async def test_uploaded_product_photo_is_indexed_for_image_search(api, world):
    w = await world()
    seller = w["seller"]
    up = await api.post(
        "/api/v1/media/product-images",
        headers={k: v for k, v in seller.headers.items()},
        files={"file": ("red.png", _png((190, 40, 40)), "image/png")},
    )
    assert up.status_code in (200, 201), up.text
    url = up.json()["url"]
    product = await create_product(
        api, seller, w["category_id"], title="Red Shawl",
        images=[{"image_url": url, "alt_text": "Red shawl", "display_order": 0, "is_primary": True}],
    )

    red_query = await api.post(
        "/api/v1/search/image", files={"file": ("q.png", _png((190, 40, 40), brighten=4), "image/png")}
    )
    assert red_query.status_code == 200, red_query.text
    data = red_query.json()
    assert data["capability_status"] == "visual_similarity_local"
    assert [i["id"] for i in data["items"]] == [product["id"]]

    blue_query = await api.post(
        "/api/v1/search/image", files={"file": ("q.png", _png((30, 50, 200)), "image/png")}
    )
    assert blue_query.json()["capability_status"] == "BLOCKED"  # no close colour match: honest fallback


async def test_seed_demo_publishes_labelled_demo_reels_once(api, db_maker):
    from app.core.config import settings
    from app.db.demo_seed import REEL_CAPTION, seed_demo
    from app.db.seed import seed_brands, seed_categories, seed_roles

    if not settings.is_development:
        __import__("pytest").skip("seed-demo only runs in development")
    async with db_maker() as db:
        await seed_roles(db)
        await seed_categories(db)
        await seed_brands(db)
        await db.commit()
        await seed_demo(db)
    async with db_maker() as db:
        await seed_demo(db)  # idempotent
    reels = (await api.get("/api/v1/reels")).json()
    assert len(reels) == 4
    for reel in reels:
        assert reel["title"].startswith("Demo reel")
        assert reel["caption"] == REEL_CAPTION
        assert reel["product_slug"]
        video = await api.get(reel["video_url"])
        assert video.status_code == 200 and video.headers["content-type"] == "video/mp4"
