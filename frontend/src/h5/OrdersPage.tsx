import React, { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ChevronLeft, Copy, Truck } from "reicon-react";
import { H5Api } from "../shared/api";
import { ReIcon } from "../shared/Icon";
import { ORDER_STATUS_META, fenToYuan, formatDateTime } from "../shared/format";
import { CheckoutConfig, H5Session, checkoutRoute, getCheckoutConfig, getOrderSessions } from "./checkout";
import MockPayModal from "./MockPayModal";
import QrPayModal, { QrOrder } from "./QrPayModal";
import { PayParams, invokeWechatJsapiPay } from "./wechatPay";

interface OrderItem {
  package_id: number;
  package_title: string;
  package_quantity: number;
  product_name: string;
  product_spec: string;
  quantity: number;
  is_gift?: boolean;
  gift_note?: string;
}

interface OrderData extends QrOrder {
  receiver_name: string;
  receiver_region: string;
  receiver_address: string;
  bonus_gift_note?: string;
  express_company?: string;
  tracking_no?: string;
  created_at: string;
  pay_mode?: CheckoutConfig["pay_mode"] | null;
  pay_review_note?: string | null;
  pay_claimed_at?: string | null;
  items: OrderItem[];
}

interface OrderEntry {
  order: OrderData;
  api: H5Api;
}

const TABS = [
  { key: "ALL", label: "全部" },
  { key: "PENDING_PAY", label: "待支付" },
  { key: "PAID", label: "待发货" },
  { key: "SHIPPED", label: "已发货" },
  { key: "CLOSED", label: "已关闭" },
];

function formatCleanYuan(fen: number): string {
  return fen % 100 === 0 ? String(fen / 100) : fenToYuan(fen);
}

