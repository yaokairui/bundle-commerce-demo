import React, { useState } from "react";
import { X } from "reicon-react";
import { h5Api } from "../shared/api";
import { ReIcon } from "../shared/Icon";
import { fenToYuan } from "../shared/format";

interface Props {
  open: boolean;
  orderNo: string;
  amountFen: number;
  description?: string;
  onClose: () => void;
  onSuccess: () => void;
}

function formatCleanYuan(fen: number): string {
  return fen % 100 === 0 ? String(fen / 100) : fenToYuan(fen);
}

export default function MockPayModal({
  open,
  orderNo,
  amountFen,
  onClose,
  onSuccess,
}: Props) {
  const [paying, setPaying] = useState(false);
  const [error, setError] = useState("");

  if (!open) return null;

  const handleConfirm = async () => {
    setPaying(true);
    setError("");
    try {
      await h5Api.post("/pay/mock/confirm", { order_no: orderNo });
      onSuccess();
    } catch (err) {
      setError(err instanceof Error ? err.message : "支付失败");
    } finally {
      setPaying(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/40 sm:items-center">
      <div className="w-full max-w-md rounded-t-[28px] bg-white p-6 sm:rounded-[28px]">
        <div className="flex items-center justify-between">
          <h3 className="text-[18px] font-semibold text-[#181818]">确认支付</h3>
          <button
            type="button"
            onClick={onClose}
            className="rounded-[12px] p-1 text-[#6A6A6A] hover:bg-[#F5F5F7]"
          >
            <ReIcon icon={X} />
          </button>
        </div>

        <div className="py-8 text-center">
          <div className="text-[36px] font-bold tracking-tight text-[#181818]">
            <span className="mr-1 text-[20px] font-semibold">¥</span>
            {formatCleanYuan(amountFen)}
          </div>
          <div className="mt-2 text-[14px] text-[#6A6A6A]">{orderNo}</div>
        </div>

        {error && <div className="mb-4 text-center text-[14px] text-[#E02424]">{error}</div>}

        <div className="space-y-3">
          <button
            type="button"
            disabled={paying}
            onClick={handleConfirm}
            className="h-12 w-full rounded-[40px] bg-[#E02424] text-[16px] font-semibold text-white active:bg-[#C81E1E] disabled:opacity-60"
          >
            {paying ? "支付中..." : "模拟微信支付"}
          </button>
          <button
            type="button"
            disabled={paying}
            onClick={onClose}
            className="h-12 w-full rounded-[40px] bg-[#F5F5F7] text-[14px] font-medium text-[#6A6A6A]"
          >
            稍后支付
          </button>
        </div>
      </div>
    </div>
  );
}
