import React, { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  App,
  AutoComplete,
  Button,
  Card,
  Descriptions,
  Drawer,
  Empty,
  Form,
  Image,
  Input,
  Modal,
  Pagination,
  Select,
  Space,
  Spin,
  Table,
  Tag,
} from "antd";
import { adminApi } from "../shared/api";
import {
  EXPRESS_COMPANIES,
  ORDER_STATUS_META,
  fenToYuan,
  formatDateTime,
} from "../shared/format";
import type { AdminUser } from "./AdminApp";

interface OrderItemAdmin {
  id: number;
  package_title: string;
  package_quantity: number;
  product_name: string;
  product_spec: string;
  quantity: number;
  is_gift?: boolean;
  gift_note?: string;
  unit_retail_price: number;
  unit_settlement_price?: number;
  subtotal_settlement_amount?: number;
}

interface OrderAdmin {
  id: number;
  order_no: string;
  scene?: string;
  sale_id?: string;
  live_id?: string;
  total_amount: number;
  pay_amount: number;
  total_settlement_amount?: number;
  status: string;
  transaction_id?: string;
  pay_mode?: "qrcode" | "wechat_v3" | "mock";
  pay_proof_url?: string | null;
  pay_claimed_at?: string | null;
  pay_review_note?: string | null;
  pay_channel?: "wechat" | "alipay" | null;
  paid_at?: string;
  receiver_name: string;
  receiver_phone: string;
  receiver_region: string;
  receiver_address: string;
  remark?: string;
  bonus_gift_note?: string;
  express_company?: string;
  tracking_no?: string;
  shipped_at?: string;
  cancel_reason?: string;
  refund_reason?: string;
  created_at: string;
  items: OrderItemAdmin[];
}

type ReasonActionType = "cancel" | "refund" | "reject-paid";

const REASON_ACTIONS = {
  cancel: { title: "取消订单", success: "已取消订单并回补库存" },
  refund: { title: "标记已退款", success: "已标记退款并回补库存" },
  "reject-paid": { title: "驳回付款声明", success: "已驳回，订单回到待支付" },
};

const PAY_CHANNEL_LABELS = { wechat: "微信", alipay: "支付宝" };

function canCopyForWarehouse(order: OrderAdmin): boolean {
  return !(order.pay_mode === "qrcode" && ["PENDING_PAY", "PAY_REVIEW"].includes(order.status));
}

