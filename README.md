# 方寸集物 · H5 套餐商城

面向移动端的组合套餐商城和履约后台。顾客从推广链接进入，选择正装与赠品套餐并提交付款声明。企业微信提醒财务核收。确认到账后，仓库收到正赠分列的拣货信息和发货入口，顾客回到订单页即可查到物流。

方寸集物是虚构品牌。商城、收银台和后台使用模拟商品、库存、客户、销售归属与运单数据。

## 演示

<p>
  <img src="docs/media/storefront.png" width="300" alt="手机端商城展示家居套餐、正装与赠品数量及结算栏">
  <img src="docs/media/checkout-demo.gif" width="300" alt="选择套餐、智能识别地址、模拟提交付款声明，随后查看发货结果">
</p>

| 后台工作台 | 财务核收 | 仓库履约 |
| --- | --- | --- |
| [查看订单概况](docs/media/dashboard.png) | [查看待核收订单](docs/media/payment-review.png) | [查看正赠明细与发货结果](docs/media/fulfillment.png) |

### 企业微信提醒与早报

顾客声明付款时，财务收到订单金额、手机尾号和核收入口。确认到账后，仓库收到收货信息、正赠分列的拣货清单和发货入口。

<img src="docs/media/wecom-notifications.png" width="680" alt="同一笔模拟订单的企业微信提醒预览，上方为财务核收提醒，下方为仓库的正赠拣货清单和发货入口">

每天 09:00 推送经营早报，汇总昨日成交单量与金额，以及当前待发货和待核收订单。消息附待发货列表入口。

<img src="docs/media/wecom-daily-report.png" width="540" alt="企业微信每日经营早报的模拟消息，含昨日成交单量和金额，以及当前待发货和待核收单量">

两张配图均基于群聊参考截图编辑，使用模拟数据。

[个人官网项目介绍与素材](docs/portfolio.md)

## 本地运行

前端使用 React、TypeScript、Vite、Tailwind CSS 和 Ant Design。后端使用 FastAPI、SQLAlchemy、Alembic 和 SQLite。

准备 Python 3.11–3.13、uv 和 Node.js 20 或更新的 LTS 版本。在仓库根目录打开两个终端。

**终端 1 · 后端**

```bash
cd backend
uv sync --locked --extra dev
uv run --locked alembic upgrade head
uv run --locked python -m app.scripts.seed
uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8017
```

**终端 2 · 前端**

```bash
cd frontend
npm ci
npm run dev
```

- [H5 商城（带模拟销售归属）](http://127.0.0.1:5177/customer-buy?saleId=DEMO-A&liveId=DEMO-DAY)
- [管理后台](http://127.0.0.1:5177/admin)
- [FastAPI 接口文档](http://127.0.0.1:8017/docs)

| 本地演示角色 | 账号 | 密码 |
| --- | --- | --- |
| 管理员 | `admin` | `admin123` |
| 发货员 | `shipper` | `shipper123` |

初始化脚本会填充 8 款商品、9 套组合、2 个销售来源和 1 个推广活动。订单由你在本地体验时创建。可在下单页通过「智能粘贴」使用以下演示地址。

```text
演示客户甲 10000002222 浙江省杭州市演示区演示路 12 号
```

### 体验待核收流程

默认启动模拟收银台。要体验动图里的手动核收流程，停掉演示后端，在 `backend` 目录用以下命令重新启动。

macOS 或 Linux

```bash
PAY_MODE=qrcode uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8017
```

Windows PowerShell

```powershell
$env:PAY_MODE = "qrcode"
uv run --locked uvicorn app.main:app --host 127.0.0.1 --port 8017
```

顾客端选套餐并填写地址，打开收银台后直接点「我已完成付款」。演示码只包含标记文本。管理员在「订单与发货」确认到账，再填写虚构快递公司「演示速递」与运单号 `DEMO-TRACK-2222` 完成发货。

### 验证

```bash
cd backend
uv run --locked --extra dev pytest -q
```

```bash
cd frontend
npm run build
```
