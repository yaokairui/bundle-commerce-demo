from __future__ import annotations

from io import BytesIO
from datetime import timedelta, timezone

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import Order
from app.services.order_service import OrderError, ship_order


def export_pending_ship_excel(orders: list[Order]) -> bytes:
    """导出待发货清单给仓库打单。"""
    wb = Workbook()
    ws = wb.active
    ws.title = "待发货订单清单"

    headers = [
        "订单号",
        "下单时间",
        "付款时间",
        "收货人",
        "手机号",
        "省市区",
        "详细地址",
        "正装区明细（原价实收）",
        "赠品区明细（¥0结算）",
        "前20名彩蛋加赠",
        "买家备注",
        "销售归属",
        "快递公司（回填）",
        "快递单号（回填）",
    ]
    ws.append(headers)

    header_fill = PatternFill(start_color="E6F4EA", end_color="E6F4EA", fill_type="solid")
    header_font = Font(bold=True)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")

    def fmt_dt(dt):
        if not dt:
            return ""
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        cn = dt.astimezone(timezone.utc) + timedelta(hours=8)
        return cn.strftime("%Y-%m-%d %H:%M:%S")

    for o in orders:
        reg_text = "；".join(
            f"{i.product_name}({i.product_spec})×{i.quantity}" for i in o.items if not i.is_gift
        )
        gift_text = "；".join(
            f"{i.product_name}({i.product_spec})×{i.quantity}" for i in o.items if i.is_gift
        )
        ws.append(
            [
                o.order_no,
                fmt_dt(o.created_at),
                fmt_dt(o.paid_at),
                o.receiver_name,
                o.receiver_phone,
                o.receiver_region,
                o.receiver_address,
                reg_text,
                gift_text,
                o.bonus_gift_note or "",
                o.remark or "",
                o.sale_id or "",
                o.express_company or "",
                o.tracking_no or "",
            ]
        )

    widths = [24, 20, 20, 12, 15, 22, 32, 42, 38, 28, 22, 14, 18, 24]
    for idx, w in enumerate(widths, start=1):
        ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = w

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


async def import_tracking_excel(session: AsyncSession, content: bytes) -> dict:
    """
    批量导入快递单号。
    识别表头包含“订单号”“快递公司”“快递单号”（模糊前缀匹配，兼容导出模板直接回填）。
    """
    wb = load_workbook(BytesIO(content), read_only=True, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return {"success": 0, "failed": 0, "errors": ["表格为空"]}

    header = [str(c or "").strip() for c in rows[0]]
    col_order = next((i for i, h in enumerate(header) if "订单号" in h), None)
    col_company = next((i for i, h in enumerate(header) if "快递公司" in h), None)
    col_tracking = next((i for i, h in enumerate(header) if "快递单号" in h or "物流单号" in h), None)

    if col_order is None or col_company is None or col_tracking is None:
        return {
            "success": 0,
            "failed": 0,
            "errors": ["表头缺少必要列：请确保包含「订单号」「快递公司」「快递单号」"],
        }

    success = 0
    failed = 0
    errors: list[str] = []

    for row_idx, row in enumerate(rows[1:], start=2):
        order_no = str(row[col_order] or "").strip() if col_order < len(row) else ""
        company = str(row[col_company] or "").strip() if col_company < len(row) else ""
        tracking = str(row[col_tracking] or "").strip() if col_tracking < len(row) else ""
        if not order_no and not tracking:
            continue
        if not order_no or not company or not tracking:
            failed += 1
            errors.append(f"第 {row_idx} 行信息不完整（订单号/快递公司/单号必填）")
            continue
        try:
            await ship_order(session, order_no, company, tracking)
            success += 1
        except OrderError as exc:
            failed += 1
            errors.append(f"第 {row_idx} 行 ({order_no}): {exc.message}")

    return {"success": success, "failed": failed, "errors": errors[:50]}
