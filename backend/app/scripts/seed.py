from __future__ import annotations

import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.db import async_session_factory
from app.models.entities import AdminUser, Campaign, Package, PackageItem, Product, SalesRep


# All catalog values are fictional. Prices are in cents.
PRODUCTS = (
    ("FC-TOWEL", "云纹棉巾", "2 条/组", 4200, 2500, 240),
    ("FC-BAG", "折叠收纳袋", "1 只/袋", 1800, 900, 420),
    ("FC-TRAY", "原木托盘", "1 件/盒", 6200, 3200, 260),
    ("FC-CUP", "青砂陶杯", "300 ml/只", 4900, 2800, 330),
    ("FC-COASTER", "软木杯垫", "4 片/组", 2400, 1200, 330),
    ("FC-BOX", "日常收纳盒", "1 只/盒", 3200, 1700, 310),
    ("FC-CLOTH", "随手擦拭布", "1 张/袋", 900, 400, 480),
    ("FC-PAD", "绒面桌垫", "1 张/袋", 1200, 600, 420),
)

# Scene, title, paid items, gifts, optional sales cap.
PACKAGES = (
    ("PRIVATE_FAMILY", "居家初选 · 云纹棉巾组合",
     (("FC-TOWEL", 1), ("FC-BAG", 2)), (("FC-CLOTH", 1),), None),
    ("PRIVATE_FAMILY", "日常置物 · 青砂茶桌组合",
     (("FC-TRAY", 2), ("FC-CUP", 2), ("FC-COASTER", 2)), (("FC-PAD", 2), ("FC-CLOTH", 1)), None),
    ("PRIVATE_FAMILY", "整屋收纳 · 家庭补给组合",
     (("FC-BOX", 8), ("FC-BAG", 6)), (("FC-TOWEL", 1), ("FC-CLOTH", 3)), None),
    ("WELLNESS_STORE", "门店试样 · 桌面陈列组合",
     (("FC-TRAY", 1), ("FC-CUP", 2)), (("FC-COASTER", 1),), None),
    ("WELLNESS_STORE", "门店补货 · 家居选物组合",
     (("FC-TOWEL", 5), ("FC-BOX", 5)), (("FC-BAG", 3),), None),
    ("WELLNESS_STORE", "主题布置 · 陈列套装",
     (("FC-TRAY", 6), ("FC-CUP", 6)), (("FC-PAD", 6), ("FC-CLOTH", 6)), None),
    ("WHOLESALE", "批发试箱 · 收纳组合",
     (("FC-BOX", 12), ("FC-BAG", 6)), (("FC-CLOTH", 6),), None),
    ("WHOLESALE", "整箱配货 · 家居组合",
     (("FC-COASTER", 15), ("FC-TOWEL", 12)), (("FC-BAG", 6),), None),
    ("WHOLESALE", "限量配货 · 选物组合",
     (("FC-TRAY", 12), ("FC-CUP", 9), ("FC-BOX", 12)), (("FC-PAD", 6), ("FC-CLOTH", 6)), 3),
)


async def seed_database(session: AsyncSession) -> None:
    for username, password, display_name in (
        ("admin", "admin123", "演示管理员"),
        ("shipper", "shipper123", "演示发货员"),
    ):
        if not await session.scalar(select(AdminUser.id).where(AdminUser.username == username)):
            session.add(AdminUser(
                username=username,
                password_hash=hash_password(password),
                display_name=display_name,
                role=username,
                is_active=True,
            ))

    for code, name, department in (
        ("DEMO-A", "演示顾问 A", "居家选物"),
        ("DEMO-B", "演示顾问 B", "门店合作"),
    ):
        if not await session.scalar(select(SalesRep.id).where(SalesRep.sale_code == code)):
            session.add(SalesRep(sale_code=code, name=name, department=department, status="ACTIVE"))

    campaign = await session.scalar(select(Campaign).where(Campaign.live_code == "DEMO-DAY"))
    if campaign is None:
        campaign = Campaign(live_code="DEMO-DAY", title="方寸集物 · 家居选物专场", status="ACTIVE")
        session.add(campaign)

    products: dict[str, Product] = {}
    for code, name, spec, price, cost, stock in PRODUCTS:
        product = await session.scalar(select(Product).where(Product.sku_code == code))
        if product is None:
            product = Product(
                sku_code=code, name=name, spec=spec, retail_price=price,
                internal_settlement_price=cost, stock=stock, status="ON",
            )
            session.add(product)
        products[code] = product
    await session.flush()

    for order, (scene, title, regular, gifts, limit) in enumerate(PACKAGES, start=1):
        exists = await session.scalar(select(Package.id).where(
            Package.campaign_id == campaign.id, Package.sort_order == order,
        ))
        if exists:
            continue
        sale_price = sum(products[code].retail_price * quantity for code, quantity in regular)
        gift_value = sum(products[code].retail_price * quantity for code, quantity in gifts)
        package = Package(
            title=title,
            detail_html="<p>正装与赠品分列，赠品随订单一起发货。</p>",
            original_price=sale_price + gift_value,
            sale_price=sale_price,
            gift_value=gift_value,
            scene=scene,
            max_sales_limit=limit,
            campaign_id=campaign.id,
            sort_order=order,
            status="ON",
        )
        session.add(package)
        for is_gift, items in ((False, regular), (True, gifts)):
            for code, quantity in items:
                session.add(PackageItem(
                    package=package, product=products[code], quantity=quantity, is_gift=is_gift,
                ))

    await session.commit()


async def main() -> None:
    async with async_session_factory() as session:
        await seed_database(session)
    print("方寸集物演示数据已初始化。")


if __name__ == "__main__":
    asyncio.run(main())
