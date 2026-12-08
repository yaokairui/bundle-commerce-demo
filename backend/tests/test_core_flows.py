from __future__ import annotations

import asyncio
import base64
import json
import os
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select, update

from app.config import Settings
from app.core.cache import MemoryCache
from app.models.entities import NotificationLog, Order, Package, Product, WechatUser
from app.services.excel_service import export_pending_ship_excel, import_tracking_excel
from app.services.order_service import (
    OrderError,
    cancel_pending_order,
    create_order,
    mark_order_paid,
    mark_order_refunded,
)
from app.services.pay.base import PrepayResult, QueryOrderResult
from app.services.pay.wechat_v3 import WechatPayV3Provider
from app.services.stock_service import StockNotEnoughError
from app.tasks.jobs import run_close_expired_orders, run_ship_reminders


async def _get_h5_headers(client, sale_id: str = "DEMO-A", live_id: str = "DEMO-DAY") -> dict[str, str]:
    resp = await client.get(
        "/api/wechat/oauth/url",
        params={"saleId": sale_id, "liveId": live_id, "path": "/customer-buy"},
    )
    assert resp.status_code == 200
    token = resp.json()["token"]
    return {"Authorization": f"Bearer {token}"}


async def _get_admin_headers(client, username: str = "admin", password: str = "admin123") -> dict[str, str]:
    resp = await client.post("/api/admin/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['token']}"}


