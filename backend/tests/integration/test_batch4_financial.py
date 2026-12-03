"""Batch 4 — D-Refund (full vs partial refunds, commission credits) and D-Commission Evidence."""

from __future__ import annotations

import asyncio
import io
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from .conftest import SHIPPING, create_product, deliver

pytestmark = pytest.mark.integration

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


async def _rows(db_maker, sql, **params):
    async with db_maker() as db:
        return (await db.execute(text(sql), params)).all()


async def _scalar(db_maker, sql, **params):
    async with db_maker() as db:
        return (await db.execute(text(sql), params)).scalar()


async def _collected_order(api, w, price=100000):
    p = await create_product(api, w["seller"], w["category_id"], price=price)
    await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"]})
    o = (await api.post("/api/v1/orders/checkout", headers=w["buyer"].headers, json=SHIPPING)).json()[0]
    await api.post("/api/v1/payments/initiate", headers=w["buyer"].headers, json={"order_id": o["id"], "payment_gateway": "cod"})
    await deliver(api, w["seller"], w["buyer"], o["id"])
    r = await api.post(f"/api/v1/orders/{o['id']}/cod-collection", headers=w["seller"].headers,
                       json={"amount_paisa": o["total_amount_paisa"]})
    assert r.status_code == 200, r.text
    return o


async def _commission(db_maker, o):
    row = (await _rows(db_maker, "SELECT id::text, commission_amount_paisa, status FROM platform_commissions WHERE order_id=:o", o=o["id"]))[0]
    return row[0], row[1], row[2]


def _payment(ids, amount, credit=0, **extra):
    return {"commission_ids": ids, "amount_paisa": amount, "apply_credit_paisa": credit, "payment_method": "bank_transfer",
            "reference": "HBL-TXN-998877", "paid_on": datetime.now(timezone.utc).isoformat(), **extra}


async def _pay_and_verify(api, w, cid, amount, credit=0):
    p = await api.post("/api/v1/settlements/commission/payments", headers=w["seller"].headers, json=_payment([cid], amount, credit))
    assert p.status_code == 201, p.text
    r = await api.post(f"/api/v1/admin/commission/payments/{p.json()['id']}/review", headers=w["admin"].headers,
                       json={"decision": "verified", "note": "Matched bank statement"})
    assert r.status_code == 200, r.text
    return p.json()


async def _dispute(api, w, o):
    r = await api.post("/api/v1/disputes", headers=w["buyer"].headers,
                       json={"order_id": o["id"], "reason": "damaged_item", "description": "Arrived broken in the box"})
    assert r.status_code == 201, r.text
    return r.json()


async def _resolve(api, w, d, action, amount=None):
    body = {"resolution_action": action, "resolution_notes": "Photos reviewed by support team"}
    if amount is not None:
        body["refund_amount_paisa"] = amount
    return await api.post(f"/api/v1/admin/disputes/{d['id']}/resolve", headers=w["admin"].headers, json=body)


async def _order(api, buyer, o):
    orders = (await api.get("/api/v1/orders/buyer", headers=buyer.headers)).json()
    return next(x for x in orders if x["id"] == o["id"])


async def _ledger(api, w):
    return (await api.get("/api/v1/settlements/commission/ledger", headers=w["seller"].headers)).json()


# ============================================================ full refunds
async def test_full_refund_after_commission_paid_creates_credit_and_preserves_records(api, world, db_maker):
    w = await world()
    o = await _collected_order(api, w)
    cid, amount, _ = await _commission(db_maker, o)
    pay = await _pay_and_verify(api, w, cid, amount)
    assert (await _ledger(api, w))["outstanding_paisa"] == 0

    d = await _dispute(api, w, o)
    r = await _resolve(api, w, d, "refund_buyer")
    assert r.status_code == 200, r.text

    # Original rows untouched.
    c = await _commission(db_maker, o)
    assert c[2] == "paid_to_platform" and c[1] == amount
    assert await _scalar(db_maker, "SELECT status FROM commission_payments WHERE id=:p", p=pay["id"]) == "verified"
    # Separate credit adjustment for the full commission.
    credits = await _rows(db_maker, "SELECT kind, amount_paisa, refund_id IS NOT NULL FROM commission_adjustments")
    assert credits == [("refund_credit", amount, True)]
    ledger = await _ledger(api, w)
    assert ledger["outstanding_paisa"] == -amount and ledger["available_credit_paisa"] == amount
    assert [e["kind"] for e in ledger["entries"]] == ["commission_accrued", "payment_verified", "commission_credit"]

    # Refund is owed, not paid.
    refunds = (await api.get(f"/api/v1/orders/{o['id']}/refunds", headers=w["buyer"].headers)).json()
    assert len(refunds) == 1 and refunds[0]["kind"] == "full" and refunds[0]["status"] == "due"
    assert refunds[0]["amount_paisa"] == o["total_amount_paisa"]
    order = await _order(api, w["buyer"], o)
    assert order["payment_status"] == "refund_due" and order["status"] == "cancelled"
    actions = await _scalar(db_maker, "SELECT string_agg(action, ',' ORDER BY created_at) FROM audit_logs WHERE action LIKE 'refund.%'")
    assert actions == "refund.full_approved"


