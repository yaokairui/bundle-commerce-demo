import React, { useState } from "react";
import { App, Button, Form, Input } from "antd";
import { ADMIN_TOKEN_KEY, ADMIN_USER_KEY, adminApi } from "../shared/api";
import type { AdminUser } from "./AdminApp";

interface Props {
  onSuccess: (user: AdminUser) => void;
}

export default function AdminLoginPage({ onSuccess }: Props) {
  const { message } = App.useApp();
  const [loading, setLoading] = useState(false);

  const onFinish = async (values: { username: string; password: string }) => {
    setLoading(true);
    try {
      const resp = await adminApi.post<{ token: string; user: AdminUser }>(
        "/admin/auth/login",
        values
      );
      localStorage.setItem(ADMIN_TOKEN_KEY, resp.token);
      localStorage.setItem(ADMIN_USER_KEY, JSON.stringify(resp.user));
      message.success("登录成功");
      onSuccess(resp.user);
    } catch (err) {
      message.error(err instanceof Error ? err.message : "登录失败");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#F5F5F7] p-6">
      <div className="w-full max-w-sm rounded-[24px] bg-white p-8">
        <h1 className="mb-8 text-center text-[18px] font-semibold text-[#181818]">管理后台登录</h1>

        <Form layout="vertical" onFinish={onFinish} initialValues={{ username: "admin" }}>
          <Form.Item name="username" label="账号" rules={[{ required: true, message: "请输入账号" }]}>
            <Input placeholder="admin / shipper" size="large" />
          </Form.Item>
          <Form.Item name="password" label="密码" rules={[{ required: true, message: "请输入密码" }]}>
            <Input.Password placeholder="密码" size="large" />
          </Form.Item>
          <Button
            type="primary"
            htmlType="submit"
            loading={loading}
            block
            size="large"
            className="mt-2 h-11 rounded-[40px]"
          >
            登录
          </Button>
        </Form>
      </div>
    </div>
  );
}
