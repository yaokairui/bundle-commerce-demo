import React, { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  CartShopping,
  ChevronRight,
  Edit,
  Location,
  Minus,
  Plus,
  User,
  X,
} from "reicon-react";
import {
  LIVE_ID_KEY,
  SALE_ID_KEY,
  h5Api,
} from "../shared/api";
import { PHONE_PATTERN, PROVINCES, parseSmartAddress } from "../shared/addressParser";
import { ReIcon } from "../shared/Icon";
import { SCENE_META, fenToYuan } from "../shared/format";
import { CheckoutConfig, H5Session, checkoutRoute, getCheckoutConfig, getH5Session } from "./checkout";
import MockPayModal from "./MockPayModal";
import QrPayModal, { QrOrder } from "./QrPayModal";
import { PayParams, invokeWechatJsapiPay } from "./wechatPay";

interface PackageItem {
  product_id: number;
  sku_code: string;
  product_name: string;
  product_spec: string;
  quantity: number;
  unit_price: number;
  is_gift: boolean;
  gift_note?: string;
  image_url?: string;
}

interface PackageData {
  id: number;
  scene: string;
  title: string;
  subtitle?: string;
  cover_image?: string;
  detail_html?: string;
  original_price: number;
  sale_price: number;
  gift_value: number;
  max_sales_limit?: number | null;
  remaining_seats?: number | null;
  available_stock: number;
  regular_count: number;
  gift_count: number;
  items: PackageItem[];
}

const SCENE_ORDER = ["PRIVATE_FAMILY", "WELLNESS_STORE", "WHOLESALE"] as const;
const TIER_NAMES = ["套餐一", "套餐二", "套餐三", "套餐四", "套餐五", "套餐六"];

function formatCleanYuan(fen: number): string {
  return fen % 100 === 0 ? String(fen / 100) : fenToYuan(fen);
}

