from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select, update

from app.config import Settings, get_settings
from app.models.entities import NotificationLog, Order, Product
from app.services import order_service
from app.services.notify.wecom import send_wecom_markdown
from app.tasks.jobs import run_close_expired_orders


PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO"
    "+X2foAAAAASUVORK5CYII="
)


@pytest.fixture(autouse=True)
def qrcode_settings(monkeypatch, tmp_path):
    monkeypatch.setenv("PAY_MODE", "qrcode")
    monkeypatch.setenv("WECHAT_MOCK_MODE", "true")
    monkeypatch.setenv("WECOM_WEBHOOK_URL", "")
    monkeypatch.setenv("PAY_REVIEW_REMIND_HOURS", "24")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest_asyncio.fixture
async def notification_logs(monkeypatch, session_factory):
    tasks = []

    async def send(event_type, content, order_no=None, mention_mobiles=None):
        async with session_factory() as session:
            await send_wecom_markdown(
                event_type,
                content,
                order_no=order_no,
                mention_mobiles=mention_mobiles,
                session=session,
            )
            await session.commit()

    def dispatch(event_type, content, order_no=None, mention_mobiles=None):
        tasks.append(asyncio.create_task(send(event_type, content, order_no, mention_mobiles)))

    async def read(order_no):
        await asyncio.gather(*tasks)
        tasks.clear()
        async with session_factory() as session:
            return list(
                await session.scalars(
                    select(NotificationLog)
                    .where(NotificationLog.order_no == order_no)
                    .order_by(NotificationLog.id)
                )
            )

    monkeypatch.setattr(order_service, "fire_and_forget_wecom", dispatch)
    try:
        yield read
    finally:
        await asyncio.gather(*tasks)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def anonymous_login(client, device_id=None, **source):
    response = await client.post(
        "/api/h5/auth/anonymous", json={"device_id": str(device_id or uuid4()), **source}
    )
    assert response.status_code == 200, response.text
    data = response.json()
    return bearer(data["token"]), data["openid"]


async def admin_login(client, username="admin"):
    response = await client.post(
        "/api/admin/auth/login", json={"username": username, "password": f"{username}123"}
    )
    assert response.status_code == 200, response.text
    return bearer(response.json()["token"])


