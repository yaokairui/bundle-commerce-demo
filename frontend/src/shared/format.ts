export function fenToYuan(fen: number | undefined | null): string {
  if (fen === undefined || fen === null) return "0.00";
  return (fen / 100).toFixed(2);
}

export function yuanToFen(yuan: number | string): number {
  const num = typeof yuan === "string" ? parseFloat(yuan) : yuan;
  if (Number.isNaN(num)) return 0;
  return Math.round(num * 100);
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "-";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("zh-CN", { hour12: false });
}

export const ORDER_STATUS_META: Record<string, { label: string; color: string; badgeClass: string }> = {
  PENDING_PAY: { label: "待支付", color: "orange", badgeClass: "bg-amber-100 text-amber-800" },
  PAY_REVIEW: { label: "待核收", color: "volcano", badgeClass: "bg-rose-100 text-rose-700" },
  PAID: { label: "待发货", color: "red", badgeClass: "bg-rose-100 text-rose-700" },
  SHIPPED: { label: "已发货", color: "blue", badgeClass: "bg-sky-100 text-sky-700" },
  COMPLETED: { label: "已完成", color: "green", badgeClass: "bg-emerald-100 text-emerald-700" },
  CANCELLED: { label: "已取消", color: "default", badgeClass: "bg-stone-200 text-stone-600" },
  REFUNDED: { label: "已退款", color: "purple", badgeClass: "bg-purple-100 text-purple-700" },
};

export const EXPRESS_COMPANIES = [
  "顺丰速运",
  "中通快递",
  "圆通速递",
  "韵达快递",
  "申通快递",
  "极兔速递",
  "EMS",
  "京东物流",
];

export const SCENE_META: Record<
  string,
  { short: string; label: string; color: string }
> = {
  PRIVATE_FAMILY: {
    short: "居家选物",
    label: "居家选物 / 社区拼单",
    color: "green",
  },
  WELLNESS_STORE: {
    short: "线下门店",
    label: "家居陈列 / 零售门店",
    color: "blue",
  },
  WHOLESALE: {
    short: "经销批发",
    label: "经销商 / 二级批发商",
    color: "gold",
  },
};
