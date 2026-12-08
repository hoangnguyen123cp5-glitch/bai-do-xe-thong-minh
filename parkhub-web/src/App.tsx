import * as React from "react";
import { LoginPage } from "@/components/LoginPage";
import { GuardScreen } from "@/components/guard/GuardScreen";
import { DEMO_ACCOUNTS, useRoleRouter } from "@/lib/authRouter";

export function App() {
  const { route, session, navigate, login, quickLoginAs, logout } =
    useRoleRouter();

  // Màn hình đăng nhập chung, tự động điều hướng theo role (/guard hoặc /admin)
  if (route === "/login" || !session) {
    return <LoginPage onLogin={login} onQuickLogin={quickLoginAs} />;
  }

  // Bước 1: Chưa dựng /admin (chỉ để màn giữ chỗ đúng định tuyến vai trò)
  if (route === "/admin") {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#FAF7F8] px-4 text-[#1F1A1C]">
        <div className="max-w-lg rounded-[8px] border border-[#ECE6E8] bg-[#FFFFFF] p-7 text-center">
          <p className="text-xs font-bold uppercase tracking-[0.08em] text-[#E11D48]">
            /admin · {session.fullName}
          </p>
          <h1 className="mt-2 text-xl font-bold text-[#1F1A1C]">
            Màn hình Quản lý sẽ dựng ở Bước 2
          </h1>
          <p className="mt-2 text-sm text-[#6B6266]">
            Bước 1 hiện triển khai hệ thống token chung, đăng nhập theo vai trò và toàn bộ màn hình chốt bảo vệ (<code className="font-mono">/guard</code>) với 3 kịch bản cùng các giao diện ngoại lệ.
          </p>
          <div className="mt-6 flex flex-wrap items-center justify-center gap-3">
            <button
              type="button"
              onClick={() => quickLoginAs("guard")}
              className="min-h-[44px] rounded-[8px] border-2 border-[#16A34A] bg-[#16A34A] px-4 text-sm font-bold text-[#FFFFFF]"
            >
              Chuyển sang màn hình Bảo vệ (/guard)
            </button>
            <button
              type="button"
              onClick={logout}
              className="min-h-[44px] rounded-[8px] border border-[#CFC5C9] bg-[#FFFFFF] px-4 text-sm font-semibold text-[#1F1A1C]"
            >
              Về trang Đăng nhập
            </button>
          </div>
        </div>
      </div>
    );
  }

  // Mặc định /guard — dùng layout riêng hoàn toàn cho chốt bảo vệ
  const guardSession =
    session.role === "guard" ? session : DEMO_ACCOUNTS.baove;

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
