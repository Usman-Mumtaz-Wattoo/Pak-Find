"""Unit tests for Phase 2: Bargaining cancel/quantity/expiry, AI Bargaining Assistant, Enquiry read status & Notification pagination."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.schemas.bargain import BargainRespondRequest, BargainSessionCreateRequest
from app.services import (
    bargain_assistant_service,
    bargain_service,
    enquiry_service,
    notification_service,
)


def _scalar_result(value):
    res = MagicMock()
    res.scalar_one_or_none.return_value = value
    res.scalars.return_value.first.return_value = value
    res.scalars.return_value.all.return_value = value if isinstance(value, list) else ([value] if value else [])
    return res


class TestBargainCancelQuantityAndExpiry:
    @pytest.mark.asyncio
    async def test_create_bargain_rejects_quantity_exceeding_stock(self):
        buyer = SimpleNamespace(id=uuid.uuid4())
        seller_profile = SimpleNamespace(id=uuid.uuid4(), user_id=uuid.uuid4(), verification_status="verified")
        product = SimpleNamespace(
            id=uuid.uuid4(),
            seller_id=seller_profile.id,
            seller_profile=seller_profile,
            is_published=True,
            is_active=True,
            bargaining_enabled=True,
            title="Cotton Kurta",
        )
        variant = SimpleNamespace(
            id=uuid.uuid4(),
            product_id=product.id,
            price_paisa=400_000,
            stock_quantity=2,
            is_active=True,
            min_bargain_price_paisa=None,
        )
        db = AsyncMock()
        db.execute.return_value = _scalar_result(product)

        with patch("app.services.product_service.resolve_variant", return_value=variant):
            with pytest.raises(HTTPException) as exc:
                await bargain_service.create_bargain_session(
                    db,
                    buyer,
                    BargainSessionCreateRequest(
                        product_id=product.id,
                        variant_id=variant.id,
                        quantity=5,
                        offered_price_paisa=350_000,
                    ),
                )
        assert exc.value.status_code == 400
        assert "exceeds available stock" in exc.value.detail

    @pytest.mark.asyncio
    async def test_buyer_can_cancel_open_offer_and_seller_cannot(self):
        buyer_id = uuid.uuid4()
        seller_user_id = uuid.uuid4()
        session = SimpleNamespace(
            id=uuid.uuid4(),
            buyer_id=buyer_id,
            seller=SimpleNamespace(user_id=seller_user_id),
            variant=None,
            status="pending",
            original_price_paisa=500_000,
            final_agreed_price_paisa=None,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=12),
            offers=[SimpleNamespace(sender_id=buyer_id, offered_price_paisa=400_000)],
        )
        db = AsyncMock()
        db.scalar.return_value = session.id

        # Seller attempting to cancel buyer's offer -> 403
        with (
            patch("app.services.bargain_service.get_bargain_session_by_id", return_value=session),
            pytest.raises(HTTPException) as exc,
        ):
            await bargain_service.respond_to_bargain(
                db, SimpleNamespace(id=seller_user_id), session.id, BargainRespondRequest(action="cancel")
            )
        assert exc.value.status_code == 403

        # Buyer cancelling their own open offer -> cancelled + notification created
        with (
            patch("app.services.bargain_service.get_bargain_session_by_id", return_value=session),
            patch("app.services.notification_service.create_notification", new_callable=AsyncMock) as mock_notif,
        ):
            res = await bargain_service.respond_to_bargain(
                db, SimpleNamespace(id=buyer_id), session.id, BargainRespondRequest(action="cancel")
            )
        assert res.status == "cancelled"
        mock_notif.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_expired_session_notifies_both_parties_and_blocks_action(self):
        buyer_id = uuid.uuid4()
        seller_user_id = uuid.uuid4()
        session = SimpleNamespace(
            id=uuid.uuid4(),
            buyer_id=buyer_id,
            seller=SimpleNamespace(user_id=seller_user_id),
            variant=None,
            status="pending",
            original_price_paisa=500_000,
            final_agreed_price_paisa=None,
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
            offers=[SimpleNamespace(sender_id=buyer_id, offered_price_paisa=400_000)],
        )
        db = AsyncMock()
        db.scalar.return_value = session.id

        with (
            patch("app.services.bargain_service.get_bargain_session_by_id", return_value=session),
            patch("app.services.notification_service.create_notification", new_callable=AsyncMock) as mock_notif,
            pytest.raises(HTTPException) as exc,
        ):
            await bargain_service.respond_to_bargain(
                db, SimpleNamespace(id=seller_user_id), session.id, BargainRespondRequest(action="accept")
            )
        assert exc.value.status_code == 400
        assert session.status == "expired"
        assert mock_notif.await_count == 2


class TestAIBargainingAssistant:
    @pytest.mark.asyncio
    async def test_buyer_advice_never_leaks_seller_floor_and_never_acts_autonomously(self):
        buyer = SimpleNamespace(id=uuid.uuid4())
        seller_profile = SimpleNamespace(id=uuid.uuid4(), user_id=uuid.uuid4(), verification_status="verified")
        product = SimpleNamespace(
            id=uuid.uuid4(),
            category_id=uuid.uuid4(),
            seller_id=seller_profile.id,
            seller_profile=seller_profile,
            title="Embroidered Lawn Suit",
            is_published=True,
            is_active=True,
            bargaining_enabled=True,
        )
        variant = SimpleNamespace(
            id=uuid.uuid4(),
            price_paisa=500_000,
            min_bargain_price_paisa=420_000,  # private seller floor!
        )
        db = AsyncMock()
        db.execute.side_effect = [
            _scalar_result(product),
            _scalar_result([480_000, 520_000, 550_000]),
        ]

        with patch("app.services.product_service.resolve_variant", return_value=variant):
            res = await bargain_assistant_service.advise_bargain(
                db,
                buyer,
                bargain_assistant_service.BargainAdviseRequest(
                    role="buyer",
                    product_id=product.id,
                    quantity=1,
                    buyer_budget_paisa=460_000,
                ),
            )

        assert res.autonomous_action_taken is False
        assert res.acceptance_guaranteed is False
        assert res.ai_capability_status == "pending_external_ai"
        assert res.suggested_offer_paisa is not None
        assert res.suggested_offer_paisa < 500_000
        assert "4,200" not in res.price_assessment
        assert "4,200" not in res.strategy_explanation
        assert len(res.draft_messages) == 2

    @pytest.mark.asyncio
    async def test_seller_advice_evaluates_offer_and_forbids_non_owner(self):
        owner_id = uuid.uuid4()
        outsider_id = uuid.uuid4()
        seller_profile = SimpleNamespace(id=uuid.uuid4(), user_id=owner_id, verification_status="verified")
        product = SimpleNamespace(
            id=uuid.uuid4(),
            category_id=uuid.uuid4(),
            seller_id=seller_profile.id,
            seller_profile=seller_profile,
            title="Leather Jacket",
            is_published=True,
            is_active=True,
            bargaining_enabled=True,
        )
        variant = SimpleNamespace(id=uuid.uuid4(), price_paisa=1_000_000, min_bargain_price_paisa=850_000)

        # Outsider blocked
        db_outsider = AsyncMock()
        db_outsider.execute.side_effect = [_scalar_result(product), _scalar_result([])]
        with patch("app.services.product_service.resolve_variant", return_value=variant):
            with pytest.raises(HTTPException) as exc:
                await bargain_assistant_service.advise_bargain(
                    db_outsider,
                    SimpleNamespace(id=outsider_id),
                    bargain_assistant_service.BargainAdviseRequest(
                        role="seller", product_id=product.id, incoming_offer_paisa=800_000
                    ),
                )
        assert exc.value.status_code == 403

        # Owner gets margin impact + suggested counter above floor
        db_owner = AsyncMock()
        db_owner.execute.side_effect = [_scalar_result(product), _scalar_result([950_000])]
        with patch("app.services.product_service.resolve_variant", return_value=variant):
            res = await bargain_assistant_service.advise_bargain(
                db_owner,
                SimpleNamespace(id=owner_id),
                bargain_assistant_service.BargainAdviseRequest(
                    role="seller", product_id=product.id, incoming_offer_paisa=800_000
                ),
            )
        assert res.suggested_offer_paisa >= 850_000
        assert res.autonomous_action_taken is False


class TestEnquiryReadAndNotificationPagination:
    @pytest.mark.asyncio
    async def test_mark_enquiry_messages_read_enforces_participant(self):
        buyer_id = uuid.uuid4()
        seller_user_id = uuid.uuid4()
        outsider_id = uuid.uuid4()
        enquiry = SimpleNamespace(
            id=uuid.uuid4(),
            buyer_id=buyer_id,
            seller=SimpleNamespace(user_id=seller_user_id),
        )
        db = AsyncMock()
        exec_res = MagicMock()
        exec_res.rowcount = 2
        db.execute.return_value = exec_res

        with patch("app.services.enquiry_service.get_enquiry_by_id", return_value=enquiry):
            with pytest.raises(HTTPException) as exc:
                await enquiry_service.mark_enquiry_messages_read(db, SimpleNamespace(id=outsider_id), enquiry.id)
            assert exc.value.status_code == 403

            count = await enquiry_service.mark_enquiry_messages_read(db, SimpleNamespace(id=buyer_id), enquiry.id)
            assert count == 2

    @pytest.mark.asyncio
    async def test_get_user_notifications_supports_offset_and_limit(self):
        db = AsyncMock()
        db.execute.return_value = _scalar_result([])
        res = await notification_service.get_user_notifications(db, uuid.uuid4(), limit=10, offset=20)
        assert res == []
        db.execute.assert_awaited_once()