export default function CustomerBuyPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();

  const urlScene = searchParams.get("scene");
  const initialScene =
    urlScene && SCENE_ORDER.includes(urlScene as (typeof SCENE_ORDER)[number])
      ? urlScene
      : "PRIVATE_FAMILY";

  const [activeScene, setActiveScene] = useState<string>(initialScene);
  const [authReady, setAuthReady] = useState(false);
  const [config, setConfig] = useState<CheckoutConfig | null>(null);
  const [session, setSession] = useState<H5Session | null>(null);
  const [packages, setPackages] = useState<PackageData[]>([]);
  const [quantities, setQuantities] = useState<Record<number, number>>({});

  // 弹窗状态
  const [detailPkg, setDetailPkg] = useState<PackageData | null>(null);
  const [cartOpen, setCartOpen] = useState(false);
  const [addressOpen, setAddressOpen] = useState(false);
  const [bannerUrl, setBannerUrl] = useState("");

  // 收货信息
  const [smartText, setSmartText] = useState("");
  const [showSmartInput, setShowSmartInput] = useState(false);
  const [receiverName, setReceiverName] = useState("");
  const [receiverPhone, setReceiverPhone] = useState("");
  const [province, setProvince] = useState("浙江省");
  const [city, setCity] = useState("杭州市");
  const [district, setDistrict] = useState("");
  const [receiverAddress, setReceiverAddress] = useState("");
  const [remark, setRemark] = useState("");

  // 下单状态
  const [submitting, setSubmitting] = useState(false);
  const [toast, setToast] = useState("");
  const [qrOrder, setQrOrder] = useState<QrOrder | null>(null);
  const [mockPayInfo, setMockPayInfo] = useState<{
    orderNo: string;
    amountFen: number;
    description: string;
  } | null>(null);

  useEffect(() => {
    let active = true;

    const init = async () => {
      try {
        const live = searchParams.get("liveId") || localStorage.getItem(LIVE_ID_KEY) || "";
        const [checkoutConfig, pkgResp] = await Promise.all([
          getCheckoutConfig(),
          h5Api.get<{ campaign?: { title?: string; banner_url?: string }; packages: PackageData[] }>(
            `/h5/packages${live ? `?liveId=${encodeURIComponent(live)}` : ""}`,
          ),
        ]);
        if (!active) return;
        const current = await getH5Session(checkoutConfig, "/customer-buy", searchParams);
        if (!active || !current) return;

        setConfig(checkoutConfig);
        setSession(current);
        setPackages(pkgResp.packages);
        setBannerUrl(pkgResp.campaign?.banner_url || "");

        const { profile } = current;
        if (profile.last_receiver_name) setReceiverName(profile.last_receiver_name);
        if (profile.last_receiver_phone) setReceiverPhone(profile.last_receiver_phone);
        if (profile.last_receiver_address) setReceiverAddress(profile.last_receiver_address);
        if (profile.last_receiver_region) {
          const parts = profile.last_receiver_region.split(/\s+/);
          if (parts[0] && PROVINCES[parts[0]]) {
            setProvince(parts[0]);
            setCity(parts[1] || PROVINCES[parts[0]][0] || "");
            setDistrict(parts[2] || "");
          }
        }
      } catch (err) {
        if (active) setToast(err instanceof Error ? err.message : "加载失败");
      } finally {
        if (active) setAuthReady(true);
      }
    };

    init();
    return () => { active = false; };
  }, [searchParams]);

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast(""), 2600);
  };

  const scenePackages = useMemo(
    () => packages.filter((p) => p.scene === activeScene),
    [packages, activeScene]
  );

  const handleSwitchScene = (nextScene: string) => {
    setActiveScene(nextScene);
    setQuantities({});
  };

  const updateQty = (pkg: PackageData, delta: number) => {
    setQuantities((prev) => {
      const curr = prev[pkg.id] || 0;
      const next = Math.max(0, Math.min(pkg.available_stock, curr + delta));
      const copy = { ...prev };
      if (next === 0) delete copy[pkg.id];
      else copy[pkg.id] = next;
      return copy;
    });
  };

  const selectedEntries = useMemo(() => {
    return packages
      .filter((p) => (quantities[p.id] || 0) > 0)
      .map((p) => ({ pkg: p, qty: quantities[p.id] }));
  }, [packages, quantities]);

  const totalFen = useMemo(
    () => selectedEntries.reduce((sum, { pkg, qty }) => sum + pkg.sale_price * qty, 0),
    [selectedEntries]
  );

  const totalSets = useMemo(
    () => selectedEntries.reduce((sum, { qty }) => sum + qty, 0),
    [selectedEntries]
  );

  const fullAddress = useMemo(() => {
    const region = [province, city, district.trim()].filter(Boolean).join("");
    return receiverAddress.trim() ? `${region}${receiverAddress.trim()}` : "";
  }, [province, city, district, receiverAddress]);

  const hasAddress = Boolean(receiverName.trim() && receiverPhone.trim() && receiverAddress.trim());

  const handleSmartParse = () => {
    const parsed = parseSmartAddress(smartText);
    if (parsed.name) setReceiverName(parsed.name);
    if (parsed.phone) setReceiverPhone(parsed.phone);
    if (parsed.region) {
      const parts = parsed.region.split(/\s+/);
      if (parts[0] && PROVINCES[parts[0]]) {
        setProvince(parts[0]);
        setCity(parts[1] || PROVINCES[parts[0]][0] || "");
        setDistrict(parts[2] || "");
      }
    }
    if (parsed.detail) setReceiverAddress(parsed.detail);
    setShowSmartInput(false);
    setSmartText("");
    showToast("已填充地址");
  };

  const handleSaveAddress = () => {
    if (!receiverName.trim()) {
      showToast("请填写收货人");
      return;
    }
    const cleanPhone = receiverPhone.replace(/[\s-]/g, "");
    if (!PHONE_PATTERN.test(cleanPhone)) {
      showToast("请填写正确的 11 位手机号");
      return;
    }
    if (!receiverAddress.trim()) {
      showToast("请填写详细地址");
      return;
    }
    setReceiverPhone(cleanPhone);
    setAddressOpen(false);
  };

  const handlePayClick = async () => {
    if (!session) return;
    if (selectedEntries.length === 0) {
      showToast("请先选择套餐");
      return;
    }
    if (!hasAddress) {
      setAddressOpen(true);
      return;
    }

    const cleanPhone = receiverPhone.replace(/[\s-]/g, "");
    if (!PHONE_PATTERN.test(cleanPhone)) {
      setAddressOpen(true);
      showToast("请核对手机号");
      return;
    }

    const regionStr = [province, city, district.trim()].filter(Boolean).join(" ");
    setSubmitting(true);
    try {
      const resp = await session.api.post<{
        order: QrOrder;
        pay_params: PayParams;
      }>("/h5/orders", {
        items: selectedEntries.map(({ pkg, qty }) => ({ package_id: pkg.id, quantity: qty })),
        receiver_name: receiverName.trim(),
        receiver_phone: cleanPhone,
        receiver_region: regionStr,
        receiver_address: receiverAddress.trim(),
        remark: remark.trim() || undefined,
        sale_id: localStorage.getItem(SALE_ID_KEY) || undefined,
        live_id: localStorage.getItem(LIVE_ID_KEY) || undefined,
      });

      const { order, pay_params } = resp;
      if (pay_params.qrcode) {
        setQrOrder(order);
      } else if (pay_params.mock) {
        setMockPayInfo({
          orderNo: order.order_no,
          amountFen: order.pay_amount,
          description: pay_params.description || "方寸集物套餐",
        });
      } else {
        const payResult = await invokeWechatJsapiPay(pay_params);
        if (payResult === "ok") {
          await session.api.post(`/orders/${order.order_no}/sync-pay-status`).catch(() => null);
          navigate(checkoutRoute("/orders", searchParams, "paid"));
        } else {
          navigate(checkoutRoute("/orders", searchParams));
        }
      }
    } catch (err) {
      showToast(err instanceof Error ? err.message : "下单失败");
    } finally {
      setSubmitting(false);
    }
  };

  const cities = PROVINCES[province] || [];
  const openid = session?.profile.openid;
  const wechatLabel = openid
    ? openid.startsWith("mock_")
      ? "微信体验用户"
      : `微信用户 ${openid.slice(-6)}`
    : "微信用户";

  return (
    <div className="mx-auto min-h-screen max-w-md bg-[#F5F5F7] pb-28">
      {/* 轻提示 */}
      {toast && (
        <div className="fixed left-1/2 top-4 z-50 -translate-x-1/2 rounded-[40px] bg-[#181818] px-5 py-2 text-[14px] font-medium text-white">
          {toast}
        </div>
      )}

      {/* 顶部头图（优先使用后台上传的活动海报，未配置时回退默认图） */}
      <header className="relative h-[220px] w-full overflow-hidden rounded-b-[24px] bg-[#EAEAEF]">
        <img
          src={bannerUrl || "/hero-banner.svg"}
          alt="方寸集物套餐"
          className="h-full w-full object-cover"
        />
        <Link
          to={checkoutRoute("/orders", searchParams)}
          className="absolute right-4 top-4 inline-flex items-center gap-0.5 rounded-[40px] bg-white/85 py-1.5 pl-4 pr-2.5 text-[14px] font-medium text-[#181818] backdrop-blur-sm"
        >
          <span>历史订单</span>
          <ReIcon icon={ChevronRight} color="#181818" />
        </Link>
      </header>

      <main className="space-y-4 px-4 pt-5">
        {/* 极简三场景切换（无边框、无副标题、纯中性色） */}
        <nav className="grid grid-cols-3 gap-2 rounded-[16px] bg-white p-1.5">
          {SCENE_ORDER.map((sc) => {
            const active = activeScene === sc;
            return (
              <button
                key={sc}
                type="button"
                onClick={() => handleSwitchScene(sc)}
                className={`h-10 rounded-[12px] text-[14px] transition ${
                  active
                    ? "bg-[#181818] font-semibold text-white"
                    : "font-normal text-[#6A6A6A] hover:text-[#181818]"
                }`}
              >
                {SCENE_META[sc].short}
              </button>
            );
          })}
        </nav>

        {/* 套餐列表（完全对标参考图：纯白大留白圆角卡片，左图右文，零嵌套卡片） */}
        <section className="space-y-4">
          {!authReady ? (
            <div className="rounded-[20px] bg-white p-8 text-center text-[14px] text-[#6A6A6A]">
              加载中...
            </div>
          ) : (
            scenePackages.map((pkg, idx) => {
              const qty = quantities[pkg.id] || 0;
              const soldOut = pkg.available_stock <= 0;
              const tierPrefix = TIER_NAMES[idx] || `套餐${idx + 1}`;
              const displayTitle = `${tierPrefix}：满 ¥${formatCleanYuan(pkg.sale_price)} 买赠装`;
              const specLine = pkg.max_sales_limit
                ? `正装 ${pkg.regular_count} 件 · 赠 ${pkg.gift_count} 件 · 剩 ${pkg.remaining_seats ?? 0} 席`
                : `正装 ${pkg.regular_count} 件 · 赠 ${pkg.gift_count} 件 · 共 ${
                    pkg.regular_count + pkg.gift_count
                  } 件`;

              return (
                <article
                  key={pkg.id}
                  className="flex items-center gap-4 rounded-[20px] bg-white p-5"
                >
                  {/* 左侧缩略图（点击查看完整正赠明细） */}
                  <button
                    type="button"
                    onClick={() => setDetailPkg(pkg)}
                    className="relative h-[88px] w-[88px] shrink-0 overflow-hidden rounded-[12px] bg-[#F5F5F7]"
                  >
                    <img
                      src={pkg.cover_image || "/pkg-box.svg"}
                      alt={displayTitle}
                      className="h-full w-full object-cover"
                    />
                  </button>

                  {/* 右侧三行极简排版 */}
                  <div className="flex min-w-0 flex-1 flex-col justify-between gap-2">
                    <button
                      type="button"
                      onClick={() => setDetailPkg(pkg)}
                      className="text-left"
                    >
                      <h2 className="truncate text-[18px] font-semibold leading-snug text-[#181818]">
                        {displayTitle}
                      </h2>
                      <p className="mt-1 truncate text-[14px] font-normal text-[#6A6A6A]">
                        {specLine}
                      </p>
                    </button>

                    <div className="mt-2 flex items-center justify-between">
                      <div className="flex items-baseline text-[#E02424]">
                        <span className="text-[14px] font-semibold">¥</span>
                        <span className="ml-0.5 text-[22px] font-bold leading-none">
                          {formatCleanYuan(pkg.sale_price)}
                        </span>
                      </div>

                      {soldOut ? (
                        <span className="text-[14px] text-[#6A6A6A]">已售罄</span>
                      ) : qty === 0 ? (
                        <button
                          type="button"
                          aria-label={`添加 ${displayTitle}`}
                          onClick={() => updateQty(pkg, 1)}
                          className="flex h-8 w-8 items-center justify-center rounded-full bg-[#E02424] text-white active:bg-[#C81E1E]"
                        >
                          <ReIcon icon={Plus} color="#FFFFFF" />
                        </button>
                      ) : (
                        <div className="flex items-center gap-3">
                          <button
                            type="button"
                            aria-label="减少数量"
                            onClick={() => updateQty(pkg, -1)}
                            className="flex h-8 w-8 items-center justify-center rounded-full bg-[#F5F5F7] text-[#181818]"
                          >
                            <ReIcon icon={Minus} color="#181818" />
                          </button>
                          <span className="min-w-[20px] text-center text-[16px] font-semibold text-[#181818]">
                            {qty}
                          </span>
                          <button
                            type="button"
                            aria-label="增加数量"
                            onClick={() => updateQty(pkg, 1)}
                            disabled={qty >= pkg.available_stock}
                            className="flex h-8 w-8 items-center justify-center rounded-full bg-[#E02424] text-white disabled:opacity-40"
                          >
                            <ReIcon icon={Plus} color="#FFFFFF" />
                          </button>
                        </div>
                      )}
                    </div>
                  </div>
                </article>
              );
            })
          )}
        </section>

        {/* 收货地址卡片（完全对标参考图，点击弹出编辑抽屉） */}
        <section
          onClick={() => setAddressOpen(true)}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => e.key === "Enter" && setAddressOpen(true)}
          className="cursor-pointer rounded-[20px] bg-white p-6"
        >
          <div className="flex items-center gap-2">
            <ReIcon icon={Location} color="#E02424" />
            <h2 className="text-[18px] font-semibold text-[#181818]">收货地址</h2>
          </div>

          <div className="mt-4 flex items-center justify-between gap-4">
            {hasAddress ? (
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex items-baseline gap-3">
                  <span className="text-[16px] font-semibold text-[#181818]">{receiverName}</span>
                  <span className="text-[14px] font-normal text-[#6A6A6A]">{receiverPhone}</span>
                </div>
                <p className="truncate text-[14px] font-normal text-[#6A6A6A]">{fullAddress}</p>
              </div>
            ) : (
              <div className="text-[14px] text-[#6A6A6A]">点击填写收货人、手机号与收货地址</div>
            )}
            <ReIcon icon={Edit} color="#6A6A6A" />
          </div>
        </section>

        {config && config.pay_mode !== "qrcode" && (
          <section className="flex items-center justify-between rounded-[20px] bg-white px-6 py-4">
            <div className="flex items-center gap-3">
              <div className="flex h-9 w-9 items-center justify-center rounded-full bg-[#F5F5F7] text-[#6A6A6A]">
                <ReIcon icon={User} color="#6A6A6A" />
              </div>
              <span className="text-[16px] font-medium text-[#181818]">{wechatLabel}</span>
            </div>
            <span className="text-[14px] font-normal text-[#6A6A6A]">当前下单微信</span>
          </section>
        )}
      </main>

      {/* 底部吸顶结算栏（完全对标参考图，零渐变） */}
      <div className="fixed bottom-0 left-0 right-0 z-30 border-t border-[#EBEBEB] bg-white">
        <div className="mx-auto flex max-w-md items-center justify-between px-4 py-3">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => totalSets > 0 && setCartOpen(true)}
              aria-label="已选套餐"
              className="relative flex h-11 w-11 items-center justify-center rounded-full bg-[#F5F5F7] text-[#181818]"
            >
              <ReIcon icon={CartShopping} color="#181818" />
              {totalSets > 0 && (
                <span className="absolute -right-1 -top-1 flex h-5 min-w-[20px] items-center justify-center rounded-full bg-[#E02424] px-1 text-[12px] font-semibold text-white">
                  {totalSets}
                </span>
              )}
            </button>

            <div className="flex items-baseline gap-2">
              <span className="text-[14px] font-medium text-[#181818]">应付</span>
              <span className="flex items-baseline text-[#E02424]">
                <span className="text-[14px] font-semibold">¥</span>
                <span className="ml-0.5 text-[22px] font-bold leading-none">
                  {formatCleanYuan(totalFen)}
                </span>
              </span>
            </div>
          </div>

          <button
            type="button"
            disabled={!session || submitting || totalSets === 0}
            onClick={handlePayClick}
            className={`h-11 min-w-[128px] rounded-[40px] px-8 text-[16px] font-semibold text-white transition ${
              totalSets > 0
                ? "bg-[#E02424] active:bg-[#C81E1E]"
                : "bg-[#F3B6B6]"
            }`}
          >
            {submitting ? "处理中..." : "支付"}
          </button>
        </div>
      </div>

      {/* 套餐正赠完整明细抽屉（纯排版留白，禁止嵌套卡片） */}
      {detailPkg && (
        <div className="fixed inset-0 z-40 flex items-end justify-center bg-black/40">
          <div className="max-h-[84vh] w-full max-w-md overflow-y-auto rounded-t-[28px] bg-white p-6">
            <div className="flex items-center justify-between">
              <h3 className="text-[18px] font-semibold text-[#181818]">
                满 ¥{formatCleanYuan(detailPkg.sale_price)} 买赠清单
              </h3>
              <button
                type="button"
                onClick={() => setDetailPkg(null)}
                className="rounded-[12px] p-1 text-[#6A6A6A]"
              >
                <ReIcon icon={X} />
              </button>
            </div>

            <div className="mt-6">
              <div className="flex items-baseline justify-between">
                <h4 className="text-[16px] font-semibold text-[#181818]">
                  正装（{detailPkg.regular_count} 件）
                </h4>
                <span className="text-[14px] font-medium text-[#181818]">
                  ¥{formatCleanYuan(detailPkg.sale_price)}
                </span>
              </div>
              <ul className="mt-3 space-y-2.5">
                {detailPkg.items
                  .filter((i) => !i.is_gift)
                  .map((item) => (
                    <li
                      key={`dr-${item.product_id}`}
                      className="flex items-baseline justify-between text-[14px]"
                    >
                      <span className="text-[#181818]">{item.product_name}</span>
                      <span className="shrink-0 text-[#6A6A6A]">× {item.quantity}</span>
                    </li>
                  ))}
              </ul>
            </div>

            <div className="mt-8">
              <div className="flex items-baseline justify-between">
                <h4 className="text-[16px] font-semibold text-[#181818]">
                  赠品（{detailPkg.gift_count} 件）
                </h4>
                <span className="text-[14px] font-medium text-[#E02424]">
                  值 ¥{formatCleanYuan(detailPkg.gift_value)}
                </span>
              </div>
              <ul className="mt-3 space-y-2.5">
                {detailPkg.items
                  .filter((i) => i.is_gift)
                  .map((item) => (
                    <li
                      key={`dg-${item.product_id}`}
                      className="flex items-baseline justify-between text-[14px]"
                    >
                      <span className="text-[#181818]">{item.product_name}</span>
                      <span className="shrink-0 text-[#6A6A6A]">× {item.quantity}</span>
                    </li>
                  ))}
              </ul>
            </div>

            <button
              type="button"
              disabled={detailPkg.available_stock <= 0}
              onClick={() => {
                if ((quantities[detailPkg.id] || 0) === 0 && detailPkg.available_stock > 0) {
                  updateQty(detailPkg, 1);
                }
                setDetailPkg(null);
              }}
              className="mt-8 h-12 w-full rounded-[40px] bg-[#E02424] text-[16px] font-semibold text-white disabled:bg-[#F3B6B6]"
            >
              加入购买 · ¥{formatCleanYuan(detailPkg.sale_price)}
            </button>
          </div>
        </div>
      )}

      {/* 已选清单抽屉 */}
      {cartOpen && (
        <div className="fixed inset-0 z-40 flex items-end justify-center bg-black/40">
          <div className="w-full max-w-md rounded-t-[28px] bg-white p-6">
            <div className="flex items-center justify-between">
              <h3 className="text-[18px] font-semibold text-[#181818]">已选套餐</h3>
              <button
                type="button"
                onClick={() => {
                  setQuantities({});
                  setCartOpen(false);
                }}
                className="text-[14px] text-[#6A6A6A]"
              >
                清空
              </button>
            </div>

            <div className="mt-6 space-y-4">
              {selectedEntries.map(({ pkg, qty }) => (
                <div key={pkg.id} className="flex items-center justify-between">
                  <div>
                    <div className="text-[16px] font-medium text-[#181818]">
                      满 ¥{formatCleanYuan(pkg.sale_price)} 买赠装
                    </div>
                    <div className="text-[14px] text-[#E02424]">
                      ¥{formatCleanYuan(pkg.sale_price * qty)}
                    </div>
                  </div>
                  <div className="flex items-center gap-3">
                    <button
                      type="button"
                      onClick={() => updateQty(pkg, -1)}
                      className="flex h-8 w-8 items-center justify-center rounded-full bg-[#F5F5F7]"
                    >
                      <ReIcon icon={Minus} color="#181818" />
                    </button>
                    <span className="min-w-[20px] text-center text-[16px] font-semibold">
                      {qty}
                    </span>
                    <button
                      type="button"
                      onClick={() => updateQty(pkg, 1)}
                      disabled={qty >= pkg.available_stock}
                      className="flex h-8 w-8 items-center justify-center rounded-full bg-[#E02424]"
                    >
                      <ReIcon icon={Plus} color="#FFFFFF" />
                    </button>
                  </div>
                </div>
              ))}
            </div>

            <button
              type="button"
              onClick={() => setCartOpen(false)}
              className="mt-8 h-12 w-full rounded-[40px] bg-[#181818] text-[16px] font-semibold text-white"
            >
              完成
            </button>
          </div>
        </div>
      )}

      {/* 收货地址编辑抽屉 */}
      {addressOpen && (
        <div className="fixed inset-0 z-40 flex items-end justify-center bg-black/40">
          <div className="max-h-[88vh] w-full max-w-md overflow-y-auto rounded-t-[28px] bg-white p-6">
            <div className="flex items-center justify-between">
              <h3 className="text-[18px] font-semibold text-[#181818]">收货地址</h3>
              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={() => setShowSmartInput((v) => !v)}
                  className="text-[14px] font-medium text-[#E02424]"
                >
                  智能粘贴
                </button>
                <button
                  type="button"
                  onClick={() => setAddressOpen(false)}
                  className="rounded-[12px] p-1 text-[#6A6A6A]"
                >
                  <ReIcon icon={X} />
                </button>
              </div>
            </div>

            {showSmartInput && (
              <div className="mt-4 space-y-3">
                <textarea
                  rows={3}
                  value={smartText}
                  onChange={(e) => setSmartText(e.target.value)}
                  placeholder="粘贴姓名、手机号与完整地址"
                  className="w-full rounded-[12px] bg-[#F5F5F7] p-3 text-[14px] text-[#181818] outline-none"
                />
                <button
                  type="button"
                  onClick={handleSmartParse}
                  className="h-10 w-full rounded-[12px] bg-[#181818] text-[14px] font-medium text-white"
                >
                  识别填充
                </button>
              </div>
            )}

            <div className="mt-6 space-y-4">
              <div>
                <label className="mb-1.5 block text-[14px] text-[#6A6A6A]">收货人</label>
                <input
                  type="text"
                  value={receiverName}
                  onChange={(e) => setReceiverName(e.target.value)}
                  placeholder="姓名"
                  className="h-12 w-full rounded-[12px] bg-[#F5F5F7] px-4 text-[16px] text-[#181818] outline-none"
                />
              </div>

              <div>
                <label className="mb-1.5 block text-[14px] text-[#6A6A6A]">手机号</label>
                <input
                  type="tel"
                  maxLength={13}
                  value={receiverPhone}
                  onChange={(e) => setReceiverPhone(e.target.value)}
                  placeholder="11 位手机号"
                  className="h-12 w-full rounded-[12px] bg-[#F5F5F7] px-4 text-[16px] text-[#181818] outline-none"
                />
              </div>

              <div>
                <label className="mb-1.5 block text-[14px] text-[#6A6A6A]">地区</label>
                <div className="grid grid-cols-3 gap-2">
                  <select
                    value={province}
                    onChange={(e) => {
                      const p = e.target.value;
                      setProvince(p);
                      setCity((PROVINCES[p] || [])[0] || "");
                    }}
                    className="h-12 rounded-[12px] bg-[#F5F5F7] px-3 text-[14px] text-[#181818] outline-none"
                  >
                    {Object.keys(PROVINCES).map((p) => (
                      <option key={p} value={p}>
                        {p}
                      </option>
                    ))}
                  </select>
                  <select
                    value={city}
                    onChange={(e) => setCity(e.target.value)}
                    className="h-12 rounded-[12px] bg-[#F5F5F7] px-3 text-[14px] text-[#181818] outline-none"
                  >
                    {cities.map((c) => (
                      <option key={c} value={c}>
                        {c}
                      </option>
                    ))}
                  </select>
                  <input
                    type="text"
                    value={district}
                    onChange={(e) => setDistrict(e.target.value)}
                    placeholder="区/县"
                    className="h-12 rounded-[12px] bg-[#F5F5F7] px-3 text-[14px] text-[#181818] outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="mb-1.5 block text-[14px] text-[#6A6A6A]">详细地址</label>
                <input
                  type="text"
                  value={receiverAddress}
                  onChange={(e) => setReceiverAddress(e.target.value)}
                  placeholder="街道、门牌号"
                  className="h-12 w-full rounded-[12px] bg-[#F5F5F7] px-4 text-[16px] text-[#181818] outline-none"
                />
              </div>

              <div>
                <label className="mb-1.5 block text-[14px] text-[#6A6A6A]">备注</label>
                <input
                  type="text"
                  value={remark}
                  onChange={(e) => setRemark(e.target.value)}
                  placeholder="赠品调换或配送要求（选填）"
                  className="h-12 w-full rounded-[12px] bg-[#F5F5F7] px-4 text-[14px] text-[#181818] outline-none"
                />
              </div>
            </div>

            <button
              type="button"
              onClick={handleSaveAddress}
              className="mt-6 h-12 w-full rounded-[40px] bg-[#E02424] text-[16px] font-semibold text-white"
            >
              保存地址
            </button>
          </div>
        </div>
      )}

      {qrOrder && config && session && (
        <QrPayModal
          key={qrOrder.order_no}
          api={session.api}
          config={config}
          order={qrOrder}
          onClose={() => navigate(checkoutRoute("/orders", searchParams))}
          onSuccess={() => navigate(checkoutRoute("/orders", searchParams, "claimed"))}
        />
      )}

      <MockPayModal
        open={!!mockPayInfo}
        orderNo={mockPayInfo?.orderNo || ""}
        amountFen={mockPayInfo?.amountFen || 0}
        description={mockPayInfo?.description}
        onClose={() => {
          setMockPayInfo(null);
          navigate(checkoutRoute("/orders", searchParams));
        }}
        onSuccess={() => {
          setMockPayInfo(null);
          navigate(checkoutRoute("/orders", searchParams, "paid"));
        }}
      />
    </div>
  );
}
