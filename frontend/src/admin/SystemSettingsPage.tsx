import React, { useEffect, useState } from "react";
import { Alert, App, Button, Card, Image, Input, Spin, Upload } from "antd";
import { adminApi } from "../shared/api";

interface PaymentSettingsFields {
  payment_qr_url: string;
  payment_qr_alipay_url: string;
  payment_tip: string;
}

interface PaymentSettings extends PaymentSettingsFields {
  pay_mode: "qrcode" | "wechat_v3" | "mock";
}

type QrField = "payment_qr_url" | "payment_qr_alipay_url";

const QR_CODES: Array<{ field: QrField; name: string; defaultUrl: string }> = [
  { field: "payment_qr_url", name: "微信收款码", defaultUrl: "/pay-qr-wechat.png" },
  { field: "payment_qr_alipay_url", name: "支付宝收款码", defaultUrl: "/pay-qr-alipay.png" },
];

const MODE_NAMES: Record<PaymentSettings["pay_mode"], string> = {
  qrcode: "收款码收单",
  wechat_v3: "微信支付 API v3",
  mock: "模拟支付",
};

function settingsFields(settings: PaymentSettings): PaymentSettingsFields {
  return {
    payment_qr_url: settings.payment_qr_url ?? "",
    payment_qr_alipay_url: settings.payment_qr_alipay_url ?? "",
    payment_tip: settings.payment_tip ?? "",
  };
}

export default function SystemSettingsPage() {
  const { message } = App.useApp();
  const [settings, setSettings] = useState<PaymentSettings | null>(null);
  const [draft, setDraft] = useState<PaymentSettingsFields | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [saving, setSaving] = useState(false);
  const [uploadingField, setUploadingField] = useState<QrField | null>(null);

  const loadSettings = async () => {
    setLoading(true);
    setLoadError("");
    try {
      const data = await adminApi.get<PaymentSettings>("/admin/settings");
      setSettings(data);
      setDraft(settingsFields(data));
    } catch (error) {
      setLoadError(error instanceof Error ? error.message : "加载设置失败");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadSettings();
  }, []);

  const changeField = (field: keyof PaymentSettingsFields, value: string) => {
    setDraft((current) => (current ? { ...current, [field]: value } : current));
  };

  const uploadQr = async (field: QrField, file: File) => {
    if (!/\.(jpe?g|png|webp|gif)$/i.test(file.name)) {
      message.error("请选择 JPG、PNG、WebP 或 GIF 图片");
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      message.error("图片大小不能超过 5MB");
      return;
    }

    const formData = new FormData();
    formData.append("file", file);
    setUploadingField(field);
    try {
      const { url } = await adminApi.upload<{ url: string }>("/admin/uploads/image", formData);
      changeField(field, url);
    } catch (error) {
      message.error(error instanceof Error ? error.message : "上传收款码失败");
    } finally {
      setUploadingField(null);
    }
  };

  const saveSettings = async () => {
    if (!draft || saving || uploadingField) return;
    setSaving(true);
    try {
      const data = await adminApi.put<PaymentSettings>("/admin/settings", draft);
      setSettings(data);
      setDraft(settingsFields(data));
      message.success("收款设置已保存");
    } catch (error) {
      message.error(error instanceof Error ? error.message : "保存设置失败");
    } finally {
      setSaving(false);
    }
  };

  if (loading) return <Spin className="block p-12" />;
  if (!settings || !draft) {
    return (
      <Alert
        type="error"
        showIcon
        message={loadError}
        action={<Button onClick={loadSettings}>重试</Button>}
      />
    );
  }

  const savedFields = settingsFields(settings);
  const changed = (Object.keys(savedFields) as Array<keyof PaymentSettingsFields>).some(
    (field) => savedFields[field] !== draft[field]
  );

  return (
    <div className="max-w-[760px] space-y-4">
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="font-medium">当前支付模式</span>
          <div className="flex items-baseline gap-2">
            <span className="font-medium">{MODE_NAMES[settings.pay_mode]}</span>
            <code className="text-xs text-stone-500">{settings.pay_mode}</code>
          </div>
        </div>
      </Card>

      <Card title="收款设置">
        <div className="grid gap-3 sm:grid-cols-2">
          {QR_CODES.map(({ field, name, defaultUrl }) => (
            <section key={field} className="min-w-0 rounded-xl border border-stone-200 p-4">
              <h2 className="mb-3 font-medium">{name}</h2>
              <div className="mb-4 flex h-36 items-center justify-center rounded-lg bg-stone-50">
                <Image
                  width={128}
                  height={128}
                  className="object-contain"
                  src={draft[field] || defaultUrl}
                  alt={name}
                  preview={{ mask: "放大" }}
                />
              </div>
              <div className="flex flex-wrap gap-2">
                <Upload
                  accept=".jpg,.jpeg,.png,.webp,.gif"
                  showUploadList={false}
                  disabled={saving || uploadingField !== null}
                  beforeUpload={(file) => {
                    void uploadQr(field, file);
                    return Upload.LIST_IGNORE;
                  }}
                >
                  <Button
                    aria-label={`替换${name}`}
                    disabled={saving || (uploadingField !== null && uploadingField !== field)}
                    loading={uploadingField === field}
                  >
                    替换
                  </Button>
                </Upload>
                {draft[field] && draft[field] !== defaultUrl && (
                  <Button
                    type="text"
                    aria-label={`恢复默认${name}`}
                    disabled={saving || uploadingField !== null}
                    onClick={() => changeField(field, "")}
                  >
                    恢复默认
                  </Button>
                )}
              </div>
            </section>
          ))}
        </div>

        <div className="mt-5">
          <label htmlFor="payment-tip" className="mb-2 block font-medium">
            付款提示语
          </label>
          <Input.TextArea
            id="payment-tip"
            value={draft.payment_tip}
            onChange={(event) => changeField("payment_tip", event.target.value)}
            rows={3}
            maxLength={500}
            placeholder="留空恢复默认提示语"
            disabled={saving}
          />
        </div>
        <div className="mt-5 flex justify-end">
          <Button
            type="primary"
            disabled={!changed || uploadingField !== null}
            loading={saving}
            onClick={saveSettings}
          >
            保存设置
          </Button>
        </div>
      </Card>
    </div>
  );
}
