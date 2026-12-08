import React, { useEffect, useRef, useState } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { App as AntApp, ConfigProvider, Drawer, Menu } from "antd";
import zhCN from "antd/locale/zh_CN";
import {
  Box,
  ChartBar,
  ChevronRight,
  Layers,
  Link as LinkIcon,
  Logout,
  Menu as MenuIcon,
  Settings,
  ShoppingBag,
} from "reicon-react";
import { ADMIN_TOKEN_KEY, ADMIN_USER_KEY, adminApi } from "../shared/api";
import { ReIcon } from "../shared/Icon";
import AdminLoginPage from "./AdminLoginPage";
import DashboardPage from "./DashboardPage";
import OrdersAdminPage from "./OrdersAdminPage";
import ProductsAdminPage from "./ProductsAdminPage";
import PackagesAdminPage from "./PackagesAdminPage";
import SalesLinksPage from "./SalesLinksPage";
import SystemSettingsPage from "./SystemSettingsPage";

export interface AdminUser {
  id: number;
  username: string;
  display_name: string;
  role: "admin" | "shipper";
}

interface NavGroup {
  key: string;
  label: string;
  icon: React.ComponentType<{ size?: number | string; color?: string; weight?: "Outline" | "Filled" }>;
  path?: string;
  children?: Array<{ key: string; label: string; path: string }>;
}

interface Point {
  x: number;
  y: number;
}

/** 叉积法判断点 p 是否在三角形 (a, b, c) 内部（安全三角区判断） */
function isPointInTriangle(p: Point, a: Point, b: Point, c: Point): boolean {
  const sign = (p1: Point, p2: Point, p3: Point) =>
    (p1.x - p3.x) * (p2.y - p3.y) - (p2.x - p3.x) * (p1.y - p3.y);
  const d1 = sign(p, a, b);
  const d2 = sign(p, b, c);
  const d3 = sign(p, c, a);
  const hasNeg = d1 < 0 || d2 < 0 || d3 < 0;
  const hasPos = d1 > 0 || d2 > 0 || d3 > 0;
  return !(hasNeg && hasPos);
}

const ANT_THEME = {
  token: {
    colorPrimary: "#E02424",
    colorLink: "#181818",
    colorLinkHover: "#E02424",
    colorText: "#181818",
    colorTextSecondary: "#6A6A6A",
    colorBgLayout: "#F5F5F7",
    borderRadius: 12,
    fontFamily: '"Geist", -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif',
  },
};

const PAGE_TITLES: Record<string, string> = {
  "/admin/dashboard": "工作台",
  "/admin/orders": "订单与发货",
  "/admin/packages": "组合套餐",
  "/admin/products": "单品 SKU 库",
  "/admin/sales": "销售链接与海报",
  "/admin/settings": "系统设置",
};

function AdminProviders({ children }: { children: React.ReactNode }) {
  return (
    <ConfigProvider locale={zhCN} theme={ANT_THEME}>
      <AntApp component={false}>{children}</AntApp>
    </ConfigProvider>
  );
}

