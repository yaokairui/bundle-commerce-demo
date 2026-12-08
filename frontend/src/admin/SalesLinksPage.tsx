import React, { useEffect, useState } from "react";
import { Button, Card, Col, Form, Input, Modal, Row, Select, Space, Table, message } from "antd";
import QRCode from "qrcode";
import { adminApi } from "../shared/api";

interface SalesRep {
  id: number;
  sale_code: string;
  name: string;
  phone?: string;
  department?: string;
  status: string;
}

interface Campaign {
  id: number;
  live_code: string;
  title: string;
  banner_url?: string;
  status: string;
}

export default function SalesLinksPage() {
  const [sales, setSales] = useState<SalesRep[]>([]);
  const [campaigns, setCampaigns] = useState<Campaign[]>([]);
  const [selectedSale, setSelectedSale] = useState<string>("");
  const [selectedLive, setSelectedLive] = useState<string>("");
  const [selectedScene, setSelectedScene] = useState<string>("PRIVATE_FAMILY");
  const [qrDataUrl, setQrDataUrl] = useState<string>("");
  const [domain, setDomain] = useState<string>(window.location.origin);

  const [saleModal, setSaleModal] = useState(false);
  const [campModal, setCampModal] = useState(false);
  const [editingCamp, setEditingCamp] = useState<Campaign | null>(null);
  const [uploadingBanner, setUploadingBanner] = useState(false);
  const [saleForm] = Form.useForm();
  const [campForm] = Form.useForm();
  const watchedBannerUrl: string = Form.useWatch("banner_url", campForm) || "";

  const load = async () => {
    try {
      const [s, c, cfg] = await Promise.all([
        adminApi.get<SalesRep[]>("/admin/sales-reps"),
        adminApi.get<Campaign[]>("/admin/campaigns"),
        adminApi.get<{ app_domain: string }>("/public/config"),
      ]);
      setSales(s);
      setCampaigns(c);
      if (cfg.app_domain) setDomain(cfg.app_domain.replace(/\/$/, ""));
      if (!selectedSale && s[0]) setSelectedSale(s[0].sale_code);
      if (!selectedLive && c[0]) setSelectedLive(c[0].live_code);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载失败");
    }
  };

  useEffect(() => {
    load();
  }, []);

  const generatedUrl = (() => {
    const qs = new URLSearchParams();
    if (selectedSale) qs.set("saleId", selectedSale);
    if (selectedLive) qs.set("liveId", selectedLive);
    if (selectedScene) qs.set("scene", selectedScene);
    const qStr = qs.toString();
    return `${domain}/customer-buy${qStr ? `?${qStr}` : ""}`;
  })();

  useEffect(() => {
    QRCode.toDataURL(generatedUrl, { width: 240, margin: 2 })
      .then(setQrDataUrl)
      .catch(() => setQrDataUrl(""));
  }, [generatedUrl]);

  const handleCopyUrl = async () => {
    await navigator.clipboard.writeText(generatedUrl);
    message.success("已复制专属推广链接");
  };

  const handleDownloadQr = () => {
    if (!qrDataUrl) return;
    const a = document.createElement("a");
    a.href = qrDataUrl;
    a.download = `推广码_${selectedSale || "default"}_${selectedLive || "all"}.png`;
    a.click();
  };

  const handleAddSale = async () => {
    const v = await saleForm.validateFields();
    await adminApi.post("/admin/sales-reps", v);
    message.success("添加销售员成功");
    setSaleModal(false);
    saleForm.resetFields();
    load();
  };

  const openCampaignModal = (camp?: Campaign) => {
    setEditingCamp(camp || null);
    if (camp) {
      campForm.setFieldsValue({
        title: camp.title,
        live_code: camp.live_code,
        banner_url: camp.banner_url || "",
        status: camp.status,
      });
    } else {
      campForm.resetFields();
      campForm.setFieldsValue({ status: "ACTIVE", banner_url: "" });
    }
    setCampModal(true);
  };

  const handleUploadBanner = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    setUploadingBanner(true);
    try {
      const res = await adminApi.upload<{ url: string }>("/admin/uploads/image", fd);
      campForm.setFieldValue("banner_url", res.url);
      message.success("首屏海报上传成功");
    } catch (err) {
      message.error(err instanceof Error ? err.message : "上传失败");
    } finally {
      setUploadingBanner(false);
    }
  };

  const handleSaveCampaign = async () => {
    const v = await campForm.validateFields();
    try {
      if (editingCamp) {
        await adminApi.put(`/admin/campaigns/${editingCamp.id}`, v);
        message.success("更新活动与海报成功");
      } else {
        await adminApi.post("/admin/campaigns", v);
        message.success("添加活动场次成功");
      }
      setCampModal(false);
      setEditingCamp(null);
      campForm.resetFields();
      load();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "保存失败");
    }
  };

  return (
    <div className="space-y-6">
      <Card title="推广链接与二维码">
        <Row gutter={[32, 24]} align="middle">
          <Col xs={24} md={16} className="space-y-4">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <div>
                <div className="mb-1.5 text-[13px] text-[#6A6A6A]">销售员（saleId）</div>
                <Select
                  className="w-full"
                  size="large"
                  allowClear
                  placeholder="不绑定"
                  value={selectedSale || undefined}
                  onChange={(v) => setSelectedSale(v || "")}
                  options={sales.map((s) => ({
                    value: s.sale_code,
                    label: `${s.name} (${s.sale_code})`,
                  }))}
                />
              </div>
              <div>
                <div className="mb-1.5 text-[13px] text-[#6A6A6A]">活动场次（liveId）</div>
                <Select
                  className="w-full"
                  size="large"
                  allowClear
                  placeholder="默认活动"
                  value={selectedLive || undefined}
                  onChange={(v) => setSelectedLive(v || "")}
                  options={campaigns.map((c) => ({
                    value: c.live_code,
                    label: `${c.title} (${c.live_code})`,
                  }))}
                />
              </div>
              <div>
                <div className="mb-1.5 text-[13px] text-[#6A6A6A]">默认场景（scene）</div>
                <Select
                  className="w-full"
                  size="large"
                  allowClear
                  value={selectedScene || undefined}
                  onChange={(v) => setSelectedScene(v || "")}
                  options={[
                    { value: "PRIVATE_FAMILY", label: "居家选物" },
                    { value: "WELLNESS_STORE", label: "线下门店" },
                    { value: "WHOLESALE", label: "经销批发" },
                  ]}
                />
              </div>
            </div>

            <div>
              <div className="mb-1.5 text-[13px] text-[#6A6A6A]">专属 H5 链接</div>
              <Space.Compact className="w-full">
                <Input size="large" value={generatedUrl} readOnly />
                <Button size="large" type="primary" onClick={handleCopyUrl}>
                  复制链接
                </Button>
              </Space.Compact>
            </div>
          </Col>

          <Col xs={24} md={8} className="flex flex-col items-center justify-center">
            {qrDataUrl && (
              <img
                src={qrDataUrl}
                alt="推广二维码"
                className="h-44 w-44 rounded-[16px] bg-[#F5F5F7] p-2"
              />
            )}
            <Button className="mt-3" onClick={handleDownloadQr}>
              下载二维码
            </Button>
          </Col>
        </Row>
      </Card>

      <Row gutter={[24, 24]}>
        <Col xs={24} lg={10} className="flex">
          <Card
            className="w-full"
            title="销售人员"
            extra={
              <Button type="primary" onClick={() => setSaleModal(true)}>
                新增销售员
              </Button>
            }
          >
            <Table
              rowKey="id"
              pagination={false}
              dataSource={sales}
              columns={[
                { title: "编码", dataIndex: "sale_code", width: 100 },
                { title: "姓名", dataIndex: "name", width: 90 },
                { title: "部门", dataIndex: "department" },
                {
                  title: "状态",
                  dataIndex: "status",
                  width: 72,
                  render: (s: string) => (
                    <span className={s === "ACTIVE" ? "text-[#181818]" : "text-[#6A6A6A]"}>
                      {s === "ACTIVE" ? "启用" : "停用"}
                    </span>
                  ),
                },
              ]}
            />
          </Card>
        </Col>

        <Col xs={24} lg={14} className="flex">
          <Card
            className="w-full"
            title="活动场次与首屏海报"
            extra={
              <Button type="primary" onClick={() => openCampaignModal()}>
                新增场次
              </Button>
            }
          >
            <Table
              rowKey="id"
              pagination={false}
              dataSource={campaigns}
              columns={[
                {
                  title: "首屏海报",
                  dataIndex: "banner_url",
                  width: 96,
                  render: (url?: string) => (
                    <img
                      src={url || "/hero-banner.svg"}
                      alt="海报"
                      className="h-11 w-[72px] rounded-[8px] object-cover"
                    />
                  ),
                },
                { title: "编码", dataIndex: "live_code", width: 110 },
                { title: "活动标题", dataIndex: "title" },
                {
                  title: "状态",
                  dataIndex: "status",
                  width: 72,
                  render: (s: string) => (
                    <span className={s === "ACTIVE" ? "text-[#181818]" : "text-[#6A6A6A]"}>
                      {s === "ACTIVE" ? "启用" : "停用"}
                    </span>
                  ),
                },
                {
                  title: "操作",
                  width: 96,
                  render: (_, r) => (
                    <Button
                      type="link"
                      size="small"
                      className="row-secondary-action px-0 text-[#E02424]"
                      onClick={() => openCampaignModal(r)}
                    >
                      编辑/换图
                    </Button>
                  ),
                },
              ]}
            />
          </Card>
        </Col>
      </Row>

      <Modal title="新增销售员" open={saleModal} onCancel={() => setSaleModal(false)} onOk={handleAddSale}>
        <Form form={saleForm} layout="vertical">
          <Form.Item name="name" label="姓名" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="sale_code" label="销售编码（留空自动生成）">
            <Input placeholder="例如 DEMO-C" />
          </Form.Item>
          <Form.Item name="phone" label="手机号">
            <Input />
          </Form.Item>
          <Form.Item name="department" label="部门">
            <Input />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={editingCamp ? "编辑活动与首屏海报" : "新增活动场次"}
        open={campModal}
        onCancel={() => {
          setCampModal(false);
          setEditingCamp(null);
        }}
        onOk={handleSaveCampaign}
      >
        <Form form={campForm} layout="vertical">
          <Form.Item name="title" label="活动标题" rules={[{ required: true }]}>
            <Input placeholder="例如 方寸集物家居专场" />
          </Form.Item>
          <Form.Item name="live_code" label="活动编码（留空自动生成）">
            <Input placeholder="例如 DEMO-NIGHT" disabled={!!editingCamp} />
          </Form.Item>
          <Form.Item
            name="banner_url"
            label="首屏活动海报图（建议尺寸 750×440，支持 jpg/png/webp，≤5MB）"
          >
            <Input
              placeholder="点击右侧上传，或粘贴图片链接（留空使用默认海报）"
              allowClear
              addonAfter={
                <label className="cursor-pointer text-[13px] font-medium text-[#E02424]">
                  {uploadingBanner ? "上传中..." : "本地上传"}
                  <input
                    type="file"
                    accept="image/*"
                    className="hidden"
                    disabled={uploadingBanner}
                    onChange={handleUploadBanner}
                  />
                </label>
              }
            />
          </Form.Item>
          {watchedBannerUrl && (
            <div className="mb-4 overflow-hidden rounded-xl border border-stone-200 bg-stone-50">
              <img
                src={watchedBannerUrl}
                alt="首屏海报预览"
                className="h-36 w-full object-cover"
              />
            </div>
          )}
          <Form.Item name="status" label="状态" rules={[{ required: true }]}>
            <Select
              options={[
                { value: "ACTIVE", label: "启用中（ACTIVE）" },
                { value: "DISABLED", label: "已停用（DISABLED）" },
              ]}
            />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