@pytest.mark.asyncio
async def test_backend_price_snapshot_and_stock_reserve_release(client, session_factory):
    headers = await _get_h5_headers(client)
    pkgs = (await client.get("/api/h5/packages")).json()["packages"]
    pkg = pkgs[0]
    first_sku_id = pkg["items"][0]["product_id"]

    async with session_factory() as s:
        before_stock = (await s.get(Product, first_sku_id)).stock

    # 下单 2 套
    resp = await client.post(
        "/api/h5/orders",
        headers=headers,
        json={
            "items": [{"package_id": pkg["id"], "quantity": 2}],
            "receiver_name": "演示客户甲",
            "receiver_phone": "10000008000",
            "receiver_region": "上海市 上海市 演示区",
            "receiver_address": "演示路 12 号",
            "sale_id": "DEMO-A",
            "live_id": "DEMO-DAY",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    order_no = data["order"]["order_no"]
    assert data["order"]["pay_amount"] == pkg["sale_price"] * 2
    assert data["order"]["sale_id"] == "DEMO-A"
    assert data["order"]["live_id"] == "DEMO-DAY"

    # 验证库存已预扣
    async with session_factory() as s:
        after_stock = (await s.get(Product, first_sku_id)).stock
        assert after_stock == before_stock - pkg["items"][0]["quantity"] * 2

    # 取消订单应回补库存
    c_resp = await client.post(f"/api/h5/orders/{order_no}/cancel", headers=headers)
    assert c_resp.status_code == 200

    async with session_factory() as s:
        restored_stock = (await s.get(Product, first_sku_id)).stock
        assert restored_stock == before_stock


@pytest.mark.asyncio
async def test_concurrent_order_no_oversell(session_factory):
    # 把第一个单品库存设为 1，5 个协程并发抢购，只能成功 1 单
    async with session_factory() as s:
        pkg = await s.scalar(select(Package).order_by(Package.id.asc()).limit(1))
        first_item = pkg.items[0]
        await s.execute(update(Product).where(Product.id == first_item.product_id).values(stock=first_item.quantity))
        await s.commit()
        pkg_id = pkg.id
        target_sku_id = first_item.product_id

    async def try_buy(idx: int) -> bool:
        async with session_factory() as s:
            user = WechatUser(openid=f"concurrent_user_{idx}")
            s.add(user)
            await s.flush()
            try:
                await create_order(
                    session=s,
                    user=user,
                    package_selections=[(pkg_id, 1)],
                    receiver_name=f"买家{idx}",
                    receiver_phone=f"1000000100{idx}",
                    receiver_region="上海市 上海市 演示区",
                    receiver_address=f"测试路 {idx} 号",
                )
                return True
            except StockNotEnoughError:
                await s.rollback()
                return False

    results = await asyncio.gather(*(try_buy(i) for i in range(5)))
    assert results.count(True) == 1
    assert results.count(False) == 4

    async with session_factory() as s:
        sku = await s.get(Product, target_sku_id)
        assert sku.stock == 0


@pytest.mark.asyncio
async def test_pay_callback_idempotent_and_amount_mismatch(session_factory):
    async with session_factory() as s:
        user = WechatUser(openid="idempotent_user")
        s.add(user)
        await s.flush()
        pkg = await s.scalar(select(Package).order_by(Package.id.asc()).limit(1))
        order, _ = await create_order(
            session=s,
            user=user,
            package_selections=[(pkg.id, 1)],
            receiver_name="演示客户乙",
            receiver_phone="10000009000",
            receiver_region="上海市 上海市 演示区",
            receiver_address="演示路 12 号",
        )
        order_no = order.order_no
        pay_amount = order.pay_amount

    # 金额不匹配应拒绝
    async with session_factory() as s:
        with pytest.raises(OrderError):
            await mark_order_paid(s, order_no, "TX_BAD", pay_amount - 1, notify_async=False)

    # 连续调用 3 次 mark_order_paid，只有第一次生效且只产生 1 条企业微信提醒日志
    transitions = []
    for _ in range(3):
        async with session_factory() as s:
            _, changed = await mark_order_paid(s, order_no, "TX_OK_001", pay_amount, notify_async=False)
            transitions.append(changed)

    assert transitions == [True, False, False]

    async with session_factory() as s:
        logs = list(
            (
                await s.scalars(
                    select(NotificationLog).where(
                        NotificationLog.order_no == order_no,
                        NotificationLog.event_type == "NEW_ORDER",
                    )
                )
            ).all()
        )
        assert len(logs) == 1
        assert logs[0].status == "MOCK_LOGGED"


@pytest.mark.asyncio
async def test_wechat_v3_sign_verify_and_decrypt():
    # 自生成 RSA2048 密钥对模拟商户私钥与微信支付公钥
    mch_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    wx_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    mch_priv_pem = mch_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    wx_pub_pem = wx_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    api_v3_key = "0123456789abcdef0123456789abcdef"  # 32 bytes
    cfg = Settings(
        wechat_mp_app_id="wx1234567890",
        wechat_pay_mch_id="demo-merchant",
        wechat_pay_api_v3_key=api_v3_key,
        wechat_pay_cert_serial_no="SERIAL001",
        wechat_pay_public_key_id="PUB_KEY_ID_TEST",
    )
    provider = WechatPayV3Provider(cfg, private_key_pem=mch_priv_pem, public_key_pem=wx_pub_pem)

    # 1. JSAPI 签名生成
    jsapi = provider.build_jsapi_pay_params("wx_prepay_123")
    assert jsapi["appId"] == "wx1234567890"
    assert jsapi["package"] == "prepay_id=wx_prepay_123"
    assert jsapi["signType"] == "RSA"
    assert len(jsapi["paySign"]) > 20

    # 2. 构造微信回调加密报文并签名
    plain_payload = {
        "mchid": "demo-merchant",
        "out_trade_no": "DEMO202601010001",
        "transaction_id": "DEMO-TXN-9999",
        "trade_state": "SUCCESS",
        "amount": {"total": 13900},
    }
    nonce_aes = b"123456789012"
    aad = b"transaction"
    ciphertext = AESGCM(api_v3_key.encode()).encrypt(
        nonce_aes, json.dumps(plain_payload).encode(), aad
    )
    body = json.dumps(
        {
            "resource": {
                "nonce": nonce_aes.decode(),
                "associated_data": aad.decode(),
                "ciphertext": base64.b64encode(ciphertext).decode(),
            }
        }
    )
    ts = "1733500000"
    hdr_nonce = "randomnonce123"
    sig = base64.b64encode(
        wx_key.sign(f"{ts}\n{hdr_nonce}\n{body}\n".encode(), padding.PKCS1v15(), hashes.SHA256())
    ).decode()

    assert provider.verify_notify_signature(ts, hdr_nonce, body, sig, serial="PUB_KEY_ID_TEST") is True
    assert provider.verify_notify_signature(ts, hdr_nonce, body, sig, serial="WRONG_SERIAL") is False
    assert provider.verify_notify_signature(ts, hdr_nonce, body + "x", sig, serial="PUB_KEY_ID_TEST") is False

    decrypted = provider.decrypt_notify_resource(json.loads(body)["resource"])
    assert decrypted["out_trade_no"] == "DEMO202601010001"
    assert decrypted["amount"]["total"] == 13900


@pytest.mark.asyncio
async def test_timeout_close_queries_before_closing_and_ship_remind_levels(session_factory):
    # 创建一个已超时的待支付订单，测试关单 + 回补库存
    async with session_factory() as s:
        user = WechatUser(openid="timeout_user")
        s.add(user)
        await s.flush()
        pkg = await s.scalar(select(Package).order_by(Package.id.asc()).limit(1))
        sku_id = pkg.items[0].product_id
        stock_before = (await s.get(Product, sku_id)).stock

        order, _ = await create_order(
            session=s,
            user=user,
            package_selections=[(pkg.id, 1)],
            receiver_name="王五",
            receiver_phone="10000007000",
            receiver_region="上海市 上海市 演示区",
            receiver_address="演示路 12 号",
        )
        # 强制把 created_at 改到 2 小时前
        await s.execute(
            update(Order)
            .where(Order.id == order.id)
            .values(created_at=datetime.now(timezone.utc) - timedelta(hours=2))
        )
        await s.commit()
        expired_no = order.order_no

    async with session_factory() as s:
        closed = await run_close_expired_orders(s, timeout_minutes=30)
        assert closed == 1
        refreshed = await s.scalar(select(Order).where(Order.order_no == expired_no))
        assert refreshed.status == "CANCELLED"
        assert (await s.get(Product, sku_id)).stock == stock_before

    # 测试超时未发货提醒档位 [4, 24] 不重复推送
    async with session_factory() as s:
        user = await s.scalar(select(WechatUser).where(WechatUser.openid == "timeout_user"))
        pkg = await s.scalar(select(Package).order_by(Package.id.asc()).limit(1))
        order2, _ = await create_order(
            session=s,
            user=user,
            package_selections=[(pkg.id, 1)],
            receiver_name="赵六",
            receiver_phone="10000006000",
            receiver_region="上海市 上海市 演示区",
            receiver_address="演示路 12 号",
        )
        await mark_order_paid(
            s,
            order2.order_no,
            "TX_REMIND",
            order2.pay_amount,
            paid_at=datetime.now(timezone.utc) - timedelta(hours=5),
            notify_async=False,
        )
        o2_no = order2.order_no

    async with session_factory() as s:
        # 5 小时命中 4h 档
        assert await run_ship_reminders(s, levels=[4, 24]) == 1
        # 再跑一次不应重复推送
        assert await run_ship_reminders(s, levels=[4, 24]) == 0
        # 把 paid_at 改到 25 小时前，命中 24h 档
        await s.execute(
            update(Order)
            .where(Order.order_no == o2_no)
            .values(paid_at=datetime.now(timezone.utc) - timedelta(hours=25))
        )
        await s.commit()
        assert await run_ship_reminders(s, levels=[4, 24]) == 1
        assert await run_ship_reminders(s, levels=[4, 24]) == 0


@pytest.mark.asyncio
async def test_shipper_role_isolation_and_excel_roundtrip(client, session_factory):
    h5_headers = await _get_h5_headers(client)
    pkgs = (await client.get("/api/h5/packages")).json()["packages"]

    order_resp = await client.post(
        "/api/h5/orders",
        headers=h5_headers,
        json={
            "items": [{"package_id": pkgs[0]["id"], "quantity": 1}],
            "receiver_name": "孙七",
            "receiver_phone": "10000005000",
            "receiver_region": "上海市 上海市 演示区",
            "receiver_address": "演示路 12 号",
        },
    )
    order_no = order_resp.json()["order"]["order_no"]
    await client.post("/api/pay/mock/confirm", headers=h5_headers, json={"order_no": order_no})

    shipper_headers = await _get_admin_headers(client, "shipper", "shipper123")
    admin_headers = await _get_admin_headers(client, "admin", "admin123")

    # 发货员无法访问单品管理
    assert (await client.get("/api/admin/products", headers=shipper_headers)).status_code == 403

    # 发货员看订单不应包含结算价字段；管理员可以看到
    s_detail = (await client.get(f"/api/admin/orders/{order_no}", headers=shipper_headers)).json()
    a_detail = (await client.get(f"/api/admin/orders/{order_no}", headers=admin_headers)).json()
    assert "total_settlement_amount" not in s_detail
    assert "unit_settlement_price" not in s_detail["items"][0]
    assert "total_settlement_amount" in a_detail
    assert a_detail["total_settlement_amount"] > 0

    # Excel 导出与导入
    exp_resp = await client.get("/api/admin/orders/export/pending-ship", headers=shipper_headers)
    assert exp_resp.status_code == 200
    assert len(exp_resp.content) > 1000

    # 在导出的 Excel 里回填快递公司和单号再导入（第13列快递公司，第14列快递单号）
    from io import BytesIO
    from openpyxl import load_workbook

    wb = load_workbook(BytesIO(exp_resp.content))
    ws = wb.active
    ws.cell(row=2, column=13, value="顺丰速运")
    ws.cell(row=2, column=14, value="SF1234567890")
    out_buf = BytesIO()
    wb.save(out_buf)

    imp_resp = await client.post(
        "/api/admin/orders/import/tracking",
        headers=shipper_headers,
        files={"file": ("tracking.xlsx", out_buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert imp_resp.status_code == 200
    assert imp_resp.json()["success"] == 1


@pytest.mark.asyncio
async def test_production_safety_and_cache():
    # 生产模式开启 Mock 必须拒绝启动
    bad_cfg = Settings(app_env="production", wechat_mock_mode=True, jwt_secret="a-very-strong-secret-32-chars-long")
    with pytest.raises(RuntimeError):
        bad_cfg.validate_safety()

    # MemoryCache 基本读写与前缀清理
    cache = MemoryCache()
    await cache.set("packages:a", {"ok": 1}, ttl=10)
    await cache.set("packages:b", {"ok": 2}, ttl=10)
    assert await cache.get("packages:a") == {"ok": 1}
    await cache.delete_prefix("packages:")
    assert await cache.get("packages:a") is None
    assert await cache.get("packages:b") is None


@pytest.mark.asyncio
async def test_mock_pay_endpoint_404_when_mock_disabled(client, monkeypatch):
    monkeypatch.setenv("WECHAT_MOCK_MODE", "false")
    from app.config import get_settings

    get_settings.cache_clear()
    # 先用 JWT 直接签发一个 token 访问 /api/pay/mock/confirm
    from app.core.security import create_access_token
    from app.models.entities import WechatUser

    # 通过 mock=false 访问应返回 404（先用默认 mock=true 拿用户，再切 false）
    monkeypatch.setenv("WECHAT_MOCK_MODE", "true")
    get_settings.cache_clear()
    headers = await _get_h5_headers(client)

    monkeypatch.setenv("WECHAT_MOCK_MODE", "false")
    get_settings.cache_clear()
    resp = await client.post("/api/pay/mock/confirm", headers=headers, json={"order_no": "DEMO000000"})
    assert resp.status_code == 404
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_demo_package_math_seat_limit_and_bonus(client, session_factory):
    # 1. 核对全部模拟套餐：正装小计 == sale_price，赠品小计 == gift_value，一分不差
    resp = await client.get("/api/h5/packages")
    assert resp.status_code == 200
    pkgs = resp.json()["packages"]
    assert len(pkgs) == 9
    for pkg in pkgs:
        reg_sum = sum(i["unit_price"] * i["quantity"] for i in pkg["items"] if not i["is_gift"])
        gift_sum = sum(i["unit_price"] * i["quantity"] for i in pkg["items"] if i["is_gift"])
        assert reg_sum == pkg["sale_price"], f"{pkg['title']} 正装金额不匹配: {reg_sum} != {pkg['sale_price']}"
        assert gift_sum == pkg["gift_value"], f"{pkg['title']} 赠品金额不匹配: {gift_sum} != {pkg['gift_value']}"

    # 2. 验证私域满 ¥270 付款后自动获得「前20名软木杯垫彩蛋」且赠品 ¥0 结算
    h5_headers = await _get_h5_headers(client)
    bonus_package = next(p for p in pkgs if p["scene"] == "PRIVATE_FAMILY" and p["sale_price"] == 27000)
    o_resp = await client.post(
        "/api/h5/orders",
        headers=h5_headers,
        json={
            "items": [{"package_id": bonus_package["id"], "quantity": 1}],
            "receiver_name": "测试团长",
            "receiver_phone": "10000002222",
            "receiver_region": "上海市 上海市 演示区",
            "receiver_address": "演示路 12 号",
        },
    )
    assert o_resp.status_code == 200
    order_no = o_resp.json()["order"]["order_no"]
    pay_resp = await client.post("/api/pay/mock/confirm", headers=h5_headers, json={"order_no": order_no})
    assert pay_resp.status_code == 200
    paid_order = pay_resp.json()
    assert paid_order["bonus_gift_note"] is not None
    assert "软木杯垫" in paid_order["bonus_gift_note"]

    # 3. 验证经销批发 ¥1,569 档限量 3 席锁仓红线
    limited_package = next(p for p in pkgs if p["scene"] == "WHOLESALE" and p["sale_price"] == 156900)
    assert limited_package["max_sales_limit"] == 3
    over_resp = await client.post(
        "/api/h5/orders",
        headers=h5_headers,
        json={
            "items": [{"package_id": limited_package["id"], "quantity": 4}],
            "receiver_name": "大客户",
            "receiver_phone": "10000003333",
            "receiver_region": "上海市 上海市 演示区",
            "receiver_address": "演示路 12 号",
        },
    )
    assert over_resp.status_code == 400
    assert "限量 3 席" in over_resp.json()["detail"]
