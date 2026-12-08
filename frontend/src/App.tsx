import React, { Suspense, lazy } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import CustomerBuyPage from "./h5/CustomerBuyPage";
import OrdersPage from "./h5/OrdersPage";

// 管理后台按路由懒加载，不把 Ant Design 打进 H5 首屏
const AdminApp = lazy(() => import("./admin/AdminApp"));

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/customer-buy" replace />} />
      <Route path="/customer-buy" element={<CustomerBuyPage />} />
      <Route path="/orders" element={<OrdersPage />} />
      <Route
        path="/admin/*"
        element={
          <Suspense
            fallback={
              <div className="flex min-h-screen items-center justify-center text-stone-500">
                正在加载管理后台...
              </div>
            }
          >
            <AdminApp />
          </Suspense>
        }
      />
      <Route path="*" element={<Navigate to="/customer-buy" replace />} />
    </Routes>
  );
}