async def test_full_refund_of_unpaid_commission_cancels_it_without_credit(api, world, db_maker):
    w = await world()
    o = await _collected_order(api, w)
    d = await _dispute(api, w, o)
    assert (await _resolve(api, w, d, "refund_buyer")).status_code == 200
    assert (await _commission(db_maker, o))[2] == "cancelled"
    assert await _scalar(db_maker, "SELECT count(*) FROM commission_adjustments") == 0
    assert (await _ledger(api, w))["outstanding_paisa"] == 0


async def test_full_refund_of_uncollected_cod_creates_no_refund(api, world, db_maker):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"])
    await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"]})
    o = (await api.post("/api/v1/orders/checkout", headers=w["buyer"].headers, json=SHIPPING)).json()[0]
    await api.post("/api/v1/payments/initiate", headers=w["buyer"].headers, json={"order_id": o["id"], "payment_gateway": "cod"})
    await deliver(api, w["seller"], w["buyer"], o["id"])  # delivered but cash not recorded
    d = await _dispute(api, w, o)
    assert (await _resolve(api, w, d, "refund_buyer")).status_code == 200
    assert await _scalar(db_maker, "SELECT count(*) FROM refunds") == 0
    assert (await _order(api, w["buyer"], o))["payment_status"] == "voided"


async def test_refund_payment_needs_evidence_and_is_recorded_once(api, world, db_maker):
    w = await world()
    o = await _collected_order(api, w)
    d = await _dispute(api, w, o)
    await _resolve(api, w, d, "refund_buyer")
    refund = (await api.get("/api/v1/admin/refunds?status=due", headers=w["admin"].headers)).json()[0]
    url = f"/api/v1/admin/refunds/{refund['id']}/record-payment"
    body = {"method": "bank_transfer", "reference": "MCB-REF-4455", "paid_on": datetime.now(timezone.utc).isoformat()}
    assert (await api.post(url, headers=w["seller"].headers, json=body)).status_code == 403
    assert (await api.post(url, headers=w["admin"].headers, json={**body, "reference": ""})).status_code == 422
    future = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
    assert (await api.post(url, headers=w["admin"].headers, json={**body, "paid_on": future})).status_code == 400
    assert (await _order(api, w["buyer"], o))["payment_status"] == "refund_due"
    r = await api.post(url, headers=w["admin"].headers, json=body)
    assert r.status_code == 200 and r.json()["status"] == "paid" and r.json()["paid_reference"] == "MCB-REF-4455"
    assert (await _order(api, w["buyer"], o))["payment_status"] == "refunded"
    assert (await api.post(url, headers=w["admin"].headers, json=body)).status_code == 409
    # Buyer and seller can see the refund, a stranger cannot.
    assert (await api.get(f"/api/v1/orders/{o['id']}/refunds", headers=w["seller"].headers)).status_code == 200
    assert (await api.get(f"/api/v1/orders/{o['id']}/refunds", headers=w["buyer2"].headers)).status_code == 404