async def create_qr_order(client, headers, **source):
    packages = (await client.get("/api/h5/packages")).json()["packages"]
    package = next(
        pkg for pkg in packages if pkg["scene"] == "PRIVATE_FAMILY" and pkg["sale_price"] == 27000
    )
    response = await client.post(
        "/api/h5/orders",
        headers=headers,
        json={
            "items": [{"package_id": package["id"], "quantity": 1}],
            "receiver_name": "扫码测试",
            "receiver_phone": "10000002222",
            "receiver_region": "上海市 上海市 演示区",
            "receiver_address": "演示路 12 号",
            **source,
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["order"]["pay_amount"] == data["pay_params"]["amountFen"] == 27000
    assert data["pay_params"]["qrcode"] is True
    assert data["pay_params"]["orderNo"] == data["order"]["order_no"]
    return data["order"]


async def claim_paid(client, headers, order_no, channel="wechat"):
    response = await client.post(
        f"/api/h5/orders/{order_no}/claim-paid", headers=headers, json={"pay_channel": channel}
    )
    assert response.status_code == 200, response.text
    claimed = response.json()
    assert claimed["status"] == "PAY_REVIEW"
    assert claimed["pay_channel"] == channel
    assert claimed["pay_claimed_at"]
    return claimed


async def upload_proof(client, headers, order_no, content=PNG, filename="received.png"):
    return await client.post(
        f"/api/h5/orders/{order_no}/pay-proof",
        headers=headers,
        files={"file": (filename, content, "image/png")},
    )


async def test_qrcode_claim_paid_only_notifies_finance_once(client, notification_logs):
    buyer, _ = await anonymous_login(client, saleId="DEMO-A", liveId="DEMO-DAY")
    order = await create_qr_order(client, buyer)
    order_no = order["order_no"]
    assert order["status"] == "PENDING_PAY"
    assert await notification_logs(order_no) == []

    uploaded = await upload_proof(client, buyer, order_no)
    assert uploaded.status_code == 200, uploaded.text
    proof_url = uploaded.json()["pay_proof_url"]
    claimed = await claim_paid(client, buyer, order_no, channel="alipay")
    assert claimed["pay_proof_url"] == proof_url
    duplicate = await client.post(
        f"/api/h5/orders/{order_no}/claim-paid", headers=buyer, json={"pay_channel": "wechat"}
    )
    assert duplicate.status_code in (200, 400, 409), duplicate.text
    orders = (await client.get("/api/h5/orders", headers=buyer)).json()
    assert orders[0]["pay_claimed_at"] == claimed["pay_claimed_at"]
    assert orders[0]["pay_channel"] == "alipay"

    logs = await notification_logs(order_no)
    assert [log.event_type for log in logs] == ["PAY_REVIEW"]
    assert all(
        text in logs[0].content
        for text in ("270", "扫码测试", "2222", "DEMO-A", proof_url, f"/admin/orders?orderNo={order_no}")
    )
    assert "10000002222" not in logs[0].content
    assert "演示路" not in logs[0].content
    assert "正赠分离拣货信息" not in logs[0].content


def test_production_blocks_explicit_mock_but_allows_qrcode():
    secret = "this-is-a-strong-runtime-secret-for-tests"
    with pytest.raises(RuntimeError, match="mock|MOCK"):
        Settings(app_env="production", pay_mode="mock", wechat_mock_mode=False, jwt_secret=secret).validate_safety()
    Settings(app_env="production", pay_mode="qrcode", wechat_mock_mode=True, jwt_secret=secret).validate_safety()


async def test_expired_pay_review_keeps_stock_reserved_until_admin_cancels(
    client, session_factory, notification_logs
):
    buyer, _ = await anonymous_login(client)
    order = await create_qr_order(client, buyer)
    order_no = order["order_no"]
    product_id = order["items"][0]["product_id"]
    reserved_quantity = sum(item["quantity"] for item in order["items"] if item["product_id"] == product_id)
    await claim_paid(client, buyer, order_no)
    await notification_logs(order_no)

    async with session_factory() as session:
        reserved_stock = (await session.get(Product, product_id)).stock
        await session.execute(
            update(Order)
            .where(Order.order_no == order_no)
            .values(created_at=datetime.now(timezone.utc) - timedelta(days=2))
        )
        await session.commit()
        assert await run_close_expired_orders(session, timeout_minutes=30) == 0
        assert (await session.get(Product, product_id)).stock == reserved_stock
        assert await session.scalar(select(Order.status).where(Order.order_no == order_no)) == "PAY_REVIEW"

    customer_cancel = await client.post(f"/api/h5/orders/{order_no}/cancel", headers=buyer)
    assert customer_cancel.status_code in (400, 409), customer_cancel.text
    administrator = await admin_login(client)
    admin_cancel = await client.post(
        f"/api/admin/orders/{order_no}/cancel", headers=administrator, json={"reason": "客户取消"}
    )
    assert admin_cancel.status_code == 200, admin_cancel.text
    await notification_logs(order_no)
    async with session_factory() as session:
        assert await session.scalar(select(Order.status).where(Order.order_no == order_no)) == "CANCELLED"
        assert (await session.get(Product, product_id)).stock == reserved_stock + reserved_quantity


async def test_confirmation_is_idempotent_and_triggers_fulfillment_once(client, notification_logs):
    buyer, _ = await anonymous_login(client)
    order_no = (await create_qr_order(client, buyer))["order_no"]
    await claim_paid(client, buyer, order_no)
    await notification_logs(order_no)
    administrator = await admin_login(client)
    outstanding = (await client.get("/api/admin/dashboard", headers=administrator)).json()
    assert outstanding["pending_review_count"] == 1
    assert outstanding["pending_ship_count"] == 0

    url = f"/api/admin/orders/{order_no}/confirm-paid"
    transaction_ids = ("QR_TEST_SETTLED", "QR_TEST_DUPLICATE")
    confirmations = await asyncio.gather(
        *(client.post(url, headers=administrator, json={"transaction_id": tx}) for tx in transaction_ids)
    )
    for response in confirmations:
        assert response.status_code == 200, response.text

    detail = (await client.get(f"/api/admin/orders/{order_no}", headers=administrator)).json()
    assert detail["status"] == "PAID"
    assert detail["transaction_id"] in transaction_ids
    assert {response.json()["transaction_id"] for response in confirmations} == {detail["transaction_id"]}
    assert "软木杯垫" in detail["bonus_gift_note"]
    settled = (await client.get("/api/admin/dashboard", headers=administrator)).json()
    assert settled["pending_review_count"] == 0
    assert settled["pending_ship_count"] == 1
    logs = await notification_logs(order_no)
    assert [log.event_type for log in logs] == ["PAY_REVIEW", "NEW_ORDER"]
    assert "正赠分离拣货信息" in logs[1].content


async def test_rejection_requires_reason_and_allows_customer_to_claim_again(client, notification_logs):
    buyer, _ = await anonymous_login(client)
    order_no = (await create_qr_order(client, buyer))["order_no"]
    await claim_paid(client, buyer, order_no)
    await notification_logs(order_no)
    administrator = await admin_login(client)
    url = f"/api/admin/orders/{order_no}/reject-paid"

    missing_reason = await client.post(url, headers=administrator, json={"reason": "   "})
    assert missing_reason.status_code in (400, 422), missing_reason.text
    rejected = await client.post(url, headers=administrator, json={"reason": "未查到对应到账记录"})
    assert rejected.status_code == 200, rejected.text
    after_rejection = (await client.get("/api/h5/orders", headers=buyer)).json()[0]
    assert after_rejection["status"] == "PENDING_PAY"
    assert after_rejection["pay_review_note"] == "未查到对应到账记录"
    continue_pay = await client.post(f"/api/h5/orders/{order_no}/continue-pay", headers=buyer)
    assert continue_pay.status_code == 200 and continue_pay.json()["pay_params"]["qrcode"] is True

    await claim_paid(client, buyer, order_no, channel="alipay")
    assert [log.event_type for log in await notification_logs(order_no)] == ["PAY_REVIEW", "PAY_REVIEW"]


async def test_shipper_cannot_view_or_review_claimed_orders(client, notification_logs):
    buyer, _ = await anonymous_login(client)
    order_no = (await create_qr_order(client, buyer))["order_no"]
    await claim_paid(client, buyer, order_no)
    shipper = await admin_login(client, "shipper")
    administrator = await admin_login(client)
    admin_order = f"/api/admin/orders/{order_no}"

    for action, body in (("confirm-paid", {}), ("reject-paid", {"reason": "未到账"})):
        response = await client.post(f"{admin_order}/{action}", headers=shipper, json=body)
        assert response.status_code == 403, response.text
    assert (await client.get(admin_order, headers=shipper)).status_code in (403, 404)
    for headers, expected in ((shipper, []), (administrator, [order_no])):
        listed = await client.get("/api/admin/orders?status=PAY_REVIEW", headers=headers)
        assert listed.status_code == 200, listed.text
        assert [order["order_no"] for order in listed.json()["items"]] == expected


async def test_admin_can_confirm_without_customer_claim(client, notification_logs):
    buyer, _ = await anonymous_login(client)
    order_no = (await create_qr_order(client, buyer))["order_no"]
    administrator = await admin_login(client)
    response = await client.post(f"/api/admin/orders/{order_no}/confirm-paid", headers=administrator)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "PAID"
    assert response.json()["transaction_id"] == f"QR_{order_no}"
    assert [log.event_type for log in await notification_logs(order_no)] == ["NEW_ORDER"]


async def test_anonymous_device_identity_retains_first_sale_and_isolates_orders(client):
    device = uuid4()
    buyer, openid = await anonymous_login(
        client, device, saleId="DEMO-A", liveId="DEMO-DAY", scene="PRIVATE_FAMILY"
    )
    renewed, renewed_openid = await anonymous_login(client, device, saleId="DEMO-B")
    other_buyer, other_openid = await anonymous_login(client)
    assert openid.startswith("qr_") and renewed_openid == openid and other_openid != openid
    profile = await client.get("/api/h5/me", headers=renewed)
    assert profile.json()["first_sale_id"] == "DEMO-A"

    order = await create_qr_order(client, buyer, live_id="DEMO-DAY")
    assert order["sale_id"] == "DEMO-A" and order["live_id"] == "DEMO-DAY"
    own_orders = (await client.get("/api/h5/orders", headers=renewed)).json()
    assert [listed["order_no"] for listed in own_orders] == [order["order_no"]]
    assert (await client.get("/api/h5/orders", headers=other_buyer)).json() == []
    claim = await client.post(
        f"/api/h5/orders/{order['order_no']}/claim-paid",
        headers=other_buyer,
        json={"pay_channel": "wechat"},
    )
    assert claim.status_code == 404
    assert (await upload_proof(client, other_buyer, order["order_no"])).status_code == 404


async def test_payment_proof_validates_image_and_limits_uploads(client, notification_logs):
    buyer, _ = await anonymous_login(client)
    order_no = (await create_qr_order(client, buyer))["order_no"]
    assert (await upload_proof(client, {}, order_no)).status_code == 401
    invalid = await upload_proof(client, buyer, order_no, content=b"not an image")
    assert invalid.status_code in (400, 415, 422), invalid.text
    wrong_extension = await upload_proof(client, buyer, order_no, filename="received.jpg")
    assert wrong_extension.status_code in (400, 415, 422), wrong_extension.text
    oversized = await upload_proof(client, buyer, order_no, content=PNG + bytes(5 * 1024 * 1024))
    assert oversized.status_code in (400, 413, 422), oversized.text

    urls = []
    for index in range(5):
        if index == 1:
            await claim_paid(client, buyer, order_no)
            await notification_logs(order_no)
        uploaded = await upload_proof(client, buyer, order_no)
        assert uploaded.status_code == 200, uploaded.text
        urls.append(uploaded.json()["pay_proof_url"])
    assert len(set(urls)) == 5
    assert urls[-1].startswith("/uploads/") and not urls[-1].endswith("received.png")
    image = await client.get(urls[-1])
    assert image.status_code == 200 and image.content == PNG

    over_limit = await upload_proof(client, buyer, order_no)
    assert over_limit.status_code in (400, 409, 429), over_limit.text
    administrator = await admin_login(client)
    detail = (await client.get(f"/api/admin/orders/{order_no}", headers=administrator)).json()
    assert detail["pay_proof_url"] == urls[-1]


async def test_overdue_review_reminder_is_sent_once_without_closing_order(
    client, session_factory, notification_logs, monkeypatch
):
    from app.tasks.jobs import run_pay_review_reminders

    monkeypatch.setenv("PAY_REVIEW_REMIND_HOURS", "2")
    get_settings.cache_clear()
    buyer, _ = await anonymous_login(client)
    order_no = (await create_qr_order(client, buyer))["order_no"]
    await claim_paid(client, buyer, order_no)
    await notification_logs(order_no)
    async with session_factory() as session:
        assert await run_pay_review_reminders(session) == 0
        await session.execute(
            update(Order)
            .where(Order.order_no == order_no)
            .values(pay_claimed_at=datetime.now(timezone.utc) - timedelta(hours=3))
        )
        await session.commit()
        assert await run_pay_review_reminders(session) == 1
        assert await run_pay_review_reminders(session) == 0
        assert await session.scalar(select(Order.status).where(Order.order_no == order_no)) == "PAY_REVIEW"
    assert [log.event_type for log in await notification_logs(order_no)] == [
        "PAY_REVIEW",
        "PAY_REVIEW_OVERDUE",
    ]


async def test_switching_to_wechat_preserves_checking_existing_qrcode_orders(
    client, notification_logs, monkeypatch
):
    device = uuid4()
    buyer, openid = await anonymous_login(client, device)
    order_no = (await create_qr_order(client, buyer))["order_no"]
    await claim_paid(client, buyer, order_no)
    await notification_logs(order_no)

    monkeypatch.setenv("PAY_MODE", "wechat_v3")
    get_settings.cache_clear()
    config = (await client.get("/api/public/config")).json()
    assert config["pay_mode"] == "wechat_v3" and config["mock_mode"] is False
    renewed, renewed_openid = await anonymous_login(client, device)
    assert renewed_openid == openid
    existing = (await client.get("/api/h5/orders", headers=renewed)).json()[0]
    assert existing["status"] == "PAY_REVIEW"
    assert existing["pay_mode"] == "qrcode"

    new_device = await client.post("/api/h5/auth/anonymous", json={"device_id": str(uuid4())})
    assert new_device.status_code in (400, 403, 404), new_device.text
    administrator = await admin_login(client)
    confirmed = await client.post(f"/api/admin/orders/{order_no}/confirm-paid", headers=administrator)
    assert confirmed.status_code == 200, confirmed.text
    assert [log.event_type for log in await notification_logs(order_no)] == ["PAY_REVIEW", "NEW_ORDER"]


async def test_legacy_mock_flag_cannot_confirm_qrcode_order(client, notification_logs):
    buyer, _ = await anonymous_login(client)
    order_no = (await create_qr_order(client, buyer))["order_no"]
    response = await client.post("/api/pay/mock/confirm", headers=buyer, json={"order_no": order_no})
    assert response.status_code == 404, response.text
    order = (await client.get("/api/h5/orders", headers=buyer)).json()[0]
    assert order["status"] == "PENDING_PAY"
    assert await notification_logs(order_no) == []


async def test_only_admin_can_change_public_payment_settings(client):
    administrator = await admin_login(client)
    shipper = await admin_login(client, "shipper")
    before = (await client.get("/api/public/config")).json()
    assert before["payment_qr_url"] == "/pay-qr-wechat.png"
    uploaded = await client.post(
        "/api/admin/uploads/image",
        headers=administrator,
        files={"file": ("replacement.png", PNG, "image/png")},
    )
    assert uploaded.status_code == 200, uploaded.text
    replacement = {
        "payment_qr_url": uploaded.json()["url"],
        "payment_qr_alipay_url": "",
        "payment_tip": "转账时请备注手机尾号",
    }
    forbidden = await client.put("/api/admin/settings", headers=shipper, json=replacement)
    assert forbidden.status_code == 403, forbidden.text
    saved = await client.put("/api/admin/settings", headers=administrator, json=replacement)
    assert saved.status_code == 200, saved.text
    public = (await client.get("/api/public/config")).json()
    assert public["payment_qr_url"] == replacement["payment_qr_url"]
    assert public["payment_tip"] == replacement["payment_tip"]
