import React, { useEffect, useRef, useState } from "react";
import { Plus, X } from "reicon-react";
import { H5Api } from "../shared/api";
import { ReIcon } from "../shared/Icon";
import { fenToYuan } from "../shared/format";
import { CheckoutConfig } from "./checkout";

export type PayChannel = "wechat" | "alipay";

export interface QrOrder {
  order_no: string;
  status: string;
  pay_amount: number;
  receiver_phone: string;
  pay_channel?: PayChannel | null;
  pay_proof_url?: string | null;
}

interface Props {
  api: H5Api;
  config: CheckoutConfig;
  order: QrOrder;
  onClose: () => void;
  onSuccess: () => void;
}

const IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp"];
const MAX_PROOF_SIZE = 5 * 1024 * 1024;
const DEFAULT_TIP = "长按识别二维码付款，付款备注请填手机号后四位 {phone_tail}";

export default function QrPayModal({ api, config, order, onClose, onSuccess }: Props) {
  const proofOnly = order.status === "PAY_REVIEW";
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [channel, setChannel] = useState<PayChannel>(
    order.pay_channel === "alipay" && config.payment_qr_alipay_url ? "alipay" : "wechat",
  );
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState("");
  const [savedProof, setSavedProof] = useState(order.pay_proof_url || "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    dialog.showModal();
    const animation = !window.matchMedia("(prefers-reduced-motion: reduce)").matches
      ? dialog.animate(
          [{ transform: "translateY(12px)", opacity: 0 }, { transform: "translateY(0)", opacity: 1 }],
          { duration: 180, easing: "cubic-bezier(0.22, 1, 0.36, 1)" },
        )
      : null;
    return () => {
      animation?.cancel();
      dialog.close();
      document.body.style.overflow = overflow;
    };
  }, []);

  useEffect(() => {
    if (!file) {
      setPreview("");
      return;
    }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  const selectFile = (event: React.ChangeEvent<HTMLInputElement>) => {
    const selected = event.currentTarget.files?.[0];
    event.currentTarget.value = "";
    if (!selected) return;
    const validType = selected.type
      ? IMAGE_TYPES.includes(selected.type)
      : /\.(jpe?g|png|webp)$/i.test(selected.name);
    if (!validType) {
      setError("请选择 JPG、PNG 或 WebP 图片");
      return;
    }
    if (selected.size > MAX_PROOF_SIZE) {
      setError("付款截图不能超过 5 MB");
      return;
    }
    setError("");
    setFile(selected);
  };

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (busy || (proofOnly && !file)) return;
    setError("");
    setBusy(true);
    try {
      const path = `/h5/orders/${order.order_no}`;
      if (file) {
        const form = new FormData();
        form.set("file", file);
        const saved = await api.upload<QrOrder>(`${path}/pay-proof`, form);
        setSavedProof(saved.pay_proof_url || "");
        setFile(null);
      }
      if (!proofOnly) {
        await api.post(`${path}/claim-paid`, { pay_channel: channel });
      }
      onSuccess();
    } catch (err) {
      setError(err instanceof Error ? err.message : "提交失败，请重试");
    } finally {
      setBusy(false);
    }
  };

  const phoneTail = order.receiver_phone.slice(-4);
  const tip = config.payment_tip?.trim() || DEFAULT_TIP;
  const tipParts = (tip === DEFAULT_TIP ? tip.replace("，", "\n") : tip).split("{phone_tail}");
  const qrUrl = channel === "alipay"
    ? config.payment_qr_alipay_url
    : config.payment_qr_url || "/pay-qr-wechat.png";
  const proofImage = file ? preview : savedProof;
  const amount = order.pay_amount % 100 === 0
    ? String(order.pay_amount / 100)
    : fenToYuan(order.pay_amount);

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="qr-pay-title"
      onCancel={(event) => {
        event.preventDefault();
        if (!busy) onClose();
      }}
      className="fixed inset-x-0 bottom-0 top-auto m-0 mx-auto max-h-[calc(100dvh-12px)] w-full max-w-none overflow-hidden rounded-t-[28px] bg-white p-0 text-[#181818] backdrop:bg-black/45 sm:inset-y-0 sm:my-auto sm:max-w-md sm:rounded-[28px]"
    >
      <form className="flex max-h-[calc(100dvh-12px)] flex-col" onSubmit={submit}>
        <header className="flex shrink-0 items-center justify-between px-5 pb-2 pt-3">
          <h2 id="qr-pay-title" className="text-[18px] font-semibold">
            {proofOnly ? "补传付款截图" : "扫码支付"}
          </h2>
          <button
            type="button"
            aria-label="关闭"
            disabled={busy}
            onClick={onClose}
            className="grid size-10 place-items-center rounded-full text-[#6A6A6A] hover:bg-[#F5F5F7] disabled:opacity-50"
          >
            <ReIcon icon={X} />
          </button>
        </header>

        <div className="overflow-y-auto overscroll-contain px-5">
          {!proofOnly && (
            <div className="text-center">
              <div className="text-[36px] font-bold leading-tight tracking-tight tabular-nums">
                <span className="sr-only">应付 {amount} 元</span>
                <span aria-hidden="true"><span className="mr-1 text-[22px] font-semibold">¥</span>{amount}</span>
              </div>
              <p className="mt-1 break-all text-[13px] text-[#6A6A6A]">订单号 {order.order_no}</p>

              {config.payment_qr_alipay_url && (
                <div role="group" aria-label="付款方式" className="mx-auto mt-3 grid max-w-[240px] grid-cols-2 gap-1 rounded-[12px] bg-[#F5F5F7] p-1">
                  {(["wechat", "alipay"] as const).map((option) => (
                    <button
                      key={option}
                      type="button"
                      aria-pressed={channel === option}
                      disabled={busy}
                      onClick={() => setChannel(option)}
                      className={`h-8 rounded-[8px] text-[14px] transition-colors motion-reduce:transition-none ${channel === option ? "bg-white font-semibold text-[#181818]" : "text-[#6A6A6A]"}`}
                    >
                      {option === "wechat" ? "微信" : "支付宝"}
                    </button>
                  ))}
                </div>
              )}

              <img
                src={qrUrl || undefined}
                alt={channel === "wechat" ? "微信收款码" : "支付宝收款码"}
                width={160}
                height={160}
                className="mx-auto mt-3 aspect-square h-40 w-40 object-contain"
              />
              <p className="mt-1 text-[13px] text-[#6A6A6A]">
                {config.company_name || "方寸集物演示商城"}
              </p>
              <p className="mx-auto mt-2 max-w-[288px] whitespace-pre-line break-words text-[14px]">
                {tipParts.map((part, index) => (
                  <React.Fragment key={index}>
                    {index > 0 && <strong className="font-semibold tabular-nums">{phoneTail}</strong>}
                    {part}
                  </React.Fragment>
                ))}
                {tipParts.length === 1 && (
                  <> <br />付款备注请填手机号后四位 <strong className="font-semibold tabular-nums">{phoneTail}</strong></>
                )}
              </p>
            </div>
          )}

          <div className="mt-3 flex min-h-12 min-w-0 items-center justify-between gap-2 rounded-[12px] bg-[#F5F5F7] px-3 py-2">
            {proofImage && (
              <img src={proofImage} alt="付款截图预览" className="size-10 shrink-0 rounded-[8px] object-cover" />
            )}
            <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-1 rounded-[8px] text-[14px] font-medium has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-[#181818]">
              {!proofImage && <ReIcon icon={Plus} />}
              <span>{file ? "更换所选图片" : savedProof ? "更换付款截图" : proofOnly ? "选择付款截图" : "添加付款截图（选填）"}</span>
              <input type="file" className="sr-only" accept={IMAGE_TYPES.join(",")} disabled={busy} onChange={selectFile} />
            </label>
            {file && (
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  setFile(null);
                  setError("");
                }}
                className="shrink-0 rounded-[8px] px-2 py-1 text-[14px] font-medium text-[#6A6A6A] hover:text-[#181818]"
              >
                删除
              </button>
            )}
          </div>
          {error && <p role="alert" className="mt-2 text-[14px] text-[#E02424]">{error}</p>}
        </div>

        <footer className="grid shrink-0 grid-cols-[1fr_1.5fr] gap-2 px-5 pt-3 pb-[max(16px,env(safe-area-inset-bottom))]">
          <button
            type="button"
            disabled={busy}
            onClick={onClose}
            className="h-12 rounded-[40px] bg-[#F5F5F7] px-2 text-[14px] font-medium text-[#6A6A6A] motion-safe:transition-colors disabled:opacity-50"
          >
            {proofOnly ? "取消" : "稍后支付"}
          </button>
          <button
            type="submit"
            disabled={busy || (proofOnly && !file)}
            className="h-12 rounded-[40px] bg-[#E02424] px-2 text-[16px] font-semibold text-white active:bg-[#C81E1E] motion-safe:transition-[background-color,transform] motion-safe:active:scale-[0.98] disabled:opacity-60"
          >
            {busy ? "提交中…" : proofOnly ? "提交截图" : "我已完成付款"}
          </button>
        </footer>
      </form>
    </dialog>
  );
}
