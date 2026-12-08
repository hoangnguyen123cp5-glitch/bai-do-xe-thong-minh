import * as React from "react";
import { KeyRound, ShieldCheck, UserCheck } from "lucide-react";
import { type UserRole } from "@/lib/authRouter";

export interface LoginPageProps {
  onLogin: (username: string, password: string) => string | null;
  onQuickLogin: (role: UserRole) => void;
}

export function LoginPage({ onLogin, onQuickLogin }: LoginPageProps) {
  const [username, setUsername] = React.useState("baove");
  const [password, setPassword] = React.useState("123");
  const [error, setError] = React.useState<string | null>(null);

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    const err = onLogin(username, password);
    setError(err);
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#FAF7F8] px-4 py-10 text-[#1F1A1C]">
      <div className="w-full max-w-md rounded-[8px] border border-[#ECE6E8] bg-[#FFFFFF] p-7">
        <div>
          <p className="text-sm font-bold tracking-[-0.02em] text-[#E11D48]">
            ParkHub
          </p>
          <h1 className="mt-2 text-2xl font-bold tracking-[-0.02em] text-[#1F1A1C]">
            Đăng nhập hệ thống bãi đỗ xe
          </h1>
          <p className="mt-1.5 text-sm text-[#6B6266]">
            Hệ thống tự động điều hướng tới màn hình chốt cổng (<code className="font-mono">/guard</code>) hoặc bàn quản lý (<code className="font-mono">/admin</code>) theo tài khoản.
          </p>
        </div>

        <form onSubmit={handleSubmit} className="mt-6 space-y-4">
          <div>
            <label
              htmlFor="login-username"
              className="block text-sm font-semibold text-[#1F1A1C]"
            >
              Tên đăng nhập
            </label>
            <input
              id="login-username"
              type="text"
              value={username}
              onChange={(e) => {
                setUsername(e.target.value);
                setError(null);
              }}
              autoComplete="username"
              className="mt-1.5 h-12 w-full rounded-[8px] border border-[#CFC5C9] bg-[#FFFFFF] px-3.5 text-base text-[#1F1A1C]"
            />
          </div>

          <div>
            <label
              htmlFor="login-password"
              className="block text-sm font-semibold text-[#1F1A1C]"
            >
              Mật khẩu
            </label>
            <input
              id="login-password"
              type="password"
              value={password}
              onChange={(e) => {
                setPassword(e.target.value);
                setError(null);
              }}
              autoComplete="current-password"
              className="mt-1.5 h-12 w-full rounded-[8px] border border-[#CFC5C9] bg-[#FFFFFF] px-3.5 text-base text-[#1F1A1C]"
            />
          </div>

          {error && (
            <p
              role="alert"
              className="rounded-[8px] border border-[#DC2626] bg-[#FFFFFF] px-3.5 py-2.5 text-sm font-semibold text-[#DC2626]"
            >
              {error}
            </p>
          )}

          <button
            type="submit"
            className="inline-flex min-h-[52px] w-full items-center justify-center gap-2 rounded-[8px] border border-[#1F1A1C] bg-[#1F1A1C] px-4 text-base font-semibold text-[#FFFFFF]"
          >
            <KeyRound className="h-4 w-4" />
            Đăng nhập
          </button>
        </form>

        <div className="mt-6 border-t border-[#ECE6E8] pt-5">
          <p className="text-xs font-semibold uppercase tracking-[0.06em] text-[#6B6266]">
            Chọn nhanh vai trò để kiểm thử
          </p>
          <div className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            <button
              type="button"
              onClick={() => onQuickLogin("guard")}
              className="flex min-h-[52px] items-center justify-center gap-2 rounded-[8px] border-2 border-[#16A34A] bg-[#FFFFFF] px-3 text-sm font-bold text-[#16A34A]"
            >
              <ShieldCheck className="h-4 w-4" />
              Bảo vệ (/guard)
            </button>
            <button
              type="button"
              onClick={() => onQuickLogin("admin")}
              className="flex min-h-[52px] items-center justify-center gap-2 rounded-[8px] border border-[#CFC5C9] bg-[#FAF7F8] px-3 text-sm font-semibold text-[#1F1A1C]"
            >
              <UserCheck className="h-4 w-4" />
              Quản lý (/admin)
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
