"""Development sample data: clearly labelled demo storefronts with products.

Used only for local development, demos and automated UI tests so that discovery,
search comparison and checkout have something to show. It refuses to run outside
development. Every record says it is sample data:

* every demo store's name ends in "(demo)" or "(sample data)" and its description says
  it is not a real shop;
* every product description starts with "Sample listing" (the product page shows a
  "development sample data" notice and search results carry ``is_sample``);
* store names, owners and addresses are invented. No real brand, shop or person is used,
  and no rating or review is created.

Photos are free-licence Unsplash images (https://unsplash.com/license) linked by URL;
they only illustrate the kind of product and are not photos of a real offer.
"""

from __future__ import annotations

import hashlib
import secrets
from pathlib import Path
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import hash_password
from app.models.catalog import Category
from app.models.media import MediaFile
from app.models.product import Product, ProductImage
from app.models.seller import SellerDeliveryZone, SellerProfile
from app.models.user import Role, User
from app.models.video_reel import VideoReel
from app.schemas.product import ProductCreateRequest, ProductImageCreate, ProductVariantCreate
from app.services import product_service

DEMO_EMAIL = "demo-store@pakfind.dev"
DEMO_STORE = "PakFind Demo Store (sample data)"
NOTE = "Sample listing for development and testing. Not a real product offer."
STORE_NOTE = "Demo storefront for testing PakFind. It is not a real shop and its products cannot be delivered."


def unsplash(photo_id: str) -> str:
    return f"https://images.unsplash.com/{photo_id}?auto=format&fit=crop&w=900&q=80"


# (category slug, title, price PKR, stock, variants[(title, price PKR, stock)], photo id or None)
PRODUCTS = [
    ("fashion-clothing", "Embroidered Lawn Three-Piece Suit", 6490, 0, [("Small", 6490, 4), ("Medium", 6490, 6), ("Large", 6890, 3)], "photo-1776436817748-f8e10a7e75b0"),
    ("fashion-clothing", "Cotton Kurta for Men", 3290, 12, [], "photo-1729347917808-e3e35a462fec"),
    ("shoes-footwear", "Handmade Peshawari Chappal", 4800, 0, [("Size 8", 4800, 5), ("Size 9", 4800, 7), ("Size 10", 4950, 2)], "photo-1585120824848-8a5cd41493d2"),
    ("electronics-gadgets", "20W Fast Charger with USB-C Cable", 2150, 25, [], "photo-1770417999831-1c070eb628e6"),
    ("electronics-gadgets", "Wireless Earbuds with Charging Case", 5999, 9, [], "photo-1606220588913-b3aacb4d2f46"),
    ("beauty-skincare", "Herbal Face Wash 150 ml", 899, 40, [], "photo-1619451427882-6aaaded0cc61"),
    ("groceries", "Basmati Rice 5 kg", 2650, 30, [], "photo-1586201375761-83865001e31c"),
    ("home-living", "Hand-Painted Ceramic Dinner Plate Set", 7400, 6, [], "photo-1622378158084-f2221260e688"),
    ("sports", "Hand-Stitched Cricket Ball", 1350, 50, [], None),
    ("accessories", "Leather Wallet with Card Slots", 2490, 15, [], "photo-1531190260877-c8d11eb5afaf"),
    ("kids-baby", "Wooden Alphabet Puzzle", 1890, 0, [], "photo-1769072385024-c962e061c523"),
    ("books-stationery", "A5 Hardcover Notebook, 200 Pages", 650, 60, [], "photo-1598620617137-2ab990aadd37"),
]

SIZES = lambda price, stocks: [(s, price, n) for s, n in zip(("Small", "Medium", "Large"), stocks)]  # noqa: E731


@dataclass
class DemoStore:
    email: str
    name: str
    slug: str
    city: str
    area: str
    owner: str
    zones: list[tuple[str, str, int]]  # (city, area, fee PKR)
    pickup_address: str | None
    products: list[tuple] = field(default_factory=list)


