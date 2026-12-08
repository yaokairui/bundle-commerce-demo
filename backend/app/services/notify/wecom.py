from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from html import escape

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import async_session_factory
from app.models.entities import NotificationLog, Order

logger = logging.getLogger("wecom_notify")


def _fmt_yuan(fen: int) -> str:
    yuan, cents = divmod(fen, 100)
    return f"¥{yuan}.{cents:02d}"


def _fmt_dt(dt: datetime | None) -> str:
    if dt is None:
        return "-"
    local = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    # 转为北京时间 (+08:00)
    from datetime import timedelta

    cn = local + timedelta(hours=8)
    return cn.strftime("%Y-%m-%d %H:%M:%S")


def _summarize_packages(order: Order) -> str:
    seen: dict[tuple[int, str], int] = {}
    for item in order.items:
        key = (item.package_id, item.package_title)
        seen[key] = item.package_quantity
    return "、".join(f"{title} × {qty}" for (_, title), qty in seen.items())


def _summarize_skus_split(order: Order) -> tuple[str, str]:
    regular = [i for i in order.items if not i.is_gift]
    gifts = [i for i in order.items if i.is_gift]
    reg_str = "；".join(f"{i.product_name}({i.product_spec})×{i.quantity}" for i in regular) or "无"
    gift_str = "；".join(f"{i.product_name}({i.product_spec})×{i.quantity}" for i in gifts) or "无"
    return reg_str, gift_str


def build_new_order_markdown(order: Order, sale_name: str | None = None) -> str:
    settings = get_settings()
    admin_url = f"{settings.app_domain.rstrip('/')}/admin/orders?orderNo={order.order_no}"
    sale_label = f"{sale_name} ({order.sale_id})" if sale_name and order.sale_id else (order.sale_id or "自然流量")
    pkg_summary = _summarize_packages(order)
    reg_str, gift_str = _summarize_skus_split(order)
    bonus_line = f"\n彩蛋加赠：{order.bonus_gift_note}" if order.bonus_gift_note else ""
    copy_block = (
        f"收货人：{order.receiver_name}\n"
        f"电话：{order.receiver_phone}\n"
        f"地址：{order.receiver_region} {order.receiver_address}\n"
        f"【正装区(原价实收)】：{reg_str}\n"
        f"【赠品区(¥0赠送)】：{gift_str}{bonus_line}\n"
        f"备注：{order.remark or '无'}"
    )
    bonus_md = f"\n> 🎁 <font color=\"warning\">{order.bonus_gift_note}</font>" if order.bonus_gift_note else ""
    return (
        f"## 🛒 新订单待发货\n"
        f"> 订单号：`{order.order_no}`\n"
        f"> 套餐：{pkg_summary}\n"
        f"> 实付原价：<font color=\"info\">{_fmt_yuan(order.pay_amount)}</font>\n"
        f"> 销售归属：{sale_label}\n"
        f"> 付款时间：{_fmt_dt(order.paid_at)}{bonus_md}\n\n"
        f"**📋 正赠分离拣货信息（可直接复制给仓库）：**\n"
        f"```\n{copy_block}\n```\n"
        f"[👉 手机点此打开后台填单号发货]({admin_url})"
    )


def build_pay_review_markdown(order: Order, sale_name: str | None = None) -> str:
    domain = get_settings().app_domain.rstrip("/")
    sale_label = f"{sale_name} ({order.sale_id})" if sale_name else (order.sale_id or "自然流量")
    receiver = escape(" ".join(order.receiver_name.split()))
    sale_label = escape(" ".join(sale_label.split()))
    channel = {"wechat": "微信", "alipay": "支付宝"}.get(order.pay_channel, "未指定")
    proof_line = f"\n[查看付款截图]({domain}{order.pay_proof_url})" if order.pay_proof_url else ""
    return (
        "## 💰 客户已点扫码付款，请核对微信/支付宝到账\n"
        f"> 订单号：`{order.order_no}`\n"
        f"> 应付金额：**{_fmt_yuan(order.pay_amount)}**\n"
        f"> 收货人：{receiver} / 手机尾号 {order.receiver_phone[-4:]}\n"
        f"> 销售归属：{sale_label}\n"
        f"> 声明渠道：{channel}{proof_line}\n"
        f"[前往后台核收]({domain}/admin/orders?orderNo={order.order_no})"
    )


def build_pay_review_overdue_markdown(order: Order, hours: int) -> str:
    domain = get_settings().app_domain.rstrip("/")
    return (
        f"## ⏰ 扫码订单待核收超过 {hours} 小时\n"
        f"> 订单号：`{order.order_no}`\n"
        f"> 应付金额：**{_fmt_yuan(order.pay_amount)}** / 手机尾号 {order.receiver_phone[-4:]}\n"
        f"> 客户声明于：{_fmt_dt(order.pay_claimed_at)}\n"
        f"[前往后台核收]({domain}/admin/orders?orderNo={order.order_no})"
    )