export default function AdminApp() {
  const [user, setUser] = useState<AdminUser | null>(() => {
    try {
      const raw = localStorage.getItem(ADMIN_USER_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  });
  const [checked, setChecked] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);

  // 桌面端多级菜单状态（开启延时、关闭延时、安全三角区）
  const [openSubKey, setOpenSubKey] = useState<string | null>(null);
  const [subTop, setSubTop] = useState<number>(80);
  const openTimerRef = useRef<number | null>(null);
  const closeTimerRef = useRef<number | null>(null);
  const lastMouseRef = useRef<Point>({ x: 0, y: 0 });
  const submenuRef = useRef<HTMLDivElement | null>(null);

  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    const token = localStorage.getItem(ADMIN_TOKEN_KEY);
    if (!token) {
      setUser(null);
      setChecked(true);
      return;
    }
    adminApi
      .get<AdminUser>("/admin/auth/me")
      .then((u) => {
        setUser(u);
        localStorage.setItem(ADMIN_USER_KEY, JSON.stringify(u));
      })
      .catch(() => {
        localStorage.removeItem(ADMIN_TOKEN_KEY);
        localStorage.removeItem(ADMIN_USER_KEY);
        setUser(null);
      })
      .finally(() => setChecked(true));
  }, []);

  const clearTimers = () => {
    if (openTimerRef.current) window.clearTimeout(openTimerRef.current);
    if (closeTimerRef.current) window.clearTimeout(closeTimerRef.current);
    openTimerRef.current = null;
    closeTimerRef.current = null;
  };

  const handleParentEnter = (group: NavGroup, e: React.MouseEvent<HTMLDivElement>) => {
    const curr: Point = { x: e.clientX, y: e.clientY };

    if (openSubKey && openSubKey !== group.key && submenuRef.current) {
      const rect = submenuRef.current.getBoundingClientRect();
      const topLeft: Point = { x: rect.left, y: rect.top };
      const bottomLeft: Point = { x: rect.left, y: rect.bottom };
      if (isPointInTriangle(curr, lastMouseRef.current, topLeft, bottomLeft)) {
        lastMouseRef.current = curr;
        return;
      }
    }
    lastMouseRef.current = curr;
    clearTimers();

    if (!group.children?.length) {
      closeTimerRef.current = window.setTimeout(() => setOpenSubKey(null), 180);
      return;
    }

    const rect = e.currentTarget.getBoundingClientRect();
    openTimerRef.current = window.setTimeout(() => {
      setSubTop(rect.top);
      setOpenSubKey(group.key);
    }, 100);
  };

  const handleNavLeave = () => {
    clearTimers();
    closeTimerRef.current = window.setTimeout(() => setOpenSubKey(null), 220);
  };

  const handleLogout = () => {
    localStorage.removeItem(ADMIN_TOKEN_KEY);
    localStorage.removeItem(ADMIN_USER_KEY);
    setUser(null);
    navigate("/admin/login");
  };

  if (!checked) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F5F5F7] text-[14px] text-[#6A6A6A]">
        验证中...
      </div>
    );
  }

  const isLoginPage = location.pathname === "/admin/login";
  if (!user && !isLoginPage) {
    return (
      <Navigate
        to="/admin/login"
        replace
        state={{ returnTo: location.pathname + location.search }}
      />
    );
  }
  if (user && isLoginPage) {
    return <Navigate to="/admin/dashboard" replace />;
  }

  if (!user) {
    return (
      <AdminProviders>
        <Routes>
          <Route
            path="login"
            element={
              <AdminLoginPage
                onSuccess={(u) => {
                  setUser(u);
                  const returnTo = location.state?.returnTo;
                  navigate(
                    typeof returnTo === "string" && returnTo.startsWith("/admin/")
                      ? returnTo
                      : "/admin/dashboard",
                    { replace: true }
                  );
                }}
              />
            }
          />
          <Route path="*" element={<Navigate to="/admin/login" replace />} />
        </Routes>
      </AdminProviders>
    );
  }

  const navGroups: NavGroup[] = [
    { key: "dashboard", label: "工作台", icon: ChartBar, path: "/admin/dashboard" },
    {
      key: "orders",
      label: "订单发货",
      icon: ShoppingBag,
      path: "/admin/orders",
      children: [
        { key: "orders-all", label: "全部订单", path: "/admin/orders" },
        ...(user.role === "admin"
          ? [{ key: "orders-pay-review", label: "待核收订单", path: "/admin/orders?status=PAY_REVIEW" }]
          : []),
        { key: "orders-paid", label: "待发货订单", path: "/admin/orders?status=PAID" },
        { key: "orders-shipped", label: "已发货订单", path: "/admin/orders?status=SHIPPED" },
      ],
    },
    ...(user.role === "admin"
      ? [
          {
            key: "catalog",
            label: "货盘与套餐",
            icon: Layers,
            path: "/admin/packages",
            children: [
              { key: "packages", label: "组合套餐", path: "/admin/packages" },
              { key: "products", label: "单品 SKU 库", path: "/admin/products" },
            ],
          },
          { key: "sales", label: "销售链接", icon: LinkIcon, path: "/admin/sales" },
          { key: "settings", label: "系统设置", icon: Settings, path: "/admin/settings" },
        ]
      : []),
  ];

  const activeSubGroup = navGroups.find((g) => g.key === openSubKey && g.children?.length);

  const mobileMenuItems = [
    { key: "/admin/dashboard", icon: <ReIcon icon={ChartBar} />, label: "工作台" },
    { key: "/admin/orders", icon: <ReIcon icon={ShoppingBag} />, label: "订单发货" },
    ...(user.role === "admin"
      ? [
          { key: "/admin/packages", icon: <ReIcon icon={Layers} />, label: "组合套餐" },
          { key: "/admin/products", icon: <ReIcon icon={Box} />, label: "单品 SKU 库" },
          { key: "/admin/sales", icon: <ReIcon icon={LinkIcon} />, label: "销售链接" },
          { key: "/admin/settings", icon: <ReIcon icon={Settings} />, label: "系统设置" },
        ]
      : []),
  ];

  const currentTitle = PAGE_TITLES[location.pathname] || "方寸集物后台";

  return (
    <AdminProviders>
      <div className="admin-shell flex min-h-screen w-full bg-[#F5F5F7]">
        {/* 桌面端固定左侧吸顶侧边栏 */}
        <aside
          onMouseLeave={handleNavLeave}
          onMouseMove={(e) => {
            lastMouseRef.current = { x: e.clientX, y: e.clientY };
          }}
          className="sticky top-0 z-30 hidden h-screen w-[240px] shrink-0 flex-col border-r border-[#EBEBEB] bg-white md:flex"
        >
          <div className="flex h-16 items-center px-6">
            <span className="text-[18px] font-semibold tracking-tight text-[#181818]">
              方寸集物后台
            </span>
          </div>

          <nav className="flex-1 space-y-1.5 px-3 py-4">
            {navGroups.map((group) => {
              const isActive =
                (group.path && location.pathname === group.path) ||
                Boolean(group.children?.some((c) => location.pathname === c.path.split("?")[0]));
              return (
                <div
                  key={group.key}
                  onMouseEnter={(e) => handleParentEnter(group, e)}
                  onClick={() => group.path && navigate(group.path)}
                  className={`flex h-11 cursor-pointer items-center justify-between rounded-[12px] px-3 text-[14px] transition ${
                    isActive
                      ? "bg-[#181818] font-semibold text-white"
                      : "font-medium text-[#6A6A6A] hover:bg-[#F5F5F7] hover:text-[#181818]"
                  }`}
                >
                  <span className="flex items-center gap-2.5">
                    <ReIcon icon={group.icon} color={isActive ? "#FFFFFF" : "currentColor"} />
                    <span>{group.label}</span>
                  </span>
                  {group.children && (
                    <ReIcon icon={ChevronRight} color={isActive ? "#FFFFFF" : "#6A6A6A"} />
                  )}
                </div>
              );
            })}
          </nav>

          {/* 侧边栏底部账号区 */}
          <div className="border-t border-[#F0F0F2] p-4">
            <div className="flex items-center justify-between px-2">
              <div className="min-w-0">
                <div className="truncate text-[14px] font-medium text-[#181818]">
                  {user.display_name}
                </div>
                <div className="text-[12px] text-[#6A6A6A]">
                  {user.role === "admin" ? "管理员" : "发货员"}
                </div>
              </div>
              <button
                type="button"
                title="退出登录"
                onClick={handleLogout}
                className="flex h-9 w-9 items-center justify-center rounded-[10px] text-[#6A6A6A] transition hover:bg-[#F5F5F7] hover:text-[#181818]"
              >
                <ReIcon icon={Logout} />
              </button>
            </div>
          </div>

          {/* 悬浮二级子菜单（安全三角区保护） */}
          {activeSubGroup && (
            <div
              ref={submenuRef}
              onMouseEnter={clearTimers}
              onMouseLeave={handleNavLeave}
              style={{ top: subTop }}
              className="fixed left-[232px] z-50 w-[184px] rounded-[16px] border border-[#EBEBEB] bg-white p-2"
            >
              {activeSubGroup.children!.map((item) => {
                const subActive =
                  location.pathname + location.search === item.path ||
                  (item.path === "/admin/orders" &&
                    location.pathname === "/admin/orders" &&
                    !location.search);
                return (
                  <button
                    key={item.key}
                    type="button"
                    onClick={() => {
                      navigate(item.path);
                      setOpenSubKey(null);
                    }}
                    className={`flex h-10 w-full items-center rounded-[10px] px-3 text-left text-[14px] transition ${
                      subActive
                        ? "bg-[#F5F5F7] font-semibold text-[#181818]"
                        : "text-[#6A6A6A] hover:bg-[#F5F5F7] hover:text-[#181818]"
                    }`}
                  >
                    {item.label}
                  </button>
                );
              })}
            </div>
          )}
        </aside>

        {/* 右侧主体区域 */}
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-20 flex h-16 items-center justify-between border-b border-[#EBEBEB] bg-white/95 px-4 backdrop-blur md:px-8">
            <div className="flex items-center gap-3">
              <button
                type="button"
                onClick={() => setDrawerOpen(true)}
                aria-label="打开导航"
                className="rounded-[10px] p-1.5 text-[#181818] hover:bg-[#F5F5F7] md:hidden"
              >
                <ReIcon icon={MenuIcon} />
              </button>
              <h1 className="text-[18px] font-semibold text-[#181818]">{currentTitle}</h1>
            </div>

            <div className="flex items-center gap-3">
              <a
                href="/customer-buy?liveId=DOUBLE12"
                target="_blank"
                rel="noreferrer"
                className="inline-flex h-9 items-center rounded-[40px] bg-[#F5F5F7] px-4 text-[14px] font-medium text-[#181818] transition hover:bg-[#EAEAEF]"
              >
                预览 H5 商城
              </a>
              <button
                type="button"
                onClick={handleLogout}
                className="inline-flex h-9 items-center gap-1 rounded-[40px] bg-[#F5F5F7] px-3 text-[14px] text-[#6A6A6A] md:hidden"
              >
                <ReIcon icon={Logout} />
                <span>退出</span>
              </button>
            </div>
          </header>

          <main className="mx-auto w-full max-w-[1280px] flex-1 p-4 md:p-8">
            <Routes>
              <Route path="dashboard" element={<DashboardPage user={user} />} />
              <Route path="orders" element={<OrdersAdminPage user={user} />} />
              {user.role === "admin" && (
                <>
                  <Route path="products" element={<ProductsAdminPage />} />
                  <Route path="packages" element={<PackagesAdminPage />} />
                  <Route path="sales" element={<SalesLinksPage />} />
                  <Route path="settings" element={<SystemSettingsPage />} />
                </>
              )}
              <Route path="*" element={<Navigate to="/admin/dashboard" replace />} />
            </Routes>
          </main>
        </div>

        {/* 移动端抽屉导航 */}
        <Drawer
          title="方寸集物后台"
          placement="left"
          width={240}
          open={drawerOpen}
          onClose={() => setDrawerOpen(false)}
          styles={{ body: { padding: 8 } }}
        >
          <Menu
            mode="inline"
            selectedKeys={[location.pathname]}
            items={mobileMenuItems}
            onClick={({ key }) => {
              navigate(key);
              setDrawerOpen(false);
            }}
            className="border-r-0"
          />
        </Drawer>
      </div>
    </AdminProviders>
  );
}
