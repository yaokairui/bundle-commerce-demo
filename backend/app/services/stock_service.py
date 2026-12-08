from __future__ import annotations

from collections import defaultdict
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import OrderItem, Package, Product


class StockNotEnoughError(Exception):
    def __init__(self, product_id: int, product_name: str = "") -> None:
        self.product_id = product_id
        self.product_name = product_name
        super().__init__(f"商品库存不足：{product_name or product_id}")


def compute_package_available_stock(package: Package) -> int:
    """
    套餐可售数量 = 所含单品（正装 + 赠品合并计数）库存换算的最小值（仅计算上架中的单品）。
    同一单品若同时出现在正装区与赠品区，需合并扣减数量后再计算可售套数。
    """
    if not package.items:
        return 0
    sku_totals: dict[int, int] = defaultdict(int)
    sku_products: dict[int, Product | None] = {}
    for item in package.items:
        if item.quantity <= 0:
            return 0
        sku_totals[item.product_id] += item.quantity
        sku_products[item.product_id] = item.product

    available: int | None = None
    for pid, total_need in sku_totals.items():
        product = sku_products[pid]
        if product is None or product.status != "ON":
            return 0
        can_make = product.stock // total_need
        available = can_make if available is None else min(available, can_make)
    return max(available or 0, 0)


async def reserve_sku_stock(
    session: AsyncSession,
    sku_quantities: dict[int, int],
    sku_names: dict[int, str] | None = None,
) -> None:
    """
    在当前事务内按 product_id 排序后逐个条件更新扣减库存，
    避免死锁且防止并发超卖。任何一条 rowcount == 0 抛出异常由外层事务回滚。
    """
    sku_names = sku_names or {}
    for product_id in sorted(sku_quantities.keys()):
        need = sku_quantities[product_id]
        if need <= 0:
            continue
        result = await session.execute(
            update(Product)
            .where(
                Product.id == product_id,
                Product.status == "ON",
                Product.stock >= need,
            )
            .values(stock=Product.stock - need)
        )
        if result.rowcount == 0:
            raise StockNotEnoughError(product_id, sku_names.get(product_id, ""))


async def release_order_stock(session: AsyncSession, order_items: list[OrderItem]) -> None:
    """回补订单预扣的 SKU 库存。调用方必须通过订单状态条件更新保证仅回补一次。"""
    sku_quantities: dict[int, int] = defaultdict(int)
    for item in order_items:
        sku_quantities[item.product_id] += item.quantity

    for product_id in sorted(sku_quantities.keys()):
        qty = sku_quantities[product_id]
        if qty <= 0:
            continue
        await session.execute(
            update(Product)
            .where(Product.id == product_id)
            .values(stock=Product.stock + qty)
        )
