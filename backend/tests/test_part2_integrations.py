"""Unit tests for Part 2: AI Image Search, LLM Client, Payment Gateways, Couriers, Video Reels, and Payment Protection."""

from __future__ import annotations

import struct
import uuid
import zlib
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.services import (
    courier_adapters,
    email_service,
    image_search_service,
    llm_client,
    payment_adapters,
    payment_protection_service,
    video_reel_service,
)


def _png_bytes(color: tuple[int, int, int] = (200, 30, 30)) -> bytes:
    r, g, b = color
    row = b"\x00" + bytes([r, g, b]) * 16
    raw = row * 16
    ihdr = struct.pack(">IIBBBBB", 16, 16, 8, 2, 0, 0, 0)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class TestAiImageSearchVectors:
    def test_extract_visual_feature_vector_and_cosine_similarity(self):
        red = image_search_service.extract_visual_feature_vector(_png_bytes((220, 20, 20)))
        blue = image_search_service.extract_visual_feature_vector(_png_bytes((20, 20, 220)))

        assert red is not None and len(red) == 48
        assert blue is not None and len(blue) == 48
        assert image_search_service.cosine_similarity(red, red) > 0.99
        assert image_search_service.cosine_similarity(red, blue) < 0.99


class TestLlmClient:
    @pytest.mark.asyncio
    async def test_returns_none_when_unconfigured(self):
        with (
            patch.object(settings, "LLM_PROVIDER", "none"),
            patch.object(settings, "LLM_API_KEY", None),
        ):
            assert llm_client.is_llm_configured() is False
            res = await llm_client.generate_completion(system_prompt="hi", user_prompt="hello")
            assert res is None

    @pytest.mark.asyncio
    async def test_openai_completion_parses_response_with_mocked_http(self):
        fake_resp = MagicMock()
        fake_resp.raise_for_status = MagicMock()
        fake_resp.json.return_value = {
            "choices": [{"message": {"content": "Here are 2 verified options."}}]
        }
        fake_client = AsyncMock()
        fake_client.post = AsyncMock(return_value=fake_resp)
        fake_cm = AsyncMock()
        fake_cm.__aenter__ = AsyncMock(return_value=fake_client)
        fake_cm.__aexit__ = AsyncMock(return_value=False)

        with (
            patch.object(settings, "LLM_PROVIDER", "openai"),
            patch.object(settings, "LLM_API_KEY", "sk-test"),
            patch("app.services.llm_client.httpx.AsyncClient", return_value=fake_cm),
        ):
            res = await llm_client.generate_completion(system_prompt="sys", user_prompt="usr")
            assert res is not None
            assert res.provider == "openai"
            assert "verified options" in res.text


class TestPaymentAndCourierAdapters:
    def test_gateway_statuses_include_unconfigured_wallets(self):
        statuses = {s.gateway: s for s in payment_adapters.list_gateway_statuses()}
        assert statuses["jazzcash"].configured is False
        assert statuses["easypaisa"].configured is False
        assert statuses["payfast"].configured is False

    def test_courier_statuses_include_all_four_pakistan_couriers(self):
        codes = {c.courier for c in courier_adapters.list_courier_statuses(include_mp=True)}
        assert codes == {"tcs", "leopards", "postex", "mp"}
        assert courier_adapters.get_courier_adapter("mp").is_configured() is False


class TestVideoReelsAndPaymentProtection:
    def test_video_magic_byte_detection(self):
        assert video_reel_service.detect_video_type(b"\x00\x00\x00\x18ftypmp42") == "video/mp4"
        assert video_reel_service.detect_video_type(b"\x1a\x45\xdf\xa3webm") == "video/webm"
        assert video_reel_service.detect_video_type(b"not-a-video") is None

    @pytest.mark.asyncio
    async def test_payment_protection_blocks_release_while_open_dispute_exists(self):
        db = AsyncMock()
        order = MagicMock(id=uuid.uuid4(), total_amount_paisa=500000, payment_status="paid", payment_method="jazzcash")
        record = MagicMock(id=uuid.uuid4(), order_id=order.id, protection_status="held", protected_amount_paisa=500000)

        with (
            patch("app.services.payment_protection_service.get_or_create_record", AsyncMock(return_value=record)),
            patch.object(db, "scalar", AsyncMock(side_effect=[order, uuid.uuid4()])),
        ):
            with pytest.raises(HTTPException) as exc:
                await payment_protection_service.transition_protection(
                    db,
                    order_id=order.id,
                    target_status="released_to_seller",
                    actor_id=uuid.uuid4(),
                    reason="Admin release",
                )
            assert exc.value.status_code == 400
            assert "open dispute" in exc.value.detail.lower()


class TestDevEmailFallback:
    @pytest.mark.asyncio
    async def test_dev_logs_email_body_when_smtp_fails(self, caplog):
        entry = MagicMock(
            id=uuid.uuid4(),
            to_address="buyer@example.com",
            subject="PakFind password reset code",
            body_text=email_service.seal("Your PakFind verification code is 482913"),
            attempts=0,
            status="pending",
            last_error=None,
        )
        rows_result = MagicMock()
        rows_result.scalars.return_value.all.return_value = [entry]

        fake_db = AsyncMock()
        fake_db.execute = AsyncMock(return_value=rows_result)
        fake_db.commit = AsyncMock()
        fake_cm = AsyncMock()
        fake_cm.__aenter__ = AsyncMock(return_value=fake_db)
        fake_cm.__aexit__ = AsyncMock(return_value=False)

        with (
            patch("app.services.email_service._deliver_one", side_effect=RuntimeError("SMTPServerDisconnected")),
            patch.object(type(settings), "is_development", property(lambda self: True)),
        ):
            counts = await email_service.deliver_pending(lambda: fake_cm)

        assert counts == {"retry": 1}
        assert "[DEV EMAIL FALLBACK - SMTP unavailable]" in caplog.text
        assert "482913" in caplog.text

    @pytest.mark.asyncio
    async def test_production_withholds_email_body_when_smtp_fails(self, caplog):
        entry = MagicMock(
            id=uuid.uuid4(),
            to_address="buyer@example.com",
            subject="PakFind password reset code",
            body_text=email_service.seal("Your PakFind verification code is 991204"),
            attempts=0,
            status="pending",
            last_error=None,
        )
        rows_result = MagicMock()
        rows_result.scalars.return_value.all.return_value = [entry]

        fake_db = AsyncMock()
        fake_db.execute = AsyncMock(return_value=rows_result)
        fake_db.commit = AsyncMock()
        fake_cm = AsyncMock()
        fake_cm.__aenter__ = AsyncMock(return_value=fake_db)
        fake_cm.__aexit__ = AsyncMock(return_value=False)

        with (
            patch("app.services.email_service._deliver_one", side_effect=RuntimeError("SMTPServerDisconnected")),
            patch.object(type(settings), "is_development", property(lambda self: False)),
        ):
            counts = await email_service.deliver_pending(lambda: fake_cm)

        assert counts == {"retry": 1}
        assert "[DEV EMAIL FALLBACK - SMTP unavailable]" not in caplog.text
        assert "991204" not in caplog.text
