import * as React from "react";

export type UserRole = "guard" | "admin";

export interface AuthSession {
  username: string;
  fullName: string;
  role: UserRole;
  shiftName: string;
  laneName: string;
}

export const DEMO_ACCOUNTS: Record<string, AuthSession & { password: string }> = {
  baove: {
    username: "baove",
    password: "123",
    fullName: "Nguyễn Văn Hùng",
    role: "guard",
    shiftName: "Ca Sáng (06:00 – 14:00)",
    laneName: "CỔNG RA B · ESP32 #02",
  },
  quanly: {
    username: "quanly",
    password: "123",
    fullName: "Nguyễn Hoàng",
    role: "admin",
    shiftName: "Quản trị hệ thống",
    laneName: "Toàn bãi 6 ô",
  },
};

export type AppRoute = "/login" | "/guard" | "/admin";

function normalizePathname(pathname: string): AppRoute {
  if (pathname.startsWith("/admin")) return "/admin";
  if (pathname.startsWith("/login")) return "/login";
  return "/guard";
}

export function useRoleRouter() {
  const [session, setSession] = React.useState<AuthSession | null>(() => {
    // Mặc định mở sẵn phiên bảo vệ ở Bước 1 để kiểm thử ngay màn hình /guard
    return DEMO_ACCOUNTS.baove;
  });

  const [route, setRoute] = React.useState<AppRoute>(() =>
    normalizePathname(window.location.pathname)
  );

  React.useEffect(() => {
    const onPopState = () => {
      setRoute(normalizePathname(window.location.pathname));
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  const navigate = React.useCallback((next: AppRoute) => {
    if (window.location.pathname !== next) {
      window.history.pushState({}, "", next);
    }
    setRoute(next);
  }, []);

  const login = React.useCallback(
    (username: string, password: string): string | null => {
      const key = username.trim().toLowerCase();
      const account = DEMO_ACCOUNTS[key];
      if (!account || account.password !== password.trim()) {
        return "Sai tên đăng nhập hoặc mật khẩu.";
      }
      const { password: _pw, ...cleanSession } = account;
      setSession(cleanSession);
      navigate(cleanSession.role === "admin" ? "/admin" : "/guard");
      return null;
    },
    [navigate]
  );

  const quickLoginAs = React.useCallback(
    (role: UserRole) => {
      const account = role === "admin" ? DEMO_ACCOUNTS.quanly : DEMO_ACCOUNTS.baove;
      const { password: _pw, ...cleanSession } = account;
      setSession(cleanSession);
      navigate(role === "admin" ? "/admin" : "/guard");
    },
    [navigate]
  );

  const logout = React.useCallback(() => {
    setSession(null);
    navigate("/login");
  }, [navigate]);

  return {
    route,
    session,
    navigate,
    login,
    quickLoginAs,
    logout,
  };
}
