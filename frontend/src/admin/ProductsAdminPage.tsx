import React, { useEffect, useState } from "react";
import {
  Button,
  Card,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Table,
  message,
} from "antd";
import { adminApi } from "../shared/api";
import { fenToYuan, yuanToFen } from "../shared/format";

interface ProductRow {
  id: number;
  sku_code: string;
  name: string;
  spec: string;
  retail_price: number;
  internal_settlement_price: number;
  stock: number;
  image_url?: string;
  status: string;
}

export default function ProductsAdminPage() {
  const [rows, setRows] = useState<ProductRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<ProductRow | null>(null);
  const [form] = Form.useForm();

  const load = async () => {
    setLoading(true);
    try {
      setRows(await adminApi.get<ProductRow[]>("/admin/products"));
    } catch (err) {
      message.error(err instanceof Error ? err.message : "加载失败");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const openModal = (row?: ProductRow) => {
    setEditing(row || null);
    if (row) {
      form.setFieldsValue({
        sku_code: row.sku_code,
        name: row.name,
        spec: row.spec,
        retail_price_yuan: Number(fenToYuan(row.retail_price)),
        settlement_price_yuan: Number(fenToYuan(row.internal_settlement_price)),
        stock: row.stock,
        image_url: row.image_url || "",
        status: row.status,
      });
    } else {
      form.resetFields();
      form.setFieldsValue({ status: "ON", stock: 100 });
    }
    setModalOpen(true);
  };

  const handleSave = async () => {
    const v = await form.validateFields();
    const payload = {
      sku_code: v.sku_code,
      name: v.name,
      spec: v.spec,
      retail_price: yuanToFen(v.retail_price_yuan),
      internal_settlement_price: yuanToFen(v.settlement_price_yuan),
      stock: v.stock,
      image_url: v.image_url || "",
      status: v.status,
    };
    try {
      if (editing) {
        await adminApi.put(`/admin/products/${editing.id}`, payload);
      } else {
        await adminApi.post("/admin/products", payload);
      }
      message.success("保存成功");
      setModalOpen(false);
      load();
    } catch (err) {
      message.error(err instanceof Error ? err.message : "保存失败");
    }
  };

  const handleUploadImage = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    const fd = new FormData();
    fd.append("file", file);
    try {
      const res = await adminApi.upload<{ url: string }>("/admin/uploads/image", fd);
      form.setFieldValue("image_url", res.url);
      message.success("图片上传成功");
    } catch (err) {
      message.error(err instanceof Error ? err.message : "上传失败");
    }
  };

  return (
    <Card
      title="基础单品（SKU）库"
      extra={
        <Button type="primary" onClick={() => openModal()}>
          新增单品
        </Button>
      }
    >
      <Table
        rowKey="id"
        loading={loading}
        dataSource={rows}
        scroll={{ x: 800 }}
        columns={[
          { title: "SKU 编码", dataIndex: "sku_code", width: 140 },
          { title: "名称", dataIndex: "name" },
          { title: "规格/包装", dataIndex: "spec" },
          {
            title: "参考零售价",
            dataIndex: "retail_price",
            render: (v: number) => `¥${fenToYuan(v)}`,
          },
          {
            title: "内部供货结算价",
            dataIndex: "internal_settlement_price",
            render: (v: number) => <span className="font-semibold text-[#181818]">¥{fenToYuan(v)}</span>,
          },
          { title: "当前库存", dataIndex: "stock", width: 100 },
          {
            title: "状态",
            dataIndex: "status",
            width: 80,
            render: (s: string) => (
              <span className={s === "ON" ? "text-[#181818]" : "text-[#6A6A6A]"}>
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
        title={editing ? "编辑单品" : "新增单品"}
        open={modalOpen}
        onCancel={() => setModalOpen(false)}
        onOk={handleSave}
      >
        <Form form={form} layout="vertical">
          <Form.Item name="sku_code" label="SKU 编码" rules={[{ required: true }]}>
            <Input placeholder="例如 FC-001" />
          </Form.Item>
          <Form.Item name="name" label="单品名称" rules={[{ required: true }]}>
            <Input />
          </Form.Item>
          <Form.Item name="spec" label="规格/包装" rules={[{ required: true }]}>
            <Input placeholder="例如 150g/盒" />
          </Form.Item>
          <div className="grid grid-cols-2 gap-3">
            <Form.Item name="retail_price_yuan" label="参考零售价（元）" rules={[{ required: true }]}>
              <InputNumber min={0} precision={2} className="w-full" />
            </Form.Item>
            <Form.Item name="settlement_price_yuan" label="内部供货结算价（元）" rules={[{ required: true }]}>
              <InputNumber min={0} precision={2} className="w-full" />
            </Form.Item>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Form.Item name="stock" label="库存数量" rules={[{ required: true }]}>
              <InputNumber min={0} precision={0} className="w-full" />
            </Form.Item>
            <Form.Item name="status" label="状态" rules={[{ required: true }]}>
              <Select options={[{ value: "ON", label: "上架" }, { value: "OFF", label: "下架" }]} />
            </Form.Item>
          </div>
          <Form.Item name="image_url" label="图片地址（或本地上传）">
            <Input
              addonAfter={
                <label className="cursor-pointer text-[13px] font-medium text-[#E02424]">
                  上传
                  <input type="file" accept="image/*" className="hidden" onChange={handleUploadImage} />
                </label>
              }
            />
          </Form.Item>
        </Form>
      </Modal>
    </Card>
  );
}