# ============================================================ partial refunds
async def test_partial_refund_after_commission_paid_credits_the_difference(api, world, db_maker):
    w = await world()
    o = await _collected_order(api, w, price=100000)  # subtotal 1,000 PKR -> commission 5,000 paisa
    cid, amount, _ = await _commission(db_maker, o)
    assert amount == 5000
    await _pay_and_verify(api, w, cid, amount)
    d = await _dispute(api, w, o)
    r = await _resolve(api, w, d, "partial_refund", amount=30000)  # 300 PKR back to buyer
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "resolved_partial_refund"
    # Commission after refund = 5% of (100000 - 30000) = 3500 -> credit 1500.
    credits = await _rows(db_maker, "SELECT amount_paisa FROM commission_adjustments")
    assert credits == [(1500,)]
    order = await _order(api, w["buyer"], o)
    assert order["status"] == "delivered" and order["payment_status"] == "partial_refund_due"
    refund = (await api.get(f"/api/v1/orders/{o['id']}/refunds", headers=w["buyer"].headers)).json()[0]
    assert refund["kind"] == "partial" and refund["amount_paisa"] == 30000
    r = await api.post(f"/api/v1/admin/refunds/{refund['id']}/record-payment", headers=w["admin"].headers,
                       json={"method": "mobile_wallet", "reference": "JC-77812", "paid_on": datetime.now(timezone.utc).isoformat()})
    assert r.status_code == 200
    assert (await _order(api, w["buyer"], o))["payment_status"] == "partially_refunded"
    assert (await _commission(db_maker, o))[2] == "paid_to_platform"


async def test_partial_refund_of_unpaid_commission_restores_receivable_and_credits(api, world, db_maker):
    w = await world()
    o = await _collected_order(api, w, price=100000)
    d = await _dispute(api, w, o)
    assert (await _commission(db_maker, o))[2] == "disputed"
    assert (await _resolve(api, w, d, "partial_refund", amount=50000)).status_code == 200
    assert (await _commission(db_maker, o))[2] == "receivable"
    assert await _rows(db_maker, "SELECT amount_paisa FROM commission_adjustments") == [(2500,)]
    ledger = await _ledger(api, w)
    assert ledger["outstanding_paisa"] == 2500  # 5000 accrued - 2500 credit


async def test_partial_refund_amount_validation(api, world, db_maker):
    w = await world()
    o = await _collected_order(api, w)
    d = await _dispute(api, w, o)
    total = o["total_amount_paisa"]
    assert (await _resolve(api, w, d, "partial_refund")).status_code == 422  # amount missing
    assert (await _resolve(api, w, d, "partial_refund", amount=0)).status_code == 422
    assert (await _resolve(api, w, d, "partial_refund", amount=total)).status_code == 400  # that is a full refund
    assert (await _resolve(api, w, d, "partial_refund", amount=total + 1)).status_code == 400
    assert (await _resolve(api, w, d, "refund_buyer", amount=100)).status_code == 422
    assert await _scalar(db_maker, "SELECT count(*) FROM refunds") == 0
    assert await _scalar(db_maker, "SELECT status FROM order_disputes WHERE id=:d", d=d["id"]) == "open"


async def test_partial_refund_needs_collected_cash(api, world):
    w = await world()
    p = await create_product(api, w["seller"], w["category_id"])
    await api.post("/api/v1/cart", headers=w["buyer"].headers, json={"product_id": p["id"]})
    o = (await api.post("/api/v1/orders/checkout", headers=w["buyer"].headers, json=SHIPPING)).json()[0]
    await api.post("/api/v1/payments/initiate", headers=w["buyer"].headers, json={"order_id": o["id"], "payment_gateway": "cod"})
    await deliver(api, w["seller"], w["buyer"], o["id"])
    d = await _dispute(api, w, o)
    assert (await _resolve(api, w, d, "partial_refund", amount=1000)).status_code == 400


async def test_dispute_resolution_is_not_applied_twice_concurrently(api, world, db_maker):
    w = await world()
    o = await _collected_order(api, w)
    cid, amount, _ = await _commission(db_maker, o)
    await _pay_and_verify(api, w, cid, amount)
    d = await _dispute(api, w, o)
    results = await asyncio.gather(*[_resolve(api, w, d, "refund_buyer") for _ in range(3)])
    assert sorted(r.status_code for r in results) == [200, 400, 400]
    assert await _scalar(db_maker, "SELECT count(*) FROM refunds") == 1
    assert await _scalar(db_maker, "SELECT count(*) FROM commission_adjustments") == 1