export default function OrdersPage() {
  const [searchParams] = useSearchParams();
  const [activeTab, setActiveTab] = useState("ALL");
  const [orders, setOrders] = useState<OrderEntry[]>([]);
  const [config, setConfig] = useState<CheckoutConfig | null>(null);
  const [sessions, setSessions] = useState<H5Session[]>([]);
  const [loading, setLoading] = useState(true);
  const [reloadCount, setReloadCount] = useState(0);
  const [payingOrderNo, setPayingOrderNo] = useState("");
  const [toast, setToast] = useState("");
  const [qrPayInfo, setQrPayInfo] = useState<OrderEntry | null>(null);
  const [mockPayInfo, setMockPayInfo] = useState<{ orderNo: string; amountFen: number } | null>(null);

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(""), 2400);
  };

  const reloadOrders = () => setReloadCount((value) => value + 1);

  useEffect(() => {
    if (searchParams.get("paid") === "1") {
      showToast("支付成功");
    } else if (searchParams.get("claimed") === "1") {
      showToast("已提交付款，等待财务核对");
      const url = new URL(window.location.href);
      url.searchParams.delete("claimed");
      window.history.replaceState(window.history.state, "", url);
    }
  }, [searchParams]);

  useEffect(() => {
    let active = true;
    const init = async () => {
      try {
        const checkoutConfig = await getCheckoutConfig();
        if (!active) return;
        const currentSessions = await getOrderSessions(checkoutConfig, searchParams);
        if (!active) return;
        setConfig(checkoutConfig);
        setSessions(currentSessions);
      } catch (err) {
        if (active) {
          setLoading(false);
          showToast(err instanceof Error ? err.message : "加载失败");
        }
      }
    };
    init();
    return () => { active = false; };
  }, [searchParams]);

  useEffect(() => {
    if (!sessions.length) return;
    let active = true;
    setLoading(true);
    const load = async () => {
      try {
        const lists = await Promise.all(sessions.map(async ({ api }) => {
          const list = await api.get<OrderData[]>(`/h5/orders?status=${activeTab}`);
          return list.map((order) => ({ order, api }));
        }));
        if (active) {
          setOrders(lists.flat().sort((a, b) => b.order.created_at.localeCompare(a.order.created_at)));
        }
      } catch (err) {
        if (active) showToast(err instanceof Error ? err.message : "加载失败");
      } finally {
        if (active) setLoading(false);
      }
    };
    load();
    return () => { active = false; };
  }, [activeTab, reloadCount, sessions]);

  const handleContinuePay = async ({ order, api }: OrderEntry) => {
    if (payingOrderNo) return;
    setPayingOrderNo(order.order_no);
    try {
      const resp = await api.post<{ pay_params: PayParams }>(
        `/h5/orders/${order.order_no}/continue-pay`
      );
      if (resp.pay_params.qrcode) {
        setQrPayInfo({ order, api });
      } else if (resp.pay_params.mock) {
        setMockPayInfo({ orderNo: order.order_no, amountFen: order.pay_amount });
      } else {
        const res = await invokeWechatJsapiPay(resp.pay_params);
        if (res === "ok") {
          await api.post(`/orders/${order.order_no}/sync-pay-status`).catch(() => null);
          showToast("支付成功");
          reloadOrders();
        }
      }
    } catch (err) {
      showToast(err instanceof Error ? err.message : "发起支付失败");
    } finally {
      setPayingOrderNo("");
    }
  };

  const handleCancel = async ({ order, api }: OrderEntry) => {
    if (!window.confirm("确定取消该订单？")) return;
    try {
      await api.post(`/h5/orders/${order.order_no}/cancel`);
      showToast("已取消");
      reloadOrders();
    } catch (err) {
      showToast(err instanceof Error ? err.message : "取消失败");
    }
  };

  const handleCopy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      showToast("已复制单号");
    } catch {
      showToast(text);
    }
  };

  return (
    <div className="mx-auto min-h-screen max-w-md bg-[#F5F5F7] pb-12">
      {toast && (
        <div className="fixed left-1/2 top-4 z-50 -translate-x-1/2 rounded-[40px] bg-[#181818] px-5 py-2 text-[14px] font-medium text-white">
          {toast}
        </div>
      )}

      <header className="sticky top-0 z-20 bg-[#F5F5F7]/95 px-4 pb-3 pt-4 backdrop-blur">
        <div className="flex items-center justify-between">
          <Link
            to={checkoutRoute("/customer-buy", searchParams)}
            className="inline-flex items-center gap-0.5 text-[14px] font-medium text-[#181818]"
          >
            <ReIcon icon={ChevronLeft} color="#181818" />
            <span>返回</span>
          </Link>
          <h1 className="text-[18px] font-semibold text-[#181818]">历史订单</h1>
          <div className="w-12" />
        </div>

        <nav className="mt-4 grid grid-cols-5 gap-1 rounded-[16px] bg-white p-1">
          {TABS.map((tab) => (
            <button
              key={tab.key}
              type="button"
              onClick={() => setActiveTab(tab.key)}
              className={`h-9 rounded-[12px] text-[13px] transition ${
                activeTab === tab.key
                  ? "bg-[#181818] font-semibold text-white"
                  : "font-normal text-[#6A6A6A]"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </nav>
      </header>

      <main className="space-y-4 px-4 pt-2">
        {loading ? (
          <div className="rounded-[20px] bg-white p-10 text-center text-[14px] text-[#6A6A6A]">
            加载中...
          </div>
        ) : orders.length === 0 ? (
          <div className="rounded-[20px] bg-white p-12 text-center">
            <p className="text-[14px] text-[#6A6A6A]">暂无订单</p>
            <Link
              to={checkoutRoute("/customer-buy", searchParams)}
              className="mt-6 inline-flex h-11 items-center rounded-[40px] bg-[#181818] px-8 text-[14px] font-medium text-white"
            >
              去选购
            </Link>
          </div>
        ) : (
          orders.map((entry) => {
            const { order } = entry;
            const meta = ORDER_STATUS_META[order.status] || { label: order.status };
            const pkgMap = new Map<string, number>();
            order.items.forEach((i) => pkgMap.set(i.package_title, i.package_quantity));
            const regCount = order.items.filter((i) => !i.is_gift).reduce((s, i) => s + i.quantity, 0);
            const giftCount = order.items.filter((i) => i.is_gift).reduce((s, i) => s + i.quantity, 0);

            return (
              <article key={order.order_no} className="rounded-[20px] bg-white p-6">
                <div className="flex items-center justify-between">
                  <span className="text-[14px] text-[#6A6A6A]">{order.order_no}</span>
                  <span
                    className={`text-[14px] font-semibold ${
                      ["PAID", "PENDING_PAY", "PAY_REVIEW"].includes(order.status)
                        ? "text-[#E02424]"
                        : "text-[#181818]"
                    }`}
                  >
                    {meta.label}
                  </span>
                </div>

                {order.status === "PAY_REVIEW" && (
                  <p className="mt-4 rounded-[12px] bg-[#F5F5F7] px-3 py-2 text-[14px] text-[#6A6A6A]">
                    已提交付款，等待财务核对
                  </p>
                )}

                {order.status === "PENDING_PAY" && order.pay_review_note && (
                  <p className="mt-4 break-words rounded-[12px] bg-[#F5F5F7] px-3 py-2 text-[14px] text-[#181818]">
                    <strong className="font-semibold text-[#E02424]">付款核收未通过</strong>
                    <span className="mt-1 block">{order.pay_review_note}</span>
                  </p>
                )}

                <div className="mt-4 space-y-2">
                  {Array.from(pkgMap.entries()).map(([title, qty]) => (
                    <div key={title} className="flex items-baseline justify-between gap-4">
                      <span className="text-[16px] font-semibold text-[#181818]">{title}</span>
                      <span className="shrink-0 text-[14px] text-[#6A6A6A]">× {qty}</span>
                    </div>
                  ))}
                  <div className="text-[14px] text-[#6A6A6A]">
                    正装 {regCount} 件 · 赠 {giftCount} 件
                    {order.bonus_gift_note ? " · 含软木杯垫" : ""}
                  </div>
                  <div className="text-[14px] text-[#6A6A6A]">
                    {order.receiver_name} {order.receiver_phone} · {order.receiver_region}
                    {order.receiver_address}
                  </div>
                </div>

                {order.tracking_no && (
                  <div className="mt-4 flex items-center justify-between">
                    <div className="flex items-center gap-2 text-[14px] text-[#181818]">
                      <ReIcon icon={Truck} color="#181818" />
                      <span>
                        {order.express_company} {order.tracking_no}
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleCopy(order.tracking_no!)}
                      className="inline-flex items-center gap-1 rounded-[8px] px-2 py-1 text-[14px] text-[#6A6A6A] hover:bg-[#F5F5F7]"
                    >
                      <ReIcon icon={Copy} color="#6A6A6A" />
                      <span>复制</span>
                    </button>
                  </div>
                )}

                <div className="mt-6 flex items-center justify-between">
                  <div>
                    <div className="text-[12px] text-[#6A6A6A]">{formatDateTime(order.created_at)}</div>
                    <div className="mt-1 flex items-baseline text-[#E02424]">
                      <span className="text-[14px] font-semibold">¥</span>
                      <span className="ml-0.5 text-[20px] font-bold">
                        {formatCleanYuan(order.pay_amount)}
                      </span>
                    </div>
                  </div>

                  {order.status === "PENDING_PAY" && (
                    <div className="flex items-center gap-3">
                      <button
                        type="button"
                        onClick={() => handleCancel(entry)}
                        className="h-9 rounded-[40px] bg-[#F5F5F7] px-4 text-[14px] font-medium text-[#6A6A6A]"
                      >
                        取消
                      </button>
                      <button
                        type="button"
                        onClick={() => handleContinuePay(entry)}
                        disabled={!!payingOrderNo}
                        className="h-9 rounded-[40px] bg-[#E02424] px-5 text-[14px] font-semibold text-white"
                      >
                        {order.pay_mode === "qrcode" ? "重新付款" : "支付"}
                      </button>
                    </div>
                  )}

                  {order.status === "PAY_REVIEW" && config && (
                    <button
                      type="button"
                      onClick={() => setQrPayInfo(entry)}
                      className="h-9 rounded-[40px] bg-[#F5F5F7] px-4 text-[14px] font-medium text-[#181818]"
                    >
                      补传截图
                    </button>
                  )}
                </div>
              </article>
            );
          })
        )}
      </main>

      {qrPayInfo && config && (
        <QrPayModal
          key={qrPayInfo.order.order_no}
          api={qrPayInfo.api}
          config={config}
          order={qrPayInfo.order}
          onClose={() => setQrPayInfo(null)}
          onSuccess={() => {
            showToast(qrPayInfo.order.status === "PAY_REVIEW" ? "付款截图已提交" : "已提交付款，等待财务核对");
            setQrPayInfo(null);
            reloadOrders();
          }}
        />
      )}

      <MockPayModal
        open={!!mockPayInfo}
        orderNo={mockPayInfo?.orderNo || ""}
        amountFen={mockPayInfo?.amountFen || 0}
        onClose={() => setMockPayInfo(null)}
        onSuccess={() => {
          setMockPayInfo(null);
          showToast("支付成功");
          reloadOrders();
        }}
      />
    </div>
  );
}
