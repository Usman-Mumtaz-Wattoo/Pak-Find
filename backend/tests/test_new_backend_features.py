"""Unit tests for newly implemented PakFind backend features."""

from __future__ import annotations

import hashlib
import hmac
import io
import uuid
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException, UploadFile

from app.schemas.search import PaginatedSearchResponse, ProductSearchSummary
from app.services import courier_adapters, image_search_service, payment_adapters, url_search_service


class TestUrlSearchSsrfAndMetadata:
    @pytest.mark.parametrize(
        "blocked_url",
        [
            "http://localhost/admin",
            "http://127.0.0.1:8000/api/v1/health",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.5/internal",
            "http://192.168.1.1/router",
            "http://172.16.0.1/secret",
            "http://service.internal/data",
            "ftp://example.com/file",
        ],
    )
    def test_ssrf_blocks_internal_and_non_http_urls(self, blocked_url: str):
        with pytest.raises(HTTPException) as exc:
            url_search_service.validate_public_url(blocked_url)
        assert exc.value.status_code == 400

    def test_extract_html_metadata_og_and_json_ld(self):
        sample_html = """
        <html>
          <head>
            <title>Fallback Title</title>
            <meta property="og:title" content="Khaadi Embroidered Lawn Suit" />
            <meta property="og:description" content="3-piece unstitched summer collection" />
            <meta property="og:image" content="https://cdn.example.com/suit.jpg" />
            <script type="application/ld+json">
              {"@type": "Product", "name": "Khaadi Lawn Suit", "brand": {"@type": "Brand", "name": "Khaadi"}}
            </script>
          </head>
        </html>
        """
        meta = url_search_service.extract_html_metadata(sample_html, "https://www.khaadi.com/lawn-suit")
        assert meta.domain == "www.khaadi.com"
        assert meta.title == "Khaadi Embroidered Lawn Suit"
        assert meta.description == "3-piece unstitched summer collection"
        assert meta.brand == "Khaadi"
        assert meta.image_url == "https://cdn.example.com/suit.jpg"

    @pytest.mark.asyncio
    async def test_search_by_product_url_never_claims_price_verified(self):
        fake_html = "<html><head><title>Black Cotton Kurta</title></head></html>"
        fake_search_res = PaginatedSearchResponse(
            items=[],
            total=0,
            page=1,
            page_size=10,
            total_pages=0,
            available_cities=[],
            available_brands=[],
        )
        db = AsyncMock()
        with (
            patch("app.services.url_search_service._safe_fetch_html", return_value=(fake_html, "https://example.pk/kurta")),
            patch("app.services.search_service.search_products", return_value=fake_search_res),
        ):
            res = await url_search_service.search_by_product_url(
                db,
                url_search_service.UrlSearchRequest(url="https://example.pk/kurta"),
            )
        assert res.external_price_verified is False
        assert "not verified by PakFind" in res.disclaimer
        assert res.search_query_used == "Black Cotton Kurta"


class TestImageSearch:
    @pytest.mark.asyncio
    async def test_rejects_unsupported_mime_type(self):
        upload = UploadFile(filename="doc.pdf", file=io.BytesIO(b"%PDF-1.4"), headers={"content-type": "application/pdf"})
        with pytest.raises(HTTPException) as exc:
            await image_search_service.search_by_image(AsyncMock(), upload)
        assert exc.value.status_code == 400

    @pytest.mark.asyncio
    async def test_rejects_spoofed_magic_bytes(self):
        upload = UploadFile(
            filename="fake.png",
            file=io.BytesIO(b"not-a-real-png-at-all"),
            headers={"content-type": "image/png"},
        )
        with pytest.raises(HTTPException) as exc:
            await image_search_service.search_by_image(AsyncMock(), upload)
        assert exc.value.status_code == 400

    @pytest.mark.asyncio
    async def test_valid_png_returns_honest_blocked_status_with_fallback(self):
        png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
        upload = UploadFile(
            filename="shirt.png",
            file=io.BytesIO(png_bytes),
            headers={"content-type": "image/png"},
        )
        fake_item = ProductSearchSummary(
            id=uuid.uuid4(),
            title="Cotton Kurta",
            slug="cotton-kurta",
            base_price_paisa=350000,
            seller_name="Lahore Loom",
            seller_city="Lahore",
            seller_area="Gulberg",
            seller_verification_status="verified",
            category_name="Men",
        )
        fake_res = PaginatedSearchResponse(
            items=[fake_item],
            total=1,
            page=1,
            page_size=10,
            total_pages=1,
            available_cities=["Lahore"],
            available_brands=[],
        )
        with patch("app.services.search_service.search_products", return_value=fake_res):
            res = await image_search_service.search_by_image(
                AsyncMock(), upload, fallback_query="cotton kurta"
            )
        assert res.capability_status == "BLOCKED"
        assert res.status == "blocked_missing_embedding_model"
        assert res.content_type == "image/png"
        assert res.total == 1
        assert len(res.items) == 1


class TestPaymentAndCourierAdapters:
    def test_payment_adapters_unconfigured_by_default(self):
        statuses = payment_adapters.list_gateway_statuses()
        assert {s.gateway for s in statuses} == {"jazzcash", "easypaisa", "payfast"}
        assert all(s.configured is False for s in statuses)

    def test_hmac_webhook_verification(self):
        adapter = payment_adapters.JazzCashSandboxAdapter(
            merchant_id="MC123", integrity_salt="top_secret_salt"
        )
        assert adapter.is_configured() is True
        payload = b'{"txn":"123","amount":5000}'
        sig = hmac.new(b"top_secret_salt", payload, hashlib.sha256).hexdigest()
        assert adapter.verify_webhook_signature(payload, sig) is True
        assert adapter.verify_webhook_signature(payload, "deadbeef") is False

    def test_courier_adapters_unconfigured_by_default(self):
        statuses = courier_adapters.list_courier_statuses()
        assert {s.courier for s in statuses} == {"tcs", "leopards", "postex"}
        assert all(s.configured is False for s in statuses)