# ============================================================ credits offset future commission
async def test_credit_offsets_future_commission_and_is_released_on_rejection(api, world, db_maker):
    w = await world()
    o1 = await _collected_order(api, w, price=100000)
    c1, a1, _ = await _commission(db_maker, o1)
    await _pay_and_verify(api, w, c1, a1)
    d = await _dispute(api, w, o1)
    await _resolve(api, w, d, "refund_buyer")  # credit 5000

    o2 = await _collected_order(api, w, price=200000)  # commission 10000
    c2, a2, _ = await _commission(db_maker, o2)
    url = "/api/v1/settlements/commission/payments"
    S = w["seller"].headers
    assert (await api.post(url, headers=S, json=_payment([c2], 4000, 6000))).status_code == 400  # more credit than exists
    assert (await api.post(url, headers=S, json=_payment([c2], 6000, 5000))).status_code == 400  # does not add up
    p = await api.post(url, headers=S, json=_payment([c2], 5000, 5000))
    assert p.status_code == 201 and p.json()["credit_applied_paisa"] == 5000
    credits = (await api.get("/api/v1/settlements/commission/credits", headers=S)).json()
    assert credits[0]["available_paisa"] == 0  # reserved while the payment awaits review

    r = await api.post(f"/api/v1/admin/commission/payments/{p.json()['id']}/review", headers=w["admin"].headers,
                       json={"decision": "rejected", "note": "Bank reference not found"})
    assert r.status_code == 200
    credits = (await api.get("/api/v1/settlements/commission/credits", headers=S)).json()
    assert credits[0]["available_paisa"] == 5000  # released

    p = (await api.post(url, headers=S, json=_payment([c2], 5000, 5000))).json()
    await api.post(f"/api/v1/admin/commission/payments/{p['id']}/review", headers=w["admin"].headers,
                   json={"decision": "verified", "note": "Matched bank statement"})
    ledger = await _ledger(api, w)
    # accrued 5000 + 10000, verified cash 5000 + 5000, credit 5000 -> 0 outstanding, no credit left
    assert ledger["outstanding_paisa"] == 0 and ledger["available_credit_paisa"] == 0
    statuses = await _rows(db_maker, "SELECT status FROM commission_credit_applications ORDER BY created_at")
    assert statuses == [("released",), ("applied",)]


async def test_credit_fully_covers_payment_with_zero_cash(api, world, db_maker):
    w = await world()
    o1 = await _collected_order(api, w, price=200000)  # commission 10000
    c1, a1, _ = await _commission(db_maker, o1)
    await _pay_and_verify(api, w, c1, a1)
    await _resolve(api, w, await _dispute(api, w, o1), "refund_buyer")  # credit 10000
    o2 = await _collected_order(api, w, price=100000)  # commission 5000
    c2, a2, _ = await _commission(db_maker, o2)
    p = await _pay_and_verify(api, w, c2, 0, 5000)
    assert p["amount_paisa"] == 0
    ledger = await _ledger(api, w)
    assert ledger["available_credit_paisa"] == 5000 and ledger["outstanding_paisa"] == -5000


async def test_concurrent_payments_cannot_spend_the_same_credit(api, world, db_maker):
    w = await world()
    o1 = await _collected_order(api, w, price=100000)
    c1, a1, _ = await _commission(db_maker, o1)
    await _pay_and_verify(api, w, c1, a1)
    await _resolve(api, w, await _dispute(api, w, o1), "refund_buyer")  # credit 5000
    o2 = await _collected_order(api, w, price=100000)
    o3 = await _collected_order(api, w, price=100000)
    c2, _, _ = await _commission(db_maker, o2)
    c3, _, _ = await _commission(db_maker, o3)
    url = "/api/v1/settlements/commission/payments"
    results = await asyncio.gather(
        api.post(url, headers=w["seller"].headers, json=_payment([c2], 0, 5000)),
        api.post(url, headers=w["seller"].headers, json=_payment([c3], 0, 5000)),
    )
    assert sorted(r.status_code for r in results) == [201, 400]
    assert await _scalar(db_maker, "SELECT sum(amount_paisa) FROM commission_credit_applications WHERE status='pending'") == 5000


