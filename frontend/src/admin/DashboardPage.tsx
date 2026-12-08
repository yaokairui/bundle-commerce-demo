import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { App, Button, Card, Col, Row, Table } from "antd";
import { adminApi } from "../shared/api";
import { fenToYuan, formatDateTime } from "../shared/format";
import type { AdminUser } from "./AdminApp";

interface DashboardData {
  today_order_count: number;
  today_gmv_fen: number;
  pending_ship_count: number;
  pending_review_count: number;
  overdue_threshold_hours: number;
  overdue_orders: Array<{
    order_no: string;
    receiver_name: string;
    receiver_phone: string;
    pay_amount: number;
    paid_at: string;
  }>;
}

export default function DashboardPage({ user }: { user: AdminUser }) {
  const { message } = App.useApp();
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const navigate = useNavigate();
  const isAdmin = user.role === "admin";
  const statsLayout = isAdmin ? { xs: 12, sm: 12, lg: 6 } : { xs: 12, sm: 8, lg: 8 };

  useEffect(() => {
    adminApi
      .get<DashboardData>("/admin/dashboard")
      .then(setData)
      .catch((err) => message.error(err.message))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="space-y-6">
      <Row gutter={[16, 16]}>
        {isAdmin && (
          <Col {...statsLayout}>
            <button
              type="button"
              onClick={() => navigate("/admin/orders?status=PAY_REVIEW")}
              className="h-full w-full rounded-[20px] bg-[#E02424] p-4 text-left text-white transition hover:bg-[#C91F1F] md:p-6"
            >
              <div className="text-[14px] font-medium">待核收订单</div>
              <div className="mt-3 flex items-baseline gap-1.5">
                <span className="text-[36px] font-bold leading-none">
                  {data?.pending_review_count ?? 0}
                </span>
                <span className="text-[14px]">单</span>
              </div>
            </button>
          </Col>
        )}
        <Col {...statsLayout} xs={isAdmin ? 12 : 24}>
          <button
            type="button"
            onClick={() => navigate("/admin/orders?status=PAID")}
            className="h-full w-full rounded-[20px] bg-white p-4 text-left transition hover:bg-[#FAFAFC] md:p-6"
          >
            <div className="text-[14px] text-[#6A6A6A]">待发货订单</div>
            <div className="mt-3 flex items-baseline gap-1.5">
              <span className="text-[36px] font-bold leading-none text-[#E02424]">
                {data?.pending_ship_count ?? 0}
              </span>
              <span className="text-[14px] text-[#6A6A6A]">单</span>
            </div>
          </button>
        </Col>

        <Col {...statsLayout}>
          <div className="h-full rounded-[20px] bg-white p-4 md:p-6">
            <div className="text-[14px] text-[#6A6A6A]">今日已付款</div>
            <div className="mt-3 flex items-baseline gap-1.5">
              <span className="text-[36px] font-bold leading-none text-[#181818]">
                {data?.today_order_count ?? 0}
              </span>
              <span className="text-[14px] text-[#6A6A6A]">单</span>
            </div>
          </div>
        </Col>

        <Col {...statsLayout}>
          <div className="h-full rounded-[20px] bg-white p-4 md:p-6">
            <div className="text-[14px] text-[#6A6A6A]">
              {isAdmin ? "今日成交额" : "今日订单金额"}
            </div>
            <div className="mt-3 flex items-baseline gap-1">
              <span className="text-[18px] font-semibold text-[#181818]">¥</span>
              <span className="break-all text-[clamp(1.25rem,4vw,2.25rem)] font-bold leading-none text-[#181818]">
                {fenToYuan(data?.today_gmv_fen)}
              </span>
            </div>
          </div>
        </Col>
      </Row>

      <Card
        title={`超时未发货（超 ${data?.overdue_threshold_hours ?? 4} 小时）`}
        extra={
          <Button type="primary" onClick={() => navigate("/admin/orders?status=PAID")}>
            处理待发货
          </Button>
        }
      >
        <Table
          rowKey="order_no"
          loading={loading}
          scroll={{ x: 560 }}
          pagination={false}
          dataSource={data?.overdue_orders || []}
          locale={{ emptyText: "当前无超时未发货订单" }}
          columns={[
            { title: "订单号", dataIndex: "order_no", width: 200 },
            { title: "收货人", dataIndex: "receiver_name", width: 100 },
            { title: "手机号", dataIndex: "receiver_phone", width: 130 },
            {
              title: "实付",
              dataIndex: "pay_amount",
              width: 110,
              render: (v: number) => (
                <span className="font-semibold text-[#E02424]">¥{fenToYuan(v)}</span>
              ),
            },
            {
              title: "付款时间",
              dataIndex: "paid_at",
              render: (v: string) => <span className="text-[#6A6A6A]">{formatDateTime(v)}</span>,
            },
            {
              title: "操作",
              width: 96,
              render: (_, record) => (
                <Button
                  type="link"
                  size="small"
                  className="px-0 text-[#E02424]"
                  onClick={() => navigate(`/admin/orders?orderNo=${record.order_no}`)}
                >
                  去发货
                </Button>
              ),
            },
          ]}
        />
      </Card>
    </div>
  );
}