# Invented demo shops in real Pakistani markets. Several sell similar items at different
# prices so search can show the same kind of product from more than one shop.
DEMO_STORES = [
    DemoStore(
        email="demo-rang-mahal@pakfind.dev",
        name="Rang Mahal Fashions (demo)",
        slug="rang-mahal-fashions-demo",
        city="Lahore",
        area="Anarkali Bazaar",
        owner="Demo Owner, Lahore",
        zones=[("Lahore", "Anarkali Bazaar", 150), ("Lahore", "Gulberg", 200), ("Lahore", "DHA", 250)],
        pickup_address="Demo shop address, Anarkali Bazaar, Lahore",
        products=[
            ("fashion-clothing", "White Cotton Kurta for Men", 2950, 0, SIZES(2950, (6, 9, 4)), "photo-1729347917808-e3e35a462fec"),
            ("fashion-clothing", "Red Embroidered Kurta with Printed Dupatta", 5450, 0, SIZES(5450, (3, 5, 2)), "photo-1759840278381-bf7d5e332050"),
            ("fashion-clothing", "Pink Lawn Two-Piece Suit", 4200, 0, SIZES(4200, (4, 6, 3)), "photo-1780504863283-3157e6d141e1"),
            ("shoes-footwear", "Handmade Leather Sandals for Men", 4600, 0, [("Size 8", 4600, 3), ("Size 9", 4600, 5), ("Size 10", 4750, 2)], "photo-1585120824848-8a5cd41493d2"),
            ("beauty-skincare", "Herbal Face Serum 30 ml", 1650, 18, [], "photo-1608571423902-eed4a5ad8108"),
            ("beauty-skincare", "Moisturising Body Lotion 200 ml", 990, 26, [], "photo-1620916566398-39f1143ab7be"),
        ],
    ),
    DemoStore(
        email="demo-saddar-cloth@pakfind.dev",
        name="Saddar Cloth House (demo)",
        slug="saddar-cloth-house-demo",
        city="Karachi",
        area="Saddar",
        owner="Demo Owner, Karachi",
        zones=[("Karachi", "Saddar", 150), ("Karachi", "Clifton", 250), ("Karachi", "Gulshan-e-Iqbal", 200)],
        pickup_address=None,
        products=[
            ("fashion-clothing", "White Kurta Shalwar, Wash and Wear", 3400, 0, SIZES(3400, (5, 7, 5)), "photo-1554400695-5973d75d179e"),
            ("fashion-clothing", "Red Embroidered Kurta with Dupatta", 5200, 0, SIZES(5200, (2, 4, 0)), "photo-1759840278862-ef629e9b0f64"),
            ("fashion-clothing", "Navy Embroidered Kurti", 3850, 0, SIZES(3850, (4, 4, 2)), "photo-1768289222318-fd35f29a8403"),
            ("fashion-clothing", "Blue Printed Lawn Suit", 3600, 0, SIZES(3600, (6, 8, 3)), "photo-1767785829225-2f6d286c4cf5"),
            ("accessories", "Brown Leather Bifold Wallet", 2350, 14, [], "photo-1624538000860-24716b9050f2"),
        ],
    ),
    DemoStore(
        email="demo-qissa-khwani@pakfind.dev",
        name="Qissa Khwani Crafts (demo)",
        slug="qissa-khwani-crafts-demo",
        city="Peshawar",
        area="Qissa Khwani",
        owner="Demo Owner, Peshawar",
        zones=[("Peshawar", "Qissa Khwani", 120), ("Peshawar", "Hayatabad", 200)],
        pickup_address="Demo shop address, Qissa Khwani Bazaar, Peshawar",
        products=[
            ("home-living", "Hand-Painted Floral Ceramic Plate", 1850, 12, [], "photo-1622378134706-4a2194cc9648"),
            ("home-living", "Hand-Painted Ceramic Plate, Brown Floral", 1700, 9, [], "photo-1622378158084-f2221260e688"),
            ("home-living", "Handmade Clay Pots, Set of 3", 2400, 7, [], "photo-1536266305399-b367feb671f9"),
            ("home-living", "Hand-Embroidered Floral Wall Hoop", 1450, 10, [], "photo-1720982018719-f2666caf447a"),
            ("accessories", "Painted Wooden Bangles, Set of 6", 950, 30, [], "photo-1762342345465-d021b8491309"),
            ("shoes-footwear", "Handmade Leather Sandals", 4300, 0, [("Size 8", 4300, 4), ("Size 9", 4300, 6), ("Size 10", 4300, 3)], "photo-1627388484741-74dcc56ec343"),
        ],
    ),
    DemoStore(
        email="demo-blue-area@pakfind.dev",
        name="Blue Area Gadgets (demo)",
        slug="blue-area-gadgets-demo",
        city="Islamabad",
        area="Blue Area",
        owner="Demo Owner, Islamabad",
        zones=[("Islamabad", "Blue Area", 150), ("Islamabad", "F-7", 200), ("Rawalpindi", "Saddar", 300)],
        pickup_address="Demo shop address, Blue Area, Islamabad",
        products=[
            ("electronics-gadgets", "Wireless Bluetooth Earbuds with Charging Case", 5499, 11, [], "photo-1606220588913-b3aacb4d2f46"),
            ("electronics-gadgets", "Wireless Earbuds, Black", 4999, 6, [], "photo-1606220945770-b5b6c2c55bf1"),
            ("electronics-gadgets", "20W USB Wall Charger with Cable", 1950, 22, [], "photo-1770417999483-e5a313b33468"),
            ("electronics-gadgets", "Power Bank with Three Charging Cables", 4250, 8, [], "photo-1760708825913-65a50b3dc39b"),
            ("accessories", "Black Leather Wallet", 1990, 12, [], "photo-1579014134953-1580d7f123f3"),
        ],
    ),
]


