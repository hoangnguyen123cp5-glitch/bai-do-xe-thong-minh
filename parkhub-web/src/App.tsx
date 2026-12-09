import * as React from "react";
import { LoginPage } from "@/components/LoginPage";
import { AdminScreen } from "@/components/admin/AdminScreen";
import { GuardScreen } from "@/components/guard/GuardScreen";
import { DEMO_ACCOUNTS, useRoleRouter } from "@/lib/authRouter";

export function App() {
  const { route, session, navigate, login, quickLoginAs, logout } =
    useRoleRouter();

  // Màn hình đăng nhập chung, tự động điều hướng theo role (/guard hoặc /admin)
  if (route === "/login" || !session) {
    return <LoginPage onLogin={login} onQuickLogin={quickLoginAs} />;
  }

  // Trang quản lý tổng (/admin) — chỉ tài khoản quản lý
  if (route === "/admin" && session.role === "admin") {
    return (
      <AdminScreen
        session={session}
        onOpenGuard={() => navigate("/guard")}
        onLogout={() => {
          logout();
          navigate("/login");
        }}
      />
    );
  }

  // Mặc định /guard — dùng layout riêng hoàn toàn cho chốt bảo vệ
  // Quản lý mở /guard: giữ đúng tên người thao tác để nhật ký không ghi nhầm cho bảo vệ
  const guardSession =
    session.role === "guard"
      ? session
      : { ...session, laneName: DEMO_ACCOUNTS.baove.laneName, shiftName: "Quản lý trực thay" };

  return (
    <GuardScreen
      session={guardSession}
      onLogout={() => {
        logout();
        navigate("/login");
      }}
    />
  );
}

export default App;