export default function OrdersAdminPage({ user }: { user: AdminUser }) {
  const { message, modal } = App.useApp();
  const [searchParams] = useSearchParams();
  const requestedOrderNo = searchParams.get("orderNo") || "";
  const requestedStatus = searchParams.get("status") || "ALL";
  const [orders, setOrders] = useState<OrderAdmin[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(false);

  const [orderNoFilter, setOrderNoFilter] = useState(requestedOrderNo);
  const [statusFilter, setStatusFilter] = useState(requestedStatus);
  const [phoneFilter, setPhoneFilter] = useState("");
  const [saleIdFilter, setSaleIdFilter] = useState("");

  const [detailOrder, setDetailOrder] = useState<OrderAdmin | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [proofPreview, setProofPreview] = useState(false);
  const [shipTarget, setShipTarget] = useState<OrderAdmin | null>(null);
  const [confirmTarget, setConfirmTarget] = useState<OrderAdmin | null>(null);
  const [transactionId, setTransactionId] = useState("");
  const [paymentActionBusy, setPaymentActionBusy] = useState(false);
  const [reasonAction, setReasonAction] = useState<{
    order: OrderAdmin;
    type: ReasonActionType;
  } | null>(null);

  const [shipForm] = Form.useForm();
  const [reasonForm] = Form.useForm();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const detailRequestId = useRef(0);
  const listRequestId = useRef(0);

  const loadOrders = async (
    p = page,
    filters = { orderNo: orderNoFilter, status: statusFilter, phone: phoneFilter, saleId: saleIdFilter }
  ) => {
    const requestId = ++listRequestId.current;
    setPage(p);
    setLoading(true);
    try {
      const qs = new URLSearchParams();
      qs.set("page", String(p));
      qs.set("page_size", "20");
      if (filters.orderNo.trim()) qs.set("order_no", filters.orderNo.trim());
      if (filters.status !== "ALL") qs.set("status", filters.status);
      if (filters.phone.trim()) qs.set("phone", filters.phone.trim());
      if (filters.saleId.trim()) qs.set("sale_id", filters.saleId.trim());

      const resp = await adminApi.get<{ total: number; items: OrderAdmin[] }>(
        `/admin/orders?${qs.toString()}`
      );
      if (listRequestId.current === requestId) {
        setOrders(resp.items);
        setTotal(resp.total);
      }
    } catch (err) {
      if (listRequestId.current === requestId) {
        message.error(err instanceof Error ? err.message : "加载订单失败");
      }
    } finally {
      if (listRequestId.current === requestId) setLoading(false);
    }
  };

  const showDetail = async (orderNo: string) => {
    const requestId = ++detailRequestId.current;
    setDetailOrder(null);
    setDetailLoading(true);
    try {
      const order = await adminApi.get<OrderAdmin>(`/admin/orders/${encodeURIComponent(orderNo)}`);
      if (detailRequestId.current === requestId) setDetailOrder(order);
    } catch (error) {
      if (detailRequestId.current === requestId) {
        message.error(error instanceof Error ? error.message : "加载订单详情失败");
      }
    } finally {
      if (detailRequestId.current === requestId) setDetailLoading(false);
    }
  };

  const closeDetail = () => {
    detailRequestId.current += 1;
    setDetailOrder(null);
    setDetailLoading(false);
    setProofPreview(false);
  };

  useEffect(() => {
    const status = user.role === "shipper" && ["PENDING_PAY", "PAY_REVIEW"].includes(requestedStatus)
      ? "ALL"
      : requestedStatus;
    setOrderNoFilter(requestedOrderNo);
    setStatusFilter(status);
    setPhoneFilter("");
    setSaleIdFilter("");
    void loadOrders(1, { orderNo: requestedOrderNo, status, phone: "", saleId: "" });
    if (requestedOrderNo) void showDetail(requestedOrderNo);
    else closeDetail();
  }, [requestedOrderNo, requestedStatus, user.role]);

  const updateDetail = (order: OrderAdmin) => {
    setDetailOrder((current) => (current?.order_no === order.order_no ? order : current));
  };

  const handleCopyForWarehouse = async (order: OrderAdmin) => {
    const regText =
      order.items
        .filter((i) => !i.is_gift)
        .map((i) => `${i.product_name}(${i.product_spec})×${i.quantity}`)
        .join("；") || "无";
    const giftText =
      order.items
        .filter((i) => i.is_gift)
        .map((i) => `${i.product_name}(${i.product_spec})×${i.quantity}`)
        .join("；") || "无";
    const bonusLine = order.bonus_gift_note ? `\n彩蛋加赠：${order.bonus_gift_note}` : "";
    const text = `订单号：${order.order_no}\n收货人：${order.receiver_name}\n电话：${order.receiver_phone}\n地址：${order.receiver_region} ${order.receiver_address}\n【正装区(原价实收)】：${regText}\n【赠品区(¥0赠送)】：${giftText}${bonusLine}\n备注：${order.remark || "无"}`;
    try {
      await navigator.clipboard.writeText(text);
      message.success("已复制正赠分离拣货信息，可直接发给仓库");
    } catch {
      modal.info({ title: "发货信息（手动复制）", content: <pre className="whitespace-pre-wrap text-xs">{text}</pre> });
    }
  };

  const openShipModal = (order: OrderAdmin) => {
    setShipTarget(order);
    shipForm.setFieldsValue({
      express_company: order.express_company || "顺丰速运",
      tracking_no: order.tracking_no || "",
    });
  };

  const handleShipSubmit = async () => {
    if (!shipTarget) return;
    const values = await shipForm.validateFields().catch(() => null);
    if (!values) return;
    try {
      const order = await adminApi.post<OrderAdmin>(`/admin/orders/${shipTarget.order_no}/ship`, values);
      updateDetail(order);
      message.success("发货成功");
      setShipTarget(null);
      loadOrders();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "发货失败");
    }
  };

  const openReasonModal = (order: OrderAdmin, type: ReasonActionType) => {
    reasonForm.resetFields();
    setReasonAction({ order, type });
  };

  const handleReasonSubmit = async () => {
    if (!reasonAction || paymentActionBusy) return;
    const values = await reasonForm.validateFields().catch(() => null);
    if (!values) return;

    const orderPath = `/admin/orders/${reasonAction.order.order_no}`;
    const payload = { reason: values.reason.trim() };
    setPaymentActionBusy(true);
    try {
      if (reasonAction.type === "cancel") {
        await adminApi.post(`${orderPath}/cancel`, payload);
        if (detailOrder?.order_no === reasonAction.order.order_no) {
          updateDetail({ ...detailOrder, status: "CANCELLED", cancel_reason: payload.reason });
        }
      } else {
        updateDetail(await adminApi.post<OrderAdmin>(`${orderPath}/${reasonAction.type}`, payload));
      }
      message.success(REASON_ACTIONS[reasonAction.type].success);
      setReasonAction(null);
      void loadOrders();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "操作失败");
    } finally {
      setPaymentActionBusy(false);
    }
  };

  const handleConfirmPaid = async () => {
    if (!confirmTarget || paymentActionBusy) return;
    setPaymentActionBusy(true);
    try {
      const order = await adminApi.post<OrderAdmin>(
        `/admin/orders/${confirmTarget.order_no}/confirm-paid`,
        { transaction_id: transactionId.trim() || undefined }
      );
      updateDetail(order);
      message.success("已确认到账，订单进入待发货");
      setConfirmTarget(null);
      void loadOrders();
    } catch (error) {
      message.error(error instanceof Error ? error.message : "确认到账失败");
    } finally {
      setPaymentActionBusy(false);
    }
  };

  const handleExportPending = async () => {
    try {
      await adminApi.downloadBlob(
        "/admin/orders/export/pending-ship",
        `待发货清单_${new Date().toISOString().slice(0, 10)}.xlsx`
      );
      message.success("导出成功");
    } catch (err) {
      message.error(err instanceof Error ? err.message : "导出失败");
    }
  };

  const handleImportFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await adminApi.upload<{ success: number; failed: number; errors: string[] }>(
        "/admin/orders/import/tracking",
        fd
      );
      modal.info({
        title: `批量导入完成：成功 ${res.success} 条，失败 ${res.failed} 条`,
        content: res.errors.length ? (
          <div className="max-h-48 overflow-y-auto text-xs text-rose-600">
            {res.errors.map((err, idx) => (
              <div key={idx}>{err}</div>
            ))}
          </div>
        ) : (
          "全部单号已更新为已发货"
        ),
      });
      loadOrders();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "导入失败");
    }
  };

  const isUnpaid = detailOrder?.status === "PENDING_PAY" || detailOrder?.status === "PAY_REVIEW";
  const isQrOrder = detailOrder?.pay_mode === "qrcode";
  const isAdmin = user.role === "admin";

  return (
    <div className="space-y-6">
      <Card>
        <div className="flex flex-wrap items-center gap-3">
          <Input
            placeholder="订单号"
            value={orderNoFilter}
            onChange={(e) => setOrderNoFilter(e.target.value)}
            style={{ width: 170 }}
            allowClear
          />
          <Input
            placeholder="手机号"
            value={phoneFilter}
            onChange={(e) => setPhoneFilter(e.target.value)}
            style={{ width: 130 }}
            allowClear
          />
          <Input
            placeholder="销售编码 saleId"
            value={saleIdFilter}
            onChange={(e) => setSaleIdFilter(e.target.value)}
            style={{ width: 130 }}
            allowClear
          />
          <Select
            aria-label="订单状态"
            value={statusFilter}
            onChange={(status) => {
              setStatusFilter(status);
              void loadOrders(1, {
                orderNo: orderNoFilter,
                status,
                phone: phoneFilter,
                saleId: saleIdFilter,
              });
            }}
            style={{ width: 120 }}
            options={[
              { value: "ALL", label: "全部状态" },
              ...(isAdmin
                ? [
                    { value: "PENDING_PAY", label: "待支付" },
                    { value: "PAY_REVIEW", label: "待核收" },
                  ]
                : []),
              { value: "PAID", label: "待发货" },
              { value: "SHIPPED", label: "已发货" },
              { value: "COMPLETED", label: "已完成" },
              ...(user.role === "admin"
                ? [
                    { value: "CANCELLED", label: "已取消" },
                    { value: "REFUNDED", label: "已退款" },
                  ]
                : []),
            ]}
          />
          <Button type="primary" onClick={() => loadOrders(1)}>
            查询
          </Button>
          <Button onClick={handleExportPending}>导出待发货 Excel</Button>
          <Button onClick={() => fileInputRef.current?.click()}>批量导入单号</Button>
          <input
            ref={fileInputRef}
            type="file"
            accept=".xlsx"
            className="hidden"
            onChange={handleImportFile}
          />
        </div>
      </Card>

      <Card className="hidden md:block">
        <Table
          rowKey="order_no"
          loading={loading}
          dataSource={orders}
          scroll={{ x: 960 }}
          pagination={{
            current: page,
            total,
            pageSize: 20,
            onChange: (p) => void loadOrders(p),
          }}
          columns={[
            {
              title: "订单号 / 时间",
              width: 195,
              render: (_, r) => (
                <div>
                  <div className="font-mono text-xs font-medium">{r.order_no}</div>
                  <div className="text-[11px] text-stone-400">{formatDateTime(r.created_at)}</div>
                </div>
              ),
            },
            {
              title: "状态",
              dataIndex: "status",
              width: 85,
              render: (s: string) => {
                const m = ORDER_STATUS_META[s] || { label: s, color: "default" };
                return <Tag color={m.color}>{m.label}</Tag>;
              },
            },
            {
              title: "收货信息",
              width: 220,
              render: (_, r) => (
                <div className="text-xs">
                  <div className="font-medium">
                    {r.receiver_name} · {r.receiver_phone}
                  </div>
                  <div className="text-stone-500">
                    {r.receiver_region} {r.receiver_address}
                  </div>
                </div>
              ),
            },
            {
              title: "购买明细",
              width: 220,
              render: (_, r) => {
                const regCnt = r.items.filter((i) => !i.is_gift).reduce((s, i) => s + i.quantity, 0);
                const giftCnt = r.items.filter((i) => i.is_gift).reduce((s, i) => s + i.quantity, 0);
                return (
                  <div className="space-y-0.5 text-xs">
                    <div className="font-medium text-stone-800">{r.items[0]?.package_title}</div>
                    <div className="text-stone-500">
                      正装 {regCnt} 件 + 赠品 {giftCnt} 件
                    </div>
                    {r.bonus_gift_note && <Tag color="gold">含限量加赠</Tag>}
                  </div>
                );
              },
            },
            {
              title: "订单金额 / 归属",
              width: 120,
              render: (_, r) => (
                <div className="text-xs">
                  <div className="font-bold text-rose-600">¥{fenToYuan(r.pay_amount)}</div>
                  {user.role === "admin" && r.total_settlement_amount !== undefined && (
                    <div className="text-[11px] text-stone-400">
                      结算 ¥{fenToYuan(r.total_settlement_amount)}
                    </div>
                  )}
                  {r.sale_id && <div className="text-[11px] text-emerald-700">{r.sale_id}</div>}
                </div>
              ),
            },
            {
              title: "物流",
              width: 150,
              render: (_, r) =>
                r.tracking_no ? (
                  <div className="text-xs">
                    <div>{r.express_company}</div>
                    <div className="font-mono text-stone-500">{r.tracking_no}</div>
                  </div>
                ) : (
                  <span className="text-xs text-stone-400">未发货</span>
                ),
            },
            {
              title: "操作",
              fixed: "right",
              width: 185,
              render: (_, r) => (
                <Space size={4} wrap>
                  {(r.status === "PAID" || r.status === "SHIPPED") && (
                    <Button type="primary" size="small" onClick={() => openShipModal(r)}>
                      {r.status === "PAID" ? "发货" : "改单号"}
                    </Button>
                  )}
                  {canCopyForWarehouse(r) && (
                    <Button
                      size="small"
                      className="row-secondary-action"
                      onClick={() => handleCopyForWarehouse(r)}
                    >
                      复制
                    </Button>
                  )}
                  <Button
                    size="small"
                    type="link"
                    className="row-secondary-action px-1 text-[#181818]"
                    onClick={() => void showDetail(r.order_no)}
                  >
                    详情
                  </Button>
                </Space>
              ),
            },
          ]}
        />
      </Card>

      <div className="md:hidden">
        <Spin spinning={loading}>
          {orders.length ? (
            <ul className="space-y-2">
              {orders.map((order) => {
                const status = ORDER_STATUS_META[order.status];
                return (
                  <li key={order.order_no}>
                    <button
                      type="button"
                      onClick={() => void showDetail(order.order_no)}
                      className="w-full rounded-xl bg-white p-4 text-left transition active:bg-stone-50"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span className="break-all font-mono text-xs font-medium">{order.order_no}</span>
                        <Tag color={status?.color} className="m-0 shrink-0">
                          {status?.label ?? order.status}
                        </Tag>
                      </div>
                      <div className="mt-2 flex items-center justify-between gap-2">
                        <span className="min-w-0 truncate text-sm">
                          {order.receiver_name} · {order.items[0]?.package_title}
                        </span>
                        <span className="shrink-0 font-semibold tabular-nums text-[#E02424]">
                          ¥{fenToYuan(order.pay_amount)}
                        </span>
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          ) : (
            <Empty className="py-8" description="暂无订单" />
          )}
        </Spin>
        {total > 20 && (
          <Pagination
            className="mt-4 flex justify-center"
            current={page}
            total={total}
            pageSize={20}
            simple
            onChange={(p) => void loadOrders(p)}
          />
        )}
      </div>

      {/* 发货弹窗 */}
      <Modal
        title={`填写发货信息 - ${shipTarget?.order_no || ""}`}
        open={!!shipTarget}
        onCancel={() => setShipTarget(null)}
        onOk={handleShipSubmit}
        okText="确认发货"
        zIndex={1100}
      >
        {shipTarget && (
          <div className="mb-3 rounded-lg bg-stone-50 p-3 text-xs text-stone-600">
            <div>
              收货人：{shipTarget.receiver_name} / {shipTarget.receiver_phone}
            </div>
            <div>
              地址：{shipTarget.receiver_region} {shipTarget.receiver_address}
            </div>
          </div>
        )}
        <Form form={shipForm} layout="vertical">
          <Form.Item
            name="express_company"
            label="快递公司（可选或自定义输入）"
            rules={[{ required: true, message: "请输入或选择快递公司" }]}
          >
            <AutoComplete
              options={EXPRESS_COMPANIES.map((v) => ({ value: v }))}
              placeholder="选择或输入快递公司"
            />
          </Form.Item>
          <Form.Item
            name="tracking_no"
            label="快递单号"
            rules={[{ required: true, message: "请输入快递单号" }]}
          >
            <Input placeholder="请粘贴或扫描输入快递单号" />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={reasonAction && REASON_ACTIONS[reasonAction.type].title}
        open={!!reasonAction}
        onCancel={() => {
          if (!paymentActionBusy) setReasonAction(null);
        }}
        onOk={handleReasonSubmit}
        confirmLoading={paymentActionBusy}
        okText={reasonAction?.type === "cancel" ? "确认取消订单" : "确认"}
        zIndex={1100}
      >
        <p className="mb-3 text-sm text-stone-600">
          {reasonAction?.type === "refund" &&
            (reasonAction.order.pay_mode === "qrcode"
              ? "请先通过原收款渠道完成退款，再在这里标记并回补库存。"
              : "请先在微信商户平台完成原路退款，再在这里标记并回补库存。")}
          {reasonAction?.type === "cancel" && "取消后将关闭订单并释放预扣库存。"}
          {reasonAction?.type === "reject-paid" && "订单将回到待支付。客户可看到原因并重新提交。"}
        </p>
        <Form form={reasonForm} layout="vertical">
          <Form.Item
            name="reason"
            label={reasonAction?.type === "reject-paid" ? "驳回原因" : "原因说明"}
            rules={[{ required: true, whitespace: true, message: "请填写原因" }]}
          >
            <Input.TextArea rows={3} maxLength={255} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title="确认已到账"
        open={!!confirmTarget}
        onCancel={() => {
          if (!paymentActionBusy) setConfirmTarget(null);
        }}
        onOk={handleConfirmPaid}
        okText="确认到账"
        confirmLoading={paymentActionBusy}
        zIndex={1100}
      >
        {confirmTarget && (
          <>
            <p className="mb-4 text-sm leading-6 text-stone-600">
              请核对收款账户已到账 <strong>¥{fenToYuan(confirmTarget.pay_amount)}</strong>，
              手机尾号 <strong>{confirmTarget.receiver_phone.slice(-4)}</strong>。
              确认后，订单进入待发货并通知仓库。
            </p>
            <label htmlFor="payment-transaction-id" className="mb-2 block font-medium">
              收款流水号（选填）
            </label>
            <Input
              id="payment-transaction-id"
              value={transactionId}
              onChange={(event) => setTransactionId(event.target.value)}
              maxLength={128}
            />
          </>
        )}
      </Modal>

      {/* 订单详情抽屉 */}
      <Drawer
        title={<span className="break-all">订单详情 {detailOrder?.order_no}</span>}
        width="min(480px, 100vw)"
        open={!!detailOrder || detailLoading}
        onClose={closeDetail}
        footer={detailOrder && (
          <div className="flex flex-wrap gap-2 [&_button]:min-h-[44px] md:[&_button]:min-h-0">
            {isAdmin && isUnpaid && isQrOrder && (
              <Button
                type="primary"
                onClick={() => {
                  setTransactionId("");
                  setConfirmTarget(detailOrder);
                }}
              >
                确认已到账
              </Button>
            )}
            {isAdmin && detailOrder.status === "PAY_REVIEW" && (
              <Button autoInsertSpace={false} onClick={() => openReasonModal(detailOrder, "reject-paid")}>
                驳回
              </Button>
            )}
            {isAdmin && isUnpaid && (
              <Button danger onClick={() => openReasonModal(detailOrder, "cancel")}>取消订单</Button>
            )}
            {(detailOrder.status === "PAID" || detailOrder.status === "SHIPPED") && (
              <>
                <Button type="primary" onClick={() => openShipModal(detailOrder)}>
                  {detailOrder.status === "PAID" ? "发货" : "改单号"}
                </Button>
                <Button onClick={() => handleCopyForWarehouse(detailOrder)}>复制发货信息</Button>
                {isAdmin && (
                  <Button danger onClick={() => openReasonModal(detailOrder, "refund")}>
                    标记已退款
                  </Button>
                )}
              </>
            )}
          </div>
        )}
      >
        {detailLoading && <Spin className="block p-12" />}
        {detailOrder && (
          <div className="space-y-4">
            {isAdmin && isQrOrder && (
              <section className="space-y-4 rounded-[14px] border border-stone-200 bg-stone-50 p-4">
                <div className="flex flex-wrap items-end justify-between gap-3">
                  <div>
                    <div className="text-sm text-stone-600">{isUnpaid ? "应付金额" : "实付金额"}</div>
                    <div className="mt-1 text-[28px] font-bold leading-none tabular-nums text-[#E02424]">
                      ¥{fenToYuan(detailOrder.pay_amount)}
                    </div>
                  </div>
                  <div>
                    <div className="text-sm text-stone-600">手机尾号</div>
                    <div className="mt-1 text-lg font-semibold leading-none tabular-nums">
                      {detailOrder.receiver_phone.slice(-4)}
                    </div>
                  </div>
                </div>
                {(detailOrder.pay_channel || detailOrder.pay_claimed_at) && (
                  <div className="flex flex-wrap gap-x-3 gap-y-1 border-t border-stone-200 pt-3 text-sm text-stone-600">
                    {detailOrder.pay_channel && <span>{PAY_CHANNEL_LABELS[detailOrder.pay_channel]}</span>}
                    {detailOrder.pay_claimed_at && (
                      <span>声明于 {formatDateTime(detailOrder.pay_claimed_at)}</span>
                    )}
                  </div>
                )}
                {detailOrder.pay_proof_url ? (
                  <div>
                    <button
                      type="button"
                      className="rounded-lg border border-stone-200 bg-white p-1"
                      onClick={() => setProofPreview(true)}
                      aria-label="放大付款截图"
                    >
                      <Image
                        width={96}
                        height={72}
                        className="object-contain"
                        src={detailOrder.pay_proof_url}
                        alt="付款截图"
                        preview={{ visible: proofPreview, onVisibleChange: setProofPreview }}
                      />
                    </button>
                  </div>
                ) : (
                  <div className="text-sm text-stone-600">未上传付款截图</div>
                )}
                {detailOrder.pay_review_note && (
                  <div className="break-words text-sm text-[#A41C1C]">
                    驳回原因 {detailOrder.pay_review_note}
                  </div>
                )}
              </section>
            )}
            <Descriptions column={1} bordered size="small">
              <Descriptions.Item label="状态">
                <Tag color={ORDER_STATUS_META[detailOrder.status]?.color}>
                  {ORDER_STATUS_META[detailOrder.status]?.label || detailOrder.status}
                </Tag>
              </Descriptions.Item>
              {!(isAdmin && isQrOrder) && (
                <Descriptions.Item label={isUnpaid ? "应付金额" : "实付金额"}>
                  ¥{fenToYuan(detailOrder.pay_amount)}
                </Descriptions.Item>
              )}
              {user.role === "admin" && detailOrder.total_settlement_amount !== undefined && (
                <Descriptions.Item label="内部供货结算总额">
                  ¥{fenToYuan(detailOrder.total_settlement_amount)}
                </Descriptions.Item>
              )}
              <Descriptions.Item label="销售归属">
                {detailOrder.sale_id || "-"} / 活动：{detailOrder.live_id || "-"}
              </Descriptions.Item>
              <Descriptions.Item label={isQrOrder ? "收款流水号" : "微信流水号"}>
                <span className="break-all">{detailOrder.transaction_id || "-"}</span>
              </Descriptions.Item>
              <Descriptions.Item label="收货人">
                {detailOrder.receiver_name} ({detailOrder.receiver_phone})
              </Descriptions.Item>
              <Descriptions.Item label="收货地址">
                {detailOrder.receiver_region} {detailOrder.receiver_address}
              </Descriptions.Item>
              <Descriptions.Item label="买家备注">{detailOrder.remark || "无"}</Descriptions.Item>
              <Descriptions.Item label="物流信息">
                {detailOrder.tracking_no
                  ? `${detailOrder.express_company} ${detailOrder.tracking_no}`
                  : "未发货"}
              </Descriptions.Item>
              {detailOrder.cancel_reason && (
                <Descriptions.Item label="取消原因">{detailOrder.cancel_reason}</Descriptions.Item>
              )}
              {detailOrder.refund_reason && (
                <Descriptions.Item label="退款原因">{detailOrder.refund_reason}</Descriptions.Item>
              )}
            </Descriptions>

            {detailOrder.bonus_gift_note && (
              <div className="rounded-lg border border-amber-300 bg-amber-50 p-2.5 text-xs font-medium text-amber-900">
                🎁 {detailOrder.bonus_gift_note}
              </div>
            )}

            <Card size="small" title="【正装区】原价实收明细">
              {detailOrder.items
                .filter((i) => !i.is_gift)
                .map((item) => (
                  <div
                    key={item.id}
                    className="flex justify-between border-b border-stone-100 py-1.5 text-xs last:border-0"
                  >
                    <div>
                      <div className="font-medium">
                        {item.product_name}（{item.product_spec}）
                      </div>
                    </div>
                    <div className="text-right">
                      <div>× {item.quantity}</div>
                      {user.role === "admin" && item.unit_settlement_price !== undefined && (
                        <div className="text-stone-400">
                          原价 ¥{fenToYuan(item.unit_settlement_price)}
                        </div>
                      )}
                    </div>
                  </div>
                ))}
            </Card>

            <Card size="small" title="【赠品区】¥0 赠送明细">
              {detailOrder.items
                .filter((i) => i.is_gift)
                .map((item) => (
                  <div
                    key={item.id}
                    className="flex justify-between border-b border-stone-100 py-1.5 text-xs last:border-0"
                  >
                    <div>
                      <span className="font-medium text-amber-900">
                        {item.product_name}（{item.product_spec}）
                      </span>
                      {item.gift_note && <Tag color="gold" className="ml-1">{item.gift_note}</Tag>}
                    </div>
                    <div className="text-right font-medium text-amber-700">× {item.quantity}（¥0）</div>
                  </div>
                ))}
            </Card>
          </div>
        )}
      </Drawer>
    </div>
  );
}
