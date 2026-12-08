import React, { useEffect, useState } from "react";
import {
  Button,
  Card,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  Table,
  message,
} from "antd";
import { adminApi } from "../shared/api";
import { SCENE_META, fenToYuan, yuanToFen } from "../shared/format";

interface ProductOption {
  id: number;
  name: string;
  spec: string;
  internal_settlement_price: number;
}

interface PackageRow {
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
  sort_order: number;
  status: string;
  available_stock: number;
  internal_settlement_cost: number;
  items: Array<{
    product_id: number;
    product_name: string;
    quantity: number;
    is_gift?: boolean;
    gift_note?: string;
  }>;
}

export default function PackagesAdminPage() {
  const [packages, setPackages] = useState<PackageRow[]>([]);
  const [products, setProducts] = useState<ProductOption[]>([]);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<PackageRow | null>(null);
  const [uploadingCover, setUploadingCover] = useState(false);
  const [form] = Form.useForm();
  const watchedCoverUrl: string = Form.useWatch("cover_image", form) || "";

  const watchedItems: Array<{ product_id?: number; quantity?: number }> =
    Form.useWatch("items", form) || [];

  const previewCostFen = watchedItems.reduce((sum, item) => {
    const p = products.find((x) => x.id === item?.product_id);
    return sum + (p ? p.internal_settlement_price * (item?.quantity || 0) : 0);
  }, 0);

  const load = async () => {
    setLoading(true);
    try {
      const [pkgs, prods] = await Promise.all([
        adminApi.get<PackageRow[]>("/admin/packages"),
        adminApi.get<ProductOption[]>("/admin/products"),
      ]);
      setPackages(pkgs);
      setProducts(prods);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载失败");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const openModal = (row?: PackageRow) => {
    setEditing(row || null);
    if (row) {
      form.setFieldsValue({
        scene: row.scene || "PRIVATE_FAMILY",
        title: row.title,
        subtitle: row.subtitle || "",
        cover_image: row.cover_image || "",
        detail_html: row.detail_html || "",
        original_price_yuan: Number(fenToYuan(row.original_price)),
        sale_price_yuan: Number(fenToYuan(row.sale_price)),
        gift_value_yuan: Number(fenToYuan(row.gift_value)),
        max_sales_limit: row.max_sales_limit ?? undefined,
        sort_order: row.sort_order,
        status: row.status,
        items: row.items.map((i) => ({
          product_id: i.product_id,
          quantity: i.quantity,
          is_gift: !!i.is_gift,
          gift_note: i.gift_note || "",
        })),
      });
    } else {
      form.resetFields();
      form.setFieldsValue({
        scene: "PRIVATE_FAMILY",
        status: "ON",
        sort_order: 100,
        gift_value_yuan: 0,
        items: products[0] ? [{ product_id: products[0].id, quantity: 1, is_gift: false }] : [],
      });
    }
    setModalOpen(true);
  };

  const handleUploadCover = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    setUploadingCover(true);
    try {
      const res = await adminApi.upload<{ url: string }>("/admin/uploads/image", fd);
      form.setFieldValue("cover_image", res.url);
      message.success("套餐封面图上传成功");
    } catch (err) {
      message.error(err instanceof Error ? err.message : "上传失败");
    } finally {
      setUploadingCover(false);
    }
  };

  const handleSave = async () => {
    const v = await form.validateFields();
    const payload = {
      scene: v.scene || "PRIVATE_FAMILY",
      title: v.title,
      subtitle: v.subtitle || "",
      cover_image: v.cover_image || "",
      detail_html: v.detail_html || "",
      original_price: yuanToFen(v.sale_price_yuan) + yuanToFen(v.gift_value_yuan || 0),
      sale_price: yuanToFen(v.sale_price_yuan),
      gift_value: yuanToFen(v.gift_value_yuan || 0),
      max_sales_limit: v.max_sales_limit || null,
      sort_order: v.sort_order || 0,
      status: v.status,
      items: v.items,
    };
    try {
      if (editing) {
        await adminApi.put(`/admin/packages/${editing.id}`, payload);
      } else {
        await adminApi.post("/admin/packages", payload);
      }
      message.success("保存成功");
      setModalOpen(false);
      load();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "保存失败");
    }
  };

  return (
    <Card
      title="组合套餐管理"
      extra={
        <Button type="primary" onClick={() => openModal()}>
          新增套餐
        </Button>
      }
    >
      <Table
        rowKey="id"
        loading={loading}
        dataSource={packages}
        scroll={{ x: 860 }}
        columns={[
          {
            title: "封面",
            dataIndex: "cover_image",
            width: 70,
            render: (url?: string) => (
              <img
                src={url || "/pkg-box.svg"}
                alt="封面"
                className="h-11 w-11 rounded-lg border border-stone-200 object-cover"
              />
            ),
          },
          {
            title: "场景",
            dataIndex: "scene",
            width: 104,
            render: (sc: string) => {
              const m = SCENE_META[sc];
              return (
                <span className="inline-block rounded-[8px] bg-[#F5F5F7] px-2.5 py-1 text-[13px] font-medium text-[#181818]">
                  {m?.short || sc}
                </span>
              );
            },
          },
          {
            title: "套餐名称",
            dataIndex: "title",
            width: 240,
            render: (t: string) => <span className="font-medium text-[#181818]">{t}</span>,
          },
          {
            title: "正装 / 赠品",
            width: 140,
            render: (_, r) => {
              const reg = r.items.filter((i) => !i.is_gift).reduce((s, i) => s + i.quantity, 0);
              const gift = r.items.filter((i) => i.is_gift).reduce((s, i) => s + i.quantity, 0);
              return (
                <div className="text-[13px]">
                  <div className="text-[#181818]">正装 {reg} 件</div>
                  <div className="text-[#6A6A6A]">赠品 {gift} 件</div>
                </div>
              );
            },
          },
          {
            title: "实付 / 赠品货值",
            width: 150,
            render: (_, r) => (
              <div className="text-[13px]">
                <div className="font-semibold text-[#E02424]">¥{fenToYuan(r.sale_price)}</div>
                <div className="text-[#6A6A6A]">赠 ¥{fenToYuan(r.gift_value)}</div>
              </div>
            ),
          },
          {
            title: "可售套数",
            width: 110,
            render: (_, r) => (
              <div className="text-[13px]">
                <div className="text-[#181818]">{r.available_stock} 套</div>
                {r.max_sales_limit && (
                  <div className="text-[12px] font-medium text-[#E02424]">限 {r.max_sales_limit} 席</div>
                )}
              </div>
            ),
          },
          {
            title: "状态",
            dataIndex: "status",
            width: 80,
            render: (s: string) => (
              <span
                className={`text-[13px] font-medium ${
                  s === "ON" ? "text-[#181818]" : "text-[#6A6A6A]"
                }`}
              >
                {s === "ON" ? "上架" : "下架"}
              </span>
            ),
          },
          {
            title: "操作",
            width: 80,
            render: (_, r) => (
              <Button
                type="link"
                size="small"
                className="row-secondary-action px-0 text-[#181818]"
                onClick={() => openModal(r)}
              >
                编辑
              </Button>
            ),
          },
        ]}
      />

      <Modal
        title={editing ? "编辑套餐" : "新增套餐"}
        width={620}
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        onOk={handleSave}
      >
        <Form form={form} layout="vertical">
          <Form.Item name="title" label="套餐标题" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="subtitle" label="副标题卖点">
            <Input />
          </Form.Item>
          <Form.Item
            name="cover_image"
            label="套餐封面图（建议正方形 400×400，支持 jpg/png/webp，≤5MB）"
          >
            <Input
              placeholder="点击右侧上传，或粘贴图片链接（留空使用默认图）"
              allowClear
              addonAfter={
                <label className="cursor-pointer text-[13px] font-medium text-[#E02424]">
                  {uploadingCover ? "上传中..." : "本地上传"}
                  <input
                    type="file"
                    accept="image/*"
                    className="hidden"
                    disabled={uploadingCover}
                    onChange={handleUploadCover}
                  />
                </label>
              }
            />
          </Form.Item>
          {watchedCoverUrl && (
            <div className="mb-3 flex items-center gap-3">
              <img
                src={watchedCoverUrl}
                alt="套餐封面预览"
                className="h-16 w-16 rounded-lg border border-stone-200 object-cover"
              />
              <span className="text-xs text-stone-400">H5 套餐卡片将展示此封面图</span>
            </div>
          )}
          <div className="grid grid-cols-2 gap-3">
            <Form.Item name="scene" label="适用场景" rules={[{ required: true }]}>
              <Select
                options={[
                  { value: "PRIVATE_FAMILY", label: "居家选物 / 社区拼单" },
                  { value: "WELLNESS_STORE", label: "家居陈列 / 零售门店" },
                  { value: "WHOLESALE", label: "经销商 / 二级批发商" },
                ]}
              />
            </Form.Item>
            <Form.Item name="max_sales_limit" label="限售席位（选填，如 3）">
              <InputNumber min={1} precision={0} className="w-full" placeholder="不限请留空" />
            </Form.Item>
          </div>
          <div className="grid grid-cols-3 gap-3">
            <Form.Item name="sale_price_yuan" label="正装实付原价（元）" rules={[{ required: true }]}>
              <InputNumber min={0.01} precision={2} className="w-full" />
            </Form.Item>
            <Form.Item name="gift_value_yuan" label="赠品货值（元）" rules={[{ required: true }]}>
              <InputNumber min={0} precision={2} className="w-full" />
            </Form.Item>
            <Form.Item name="status" label="上下架" rules={[{ required: true }]}>
              <Select options={[{ value: "ON", label: "上架" }, { value: "OFF", label: "下架" }]} />
            </Form.Item>
          </div>

          <div className="mb-2 flex items-center justify-between">
            <span className="font-medium">包含单品明细</span>
            <span className="text-xs font-semibold text-emerald-700">
              自动核算内部供货成本：¥{fenToYuan(previewCostFen)}
            </span>
          </div>
          <Form.List name="items">
            {(fields, { add, remove }) => (
              <div className="space-y-2">
                {fields.map(({ key, name }) => (
                  <Space key={key} align="baseline" className="flex w-full">
                    <Form.Item
                      name={[name, "product_id"]}
                      rules={[{ required: true, message: "请选择单品" }]}
                      className="mb-0 w-72"
                    >
                      <Select
                        placeholder="选择单品"
                        options={products.map((p) => ({
                          value: p.id,
                          label: `${p.name} (${p.spec}) - 结算¥${fenToYuan(p.internal_settlement_price)}`,
                        }))}
                      />
                    </Form.Item>
                    <Form.Item
                      name={[name, "is_gift"]}
                      className="mb-0 w-24"
                    >
                      <Select
                        options={[
                          { value: false, label: "正装" },
                          { value: true, label: "赠品" },
                        ]}
                      />
                    </Form.Item>
                    <Form.Item
                      name={[name, "quantity"]}
                      rules={[{ required: true }]}
                      className="mb-0 w-24"
                    >
                      <InputNumber min={1} max={999} addonBefore="×" />
                    </Form.Item>
                    <Button danger type="link" onClick={() => remove(name)}>
                      删除
                    </Button>
                  </Space>
                ))}
                <Button type="dashed" block onClick={() => add({ quantity: 1 })}>
                  + 添加单品
                </Button>
              </div>
            )}
          </Form.List>

          <Form.Item name="detail_html" label="套餐详情介绍（支持简单 HTML）" className="mt-3">
            <Input.TextArea rows={3} />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  );
}