def _sku(store_slug: str, title: str, variant: str) -> str:
    return "DEMO-" + hashlib.sha1(f"{store_slug}|{title}|{variant}".encode()).hexdigest()[:10].upper()


async def _seller_user(db: AsyncSession, email: str, owner: str) -> User:
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is None:
        role = (await db.execute(select(Role).where(Role.name == "seller"))).scalar_one()
        user = User(
            email=email,
            # Random password nobody knows: demo accounts are not meant for signing in.
            hashed_password=hash_password(secrets.token_urlsafe(24)[:40]),
            full_name=owner,
            is_email_verified=True,
        )
        user.roles = [role]
        db.add(user)
        await db.flush()
    return user


async def _store(
    db: AsyncSession, user: User, *, name: str, slug: str, city: str, area: str, description: str,
    zones: list[tuple[str, str, int]], pickup_address: str | None,
) -> SellerProfile:
    store = (await db.execute(select(SellerProfile).where(SellerProfile.user_id == user.id))).scalar_one_or_none()
    if store is None:
        store = SellerProfile(
            user_id=user.id,
            business_name=name,
            slug=slug,
            description=description,
            city=city,
            primary_area=area,
            verification_status="verified",
            pickup_enabled=pickup_address is not None,
            pickup_address=pickup_address,
        )
        db.add(store)
        await db.flush()
        for zone_city, zone_area, fee in zones:
            db.add(SellerDeliveryZone(seller_id=store.id, city=zone_city, area_name=zone_area, delivery_fee_paisa=fee * 100))
        await db.flush()
    return store


async def _products(db: AsyncSession, store: SellerProfile, items: list[tuple], categories: dict[str, Category]) -> int:
    existing = {
        p.title: p for p in (await db.execute(select(Product).where(Product.seller_id == store.id))).scalars().all()
    }
    created = 0
    for slug, title, price, stock, variants, photo in items:
        if slug not in categories:
            continue
        if title in existing:
            # Earlier seeds had no photos: add the demo photo once, never replace a seller's own.
            product = existing[title]
            if photo:
                has_image = (
                    await db.execute(select(func.count()).select_from(ProductImage).where(ProductImage.product_id == product.id))
                ).scalar_one()
                if not has_image:
                    db.add(ProductImage(product_id=product.id, image_url=unsplash(photo), alt_text=title, display_order=0, is_primary=True))
            continue
        schema = ProductCreateRequest(
            category_id=categories[slug].id,
            title=title,
            description=f"{NOTE}\n\nCategory: {categories[slug].name}.",
            base_price_paisa=price * 100,
            stock_quantity=None if variants else stock,
            variants=[
                ProductVariantCreate(sku=_sku(store.slug, title, v), title=v, price_paisa=p * 100, stock_quantity=s)
                for v, p, s in variants
            ],
            images=[ProductImageCreate(image_url=unsplash(photo), alt_text=title, display_order=0, is_primary=True)] if photo else [],
        )
        await product_service.create_product(db, store, schema)
        created += 1
    return created


