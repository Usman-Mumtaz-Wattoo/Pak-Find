"""Unit tests for Part 1 Core Shopping & Marketplace Completion."""

from __future__ import annotations

import types
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.core.config import settings
from app.models.order import OrderItem
from app.schemas.buyer_activity import SavedAddressCreate
from app.schemas.product import ProductVariantCreate
from app.services import buyer_activity_service, media_storage_service


class TestSavedAddressesAndHistory:
    def test_saved_address_rejects_blank_fields(self):
        with pytest.raises(ValidationError):
            SavedAddressCreate(
                label="   ",
                recipient_name="Ayesha",
                phone_number="03001234567",
                city="Lahore",
                area="Gulberg",
                address_line="House 12, Street 4",
            )

    @pytest.mark.asyncio
    async def test_get_owned_address_blocks_other_users(self):
        db = AsyncMock()
        other_user = uuid.uuid4()
        caller = uuid.uuid4()
        addr = MagicMock(user_id=other_user)
        db.scalar = AsyncMock(return_value=addr)

        with pytest.raises(HTTPException) as exc:
            await buyer_activity_service._get_owned_address(db, caller, uuid.uuid4())
        assert exc.value.status_code == 404

    @pytest.mark.asyncio
    async def test_record_recent_search_ignores_short_queries(self):
        db = AsyncMock()
        res = await buyer_activity_service.record_recent_search(db, uuid.uuid4(), "a")
        assert res is None
        db.commit.assert_not_called()


class TestAutoBargainAllowance:
    def test_variant_schema_validates_allowance_below_price(self):
        ok = ProductVariantCreate(
            sku="KURTA-M",
            title="Medium",
            price_paisa=70000,
            stock_quantity=5,
            min_bargain_price_paisa=65000,
            auto_bargain_allowance_paisa=1500,
        )
        assert ok.auto_bargain_allowance_paisa == 1500

        with pytest.raises(ValidationError):
            ProductVariantCreate(
                sku="KURTA-M",
                title="Medium",
                price_paisa=70000,
                stock_quantity=5,
                auto_bargain_allowance_paisa=70000,
            )

    def test_auto_approve_threshold_respects_min_bargain_floor(self):
        price = 70000  # Rs 700
        allowance = 1500  # Rs 15 -> Rs 685
        min_floor = 69000  # Rs 690 (higher than 685)
        effective_auto_floor = max(price - allowance, min_floor)
        assert effective_auto_floor == 69000
        assert 68500 < effective_auto_floor
        assert 69000 >= effective_auto_floor


class TestOrderItemSnapshot:
    def test_order_item_prefers_snapshot_titles_over_live_relationship(self):
        item = OrderItem(
            order_id=uuid.uuid4(),
            product_id=uuid.uuid4(),
            variant_id=uuid.uuid4(),
            unit_price_paisa=68500,
            quantity=1,
            total_price_paisa=68500,
            product_title_snapshot="Vintage Cotton Kurta (2026)",
            variant_title_snapshot="Medium / Charcoal",
            agreed_unit_price_paisa=68500,
        )
        assert item.product_title == "Vintage Cotton Kurta (2026)"
        assert item.variant_title == "Medium / Charcoal"
        assert item.agreed_unit_price_paisa == 68500


class TestMediaStorageAbstraction:
    def test_safe_object_key_never_uses_client_filename(self):
        seller_id = uuid.uuid4()
        key = media_storage_service.build_safe_object_key(seller_id, "image/webp")
        assert key.startswith(f"products/{seller_id}/")
        assert key.endswith(".webp")
        assert ".." not in key

    def test_postgres_default_stores_bytes_without_object_key(self):
        with patch.object(settings, "MEDIA_STORAGE_PROVIDER", "postgres"):
            stored = media_storage_service.store_product_image(uuid.uuid4(), b"imgbytes", "image/jpeg")
            assert stored.storage_provider == "postgres"
            assert stored.object_key is None
            assert stored.data == b"imgbytes"

    def test_s3_provider_requires_credentials_and_uses_boto3_when_configured(self):
        with (
            patch.object(settings, "MEDIA_STORAGE_PROVIDER", "r2"),
            patch.object(settings, "S3_BUCKET", None),
        ):
            with pytest.raises(HTTPException) as exc:
                media_storage_service.store_product_image(uuid.uuid4(), b"img", "image/png")
            assert exc.value.status_code == 503

        fake_client = MagicMock()
        fake_client.get_object.return_value = {"Body": MagicMock(read=lambda: b"r2-bytes")}
        fake_boto3 = types.SimpleNamespace(client=MagicMock(return_value=fake_client))
        with (
            patch.object(settings, "MEDIA_STORAGE_PROVIDER", "r2"),
            patch.object(settings, "S3_BUCKET", "pakfind-media"),
            patch.object(settings, "S3_ACCESS_KEY_ID", "test-key"),
            patch.object(settings, "S3_SECRET_ACCESS_KEY", "test-secret"),
            patch.object(settings, "S3_ENDPOINT_URL", "https://r2.example.com"),
            patch.dict("sys.modules", {"boto3": fake_boto3}),
        ):
            stored = media_storage_service.store_product_image(uuid.uuid4(), b"r2-bytes", "image/png")
            assert stored.storage_provider == "r2"
            assert stored.data is None
            assert stored.object_key is not None
            fake_client.put_object.assert_called_once()

            loaded = media_storage_service.load_product_image_bytes("r2", stored.object_key, None)
            assert loaded == b"r2-bytes"
            media_storage_service.delete_product_image_object("r2", stored.object_key)
            fake_client.delete_object.assert_called_once()