async def test_statement_includes_credits(api, world, db_maker):
    w = await world()
    o = await _collected_order(api, w)
    cid, amount, _ = await _commission(db_maker, o)
    await _pay_and_verify(api, w, cid, amount)
    await _resolve(api, w, await _dispute(api, w, o), "refund_buyer")
    start = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    end = (datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat()
    st = (await api.get("/api/v1/settlements/commission/statement", headers=w["seller"].headers,
                        params={"period_start": start, "period_end": end})).json()
    assert st["credits_in_period_paisa"] == amount
    assert st["outstanding_at_period_end_paisa"] == -amount


# ============================================================ D-Commission Evidence
async def _submitted_payment(api, w, db_maker):
    o = await _collected_order(api, w)
    cid, amount, _ = await _commission(db_maker, o)
    r = await api.post("/api/v1/settlements/commission/payments", headers=w["seller"].headers, json=_payment([cid], amount))
    return r.json()


def _file(name, data, ctype):
    return {"file": (name, io.BytesIO(data), ctype)}


async def test_evidence_reference_is_required(api, world, db_maker):
    w = await world()
    o = await _collected_order(api, w)
    cid, amount, _ = await _commission(db_maker, o)
    body = _payment([cid], amount)
    del body["reference"]
    assert (await api.post("/api/v1/settlements/commission/payments", headers=w["seller"].headers, json=body)).status_code == 422
    assert (await api.post("/api/v1/settlements/commission/payments", headers=w["seller"].headers,
                           json={**body, "reference": "  "})).status_code == 422


async def test_evidence_upload_validation_and_private_download(api, world, db_maker):
    w = await world()
    pay = await _submitted_payment(api, w, db_maker)
    url = f"/api/v1/settlements/commission/payments/{pay['id']}/attachments"
    S = w["seller"].headers
    # Content must match an allowed type, whatever the declared type says.
    assert (await api.post(url, headers=S, files=_file("r.pdf", b"MZ\x90\x00 not a pdf", "application/pdf"))).status_code == 400
    assert (await api.post(url, headers=S, files=_file("r.png", PDF, "image/png"))).status_code == 400
    assert (await api.post(url, headers=S, files=_file("r.html", b"<html>", "text/html"))).status_code == 400
    big = PDF + b"0" * (5 * 1024 * 1024)
    assert (await api.post(url, headers=S, files=_file("big.pdf", big, "application/pdf"))).status_code == 400
    # Other users cannot attach to this seller's payment.
    assert (await api.post(url, headers=w["buyer"].headers, files=_file("r.pdf", PDF, "application/pdf"))).status_code == 404

    r = await api.post(url, headers=S, files=_file('../../evil"\r\nname.pdf', PDF, "application/pdf"))
    assert r.status_code == 201, r.text
    att = r.json()
    assert "/" not in att["original_filename"] and "\r" not in att["original_filename"] and '"' not in att["original_filename"]
    assert "storage_key" not in att and "url" not in att

    listed = (await api.get("/api/v1/settlements/commission/payments", headers=S)).json()
    assert listed[0]["attachments"][0]["id"] == att["id"]

    dl = f"/api/v1/admin/commission/payments/{pay['id']}/attachments/{att['id']}"
    assert (await api.get(dl, headers=S)).status_code == 403  # sellers cannot download, even their own
    assert (await api.get(dl)).status_code == 401
    r = await api.get(dl, headers=w["admin"].headers)
    assert r.status_code == 200 and r.content == PDF
    assert r.headers["cache-control"] == "no-store"
    assert "\r" not in r.headers["content-disposition"]
    assert await _scalar(db_maker, "SELECT count(*) FROM audit_logs WHERE action='commission_evidence.download'") == 1
    # Wrong payment id for the attachment -> 404.
    other = f"/api/v1/admin/commission/payments/{w['store']['id']}/attachments/{att['id']}"
    assert (await api.get(other, headers=w["admin"].headers)).status_code == 404
    # No public route serves storage.
    assert (await api.get("/storage/commission_evidence/")).status_code == 404


async def test_evidence_limits_and_reviewed_payment_locked(api, world, db_maker):
    w = await world()
    pay = await _submitted_payment(api, w, db_maker)
    url = f"/api/v1/settlements/commission/payments/{pay['id']}/attachments"
    for _ in range(3):
        assert (await api.post(url, headers=w["seller"].headers, files=_file("r.png", PNG, "image/png"))).status_code == 201
    assert (await api.post(url, headers=w["seller"].headers, files=_file("r.png", PNG, "image/png"))).status_code == 409
    await api.post(f"/api/v1/admin/commission/payments/{pay['id']}/review", headers=w["admin"].headers,
                   json={"decision": "verified", "note": "Matched with attachments"})
    pay2 = await _submitted_payment(api, w, db_maker)
    await api.post(f"/api/v1/admin/commission/payments/{pay2['id']}/review", headers=w["admin"].headers,
                   json={"decision": "rejected", "note": "Wrong account"})
    url2 = f"/api/v1/settlements/commission/payments/{pay2['id']}/attachments"
    assert (await api.post(url2, headers=w["seller"].headers, files=_file("r.png", PNG, "image/png"))).status_code == 409