# Demo reels: 8-second vertical pans made from PakFind's own project photography
# (frontend/public/images/showcase). They are labelled as demos in the title and caption.
REELS_DIR = Path(__file__).parent / "demo_assets" / "reels"
DEMO_REELS = [
    ("fashion", "fashion-clothing", "Demo reel · Festive wear rail"),
    ("electronics", "electronics-gadgets", "Demo reel · Desk tech set-up"),
    ("boutique", "home-living", "Demo reel · Handmade home goods"),
    ("lahore", "accessories", "Demo reel · Shopping across Lahore"),
]
REEL_CAPTION = "Demo clip made from PakFind project photos for development. It is not a seller's video."


async def _store_media(db: AsyncSession, seller_id, data: bytes, content_type: str, filename: str) -> str:
    media = MediaFile(
        seller_id=seller_id,
        content_type=content_type,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        storage_provider="postgres",
        original_filename=filename,
        data=data,
    )
    db.add(media)
    await db.flush()
    return f"/api/v1/media/{media.id}"


async def _reels(db: AsyncSession, store_ids: list, categories: dict[str, Category]) -> int:
    """Attach one labelled demo reel to a demo product per category (once)."""
    created = 0
    for asset, cat_slug, title in DEMO_REELS:
        video_path, thumb_path = REELS_DIR / f"{asset}.mp4", REELS_DIR / f"{asset}-thumb.jpg"
        if cat_slug not in categories or not video_path.exists():
            continue
        if (await db.execute(select(VideoReel.id).where(VideoReel.title == title))).first():
            continue
        product = (
            await db.execute(
                select(Product)
                .where(Product.seller_id.in_(store_ids), Product.category_id == categories[cat_slug].id)
                .order_by(Product.created_at)
                .limit(1)
            )
        ).scalar_one_or_none()
        if product is None:
            continue
        video_url = await _store_media(db, product.seller_id, video_path.read_bytes(), "video/mp4", video_path.name)
        thumb_url = (
            await _store_media(db, product.seller_id, thumb_path.read_bytes(), "image/jpeg", thumb_path.name)
            if thumb_path.exists()
            else None
        )
        db.add(
            VideoReel(
                seller_id=product.seller_id,
                product_id=product.id,
                title=title,
                caption=REEL_CAPTION,
                video_url=video_url,
                thumbnail_url=thumb_url,
                duration_seconds=8,
                moderation_status="approved",
            )
        )
        created += 1
    await db.flush()
    return created


async def seed_demo(db: AsyncSession) -> tuple[SellerProfile, int]:
    """Create (or complete) every demo store. Returns the original demo store and the number of new products."""
    if not settings.is_development:
        raise RuntimeError("Sample data can only be created in a development environment.")
    categories = {c.slug: c for c in (await db.execute(select(Category))).scalars().all()}

    user = await _seller_user(db, DEMO_EMAIL, "Demo Store Owner")
    main = await _store(
        db, user, name=DEMO_STORE, slug="pakfind-demo-store", city="Lahore", area="Gulberg",
        description="Development sample storefront. It is not a real shop and its products cannot be delivered.",
        zones=[("Lahore", "Gulberg", 200)], pickup_address=None,
    )
    created = await _products(db, main, PRODUCTS, categories)
    store_ids = [main.id]
    for spec in DEMO_STORES:
        owner = await _seller_user(db, spec.email, spec.owner)
        store = await _store(
            db, owner, name=spec.name, slug=spec.slug, city=spec.city, area=spec.area, description=STORE_NOTE,
            zones=spec.zones, pickup_address=spec.pickup_address,
        )
        created += await _products(db, store, spec.products, categories)
        store_ids.append(store.id)
    await db.flush()
    await _reels(db, store_ids, categories)
    await db.commit()
    return main, created


DEMO_PRODUCT_COUNT = len(PRODUCTS) + sum(len(s.products) for s in DEMO_STORES)