def build_ship_remind_markdown(order: Order, hours: int) -> str:
    settings = get_settings()
    admin_url = f"{settings.app_domain.rstrip('/')}/admin/orders?orderNo={order.order_no}"
    return (
        f"## ⏰ 订单超时未发货提醒（已超 {hours} 小时）\n"
        f"> 订单号：`{order.order_no}`\n"
        f"> 套餐：{_summarize_packages(order)}\n"
        f"> 收货人：{order.receiver_name} / {order.receiver_phone}\n"
        f"> 付款时间：{_fmt_dt(order.paid_at)}\n"
        f"[👉 立即前往后台发货]({admin_url})"
    )


def build_cancel_refund_markdown(order: Order, action_label: str, reason: str) -> str:
    return (
        f"## ⚠️ 订单{action_label}通知（请勿发货）\n"
        f"> 订单号：`{order.order_no}`\n"
        f"> 套餐：{_summarize_packages(order)}\n"
        f"> 收货人：{order.receiver_name} / {order.receiver_phone}\n"
        f"> 原因：{reason or '无'}"
    )


def build_daily_report_markdown(
    yesterday_count: int,
    yesterday_amount_fen: int,
    pending_ship_count: int,
    overdue_orders: list[Order],
    pending_review_count: int = 0,
) -> str:
    settings = get_settings()
    admin_url = f"{settings.app_domain.rstrip('/')}/admin/orders?status=PAID"
    lines = [
        "## 📊 每日经营早报（09:00）",
        f"> 昨日成交订单：**{yesterday_count}** 单",
        f"> 昨日成交金额：<font color=\"info\">{_fmt_yuan(yesterday_amount_fen)}</font>",
        f"> 当前待发货：**{pending_ship_count}** 单",
        f"> 当前待核收：**{pending_review_count}** 单",
    ]
    if overdue_orders:
        lines.append("\n**超时未发货清单：**")
        for o in overdue_orders[:10]:
            lines.append(f"- `{o.order_no}` | {o.receiver_name} | 付款于 {_fmt_dt(o.paid_at)}")
    lines.append(f"\n[👉 查看待发货订单]({admin_url})")
    return "\n".join(lines)


async def send_wecom_markdown(
    event_type: str,
    content: str,
    order_no: str | None = None,
    mention_mobiles: list[str] | None = None,
    session: AsyncSession | None = None,
) -> str:
    """
    推送企业微信群机器人消息。
    - WECOM_WEBHOOK_URL 为空时打印日志并记录为 MOCK_LOGGED。
    - 配置了 Webhook 时最多重试 3 次，记录到 notification_logs。
    - 返回最终状态: SENT | MOCK_LOGGED | FAILED
    """
    settings = get_settings()
    webhook = settings.wecom_webhook_url.strip()

    status = "MOCK_LOGGED"
    attempts = 1
    error_message: str | None = None

    if not webhook:
        logger.info("[WeCom Mock Push][%s][order=%s]\n%s", event_type, order_no or "-", content)
        if mention_mobiles:
            logger.info("[WeCom Mock Mention] %s", ",".join(mention_mobiles))
    else:
        payload = {
            "msgtype": "markdown",
            "markdown": {"content": content},
        }
        status = "FAILED"
        for attempt in range(1, 4):
            attempts = attempt
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    resp = await client.post(webhook, json=payload)
                    data = resp.json()
                    if resp.status_code == 200 and data.get("errcode") == 0:
                        status = "SENT"
                        error_message = None
                        # markdown 不直接支持 mentioned_mobile_list，若需要 @ 负责人补发一条简短 text 触发强提醒
                        if mention_mobiles:
                            await client.post(
                                webhook,
                                json={
                                    "msgtype": "text",
                                    "text": {
                                        "content": f"请及时处理订单 {order_no or ''}".strip(),
                                        "mentioned_mobile_list": mention_mobiles,
                                    },
                                },
                            )
                        break
                    error_message = f"HTTP {resp.status_code}: {data}"
            except Exception as exc:
                error_message = str(exc)
            if attempt < 3:
                await asyncio.sleep(attempt)

        if status == "FAILED":
            logger.error("[WeCom Push Failed][%s][order=%s] %s", event_type, order_no, error_message)

    log_entry = NotificationLog(
        channel="wecom",
        event_type=event_type,
        order_no=order_no,
        content=content,
        status=status,
        attempts=attempts,
        error_message=error_message[:500] if error_message else None,
    )
    if session is not None:
        session.add(log_entry)
        await session.flush()
    else:
        async with async_session_factory() as own_session:
            own_session.add(log_entry)
            await own_session.commit()

    return status


def fire_and_forget_wecom(
    event_type: str,
    content: str,
    order_no: str | None = None,
    mention_mobiles: list[str] | None = None,
) -> None:
    """在支付回调等对响应时间敏感的场景中后台异步推送，失败不影响主流程。"""
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(
            send_wecom_markdown(
                event_type=event_type,
                content=content,
                order_no=order_no,
                mention_mobiles=mention_mobiles,
            )
        )
    except RuntimeError:
        logger.warning("No running event loop for fire_and_forget_wecom")
