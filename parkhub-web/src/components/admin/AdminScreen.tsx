import * as React from "react";
import { LogOut, MonitorSmartphone, Search, X } from "lucide-react";
import { type AuthSession } from "@/lib/authRouter";
import { type AdminSummary, usePolling } from "@/lib/adminApi";
import { cn } from "@/lib/utils";
import { AdminEvents } from "./AdminEvents";
import { AdminOverview } from "./AdminOverview";
import { AdminSettings } from "./AdminSettings";
import { AdminShifts } from "./AdminShifts";
import { ErrorBanner, SkeletonRows } from "./AdminShared";
import { AdminVisits } from "./AdminVisits";

type TabId = "overview" | "visits" | "events" | "shifts" | "settings";

const TABS: { id: TabId; label: string }[] = [
  { id: "overview", label: "TỔNG QUAN" },
  { id: "visits", label: "LƯỢT XE" },
  { id: "events", label: "NHẬT KÝ" },
  { id: "shifts", label: "CA TRỰC" },
  { id: "settings", label: "CẤU HÌNH" },
];

export interface AdminScreenProps {
  session: AuthSession;
  onLogout: () => void;
  onOpenGuard: () => void;
}

export function AdminScreen({ session, onLogout, onOpenGuard }: AdminScreenProps) {
  const [tab, setTab] = React.useState<TabId>("overview");
  const [search, setSearch] = React.useState("");
  const summary = usePolling<AdminSummary>("/api/admin/summary", tab === "overview" ? 2000 : 15000);
  const initials = session.fullName
    .split(" ")
    .filter(Boolean)
    .slice(-2)
    .map((w) => w[0])
    .join("")
    .toUpperCase();
  const holds = summary.data?.holds.length ?? 0;

  return (
    <div className="min-h-screen bg-[#FAF7F8] pb-10 text-[#1F1A1C]">
      <div className="sticky top-0 z-30 bg-[#FAF7F8] px-4 pt-2 sm:px-6">
        <header className="mx-auto max-w-7xl rounded-[8px] border border-[#ECE6E8] bg-[#FFFFFF] shadow-nav">
          <div className="flex min-h-[58px] flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 sm:px-5 lg:flex-nowrap">
            <button
              type="button"
              onClick={() => setTab("overview")}
              className="shrink-0 text-[19px] font-bold tracking-[-0.02em] text-[#E11D48]"
            >
              ParkHub
            </button>
            <nav aria-label="Điều hướng quản lý" className="order-3 flex w-full items-center gap-1 overflow-x-auto no-scrollbar lg:order-2 lg:w-auto">
              {TABS.map((t) => {
                const active = t.id === tab;
                return (
                  <button
                    key={t.id}
                    type="button"
                    aria-current={active ? "page" : undefined}
                    onClick={() => setTab(t.id)}
                    className={cn(
                      "relative shrink-0 px-2.5 py-3 text-[12px] font-semibold uppercase tracking-[0.06em] lg:px-3 lg:py-[19px]",
                      active ? "text-[#E11D48]" : "text-[#6B6266] hover:text-[#1F1A1C]"
                    )}
                  >
                    {t.label}
                    {t.id === "overview" && holds > 0 && (
                      <span className="ml-1.5 rounded-full bg-[#E11D48] px-1.5 text-[10px] text-[#FFFFFF]">{holds}</span>
                    )}
                    {active && <span aria-hidden="true" className="absolute inset-x-2.5 bottom-0 h-[2px] bg-[#E11D48] lg:inset-x-3" />}
                  </button>
                );
              })}
            </nav>
            <div className="order-2 flex items-center gap-3 lg:order-3">
              <span className="hidden h-6 w-px bg-[#ECE6E8] lg:block" />
              <form
                className="relative w-44 sm:w-52"
                onSubmit={(e) => {
                  e.preventDefault();
                  setTab("visits");
                }}
              >
                <Search aria-hidden="true" className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#6B6266]" />
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value.toUpperCase())}
                  placeholder="Tìm biển số…"
                  aria-label="Tìm biển số xe"
                  className="h-8 w-full rounded-[6px] border border-[#ECE6E8] bg-[#FAF7F8] pl-8 pr-7 font-mono text-xs tracking-[0.04em]"
                />
                {search && (
                  <button type="button" aria-label="Xóa từ khóa" onClick={() => setSearch("")} className="absolute right-2 top-1/2 -translate-y-1/2 text-[#6B6266]">
                    <X className="h-3.5 w-3.5" />
                  </button>
                )}
              </form>
              <button type="button" onClick={onOpenGuard} title="Mở màn hình bảo vệ" className="hidden h-8 items-center gap-1.5 rounded-[6px] border border-[#ECE6E8] px-2.5 text-[12px] font-semibold text-[#6B6266] hover:text-[#1F1A1C] md:inline-flex">
                <MonitorSmartphone className="h-3.5 w-3.5" /> /guard
              </button>
              <span
                title={session.fullName}
                className="inline-flex h-8 w-8 items-center justify-center rounded-full border border-[#ECE6E8] bg-[#FAF7F8] text-[11px] font-bold"
              >
                {initials}
              </span>
              <button type="button" onClick={onLogout} aria-label="Đăng xuất" title="Đăng xuất" className="text-[#6B6266] hover:text-[#1F1A1C]">
                <LogOut className="h-4 w-4" />
              </button>
            </div>
          </div>
        </header>
      </div>

      <main className="mx-auto mt-5 max-w-7xl space-y-4 px-4 sm:px-6">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#6B6266]">
              Quản lý bãi đỗ · {session.fullName}
            </p>
            <h1 className="mt-0.5 text-[22px] font-bold tracking-[-0.02em]">{TABS.find((t) => t.id === tab)?.label.toLowerCase().replace(/^./, (c) => c.toUpperCase())}</h1>
          </div>
          {summary.data && (
            <span className="text-[12px] text-[#6B6266]">
              {summary.data.is_simulated ? "Chế độ mô phỏng · " : ""}
              {summary.data.bus_label}
            </span>
          )}
        </div>

        {summary.error && <ErrorBanner message={summary.error} onRetry={summary.reload} />}

        {tab === "overview" &&
          (summary.data ? <AdminOverview data={summary.data} /> : summary.loading ? <SkeletonRows rows={8} /> : null)}
        {tab === "visits" && <AdminVisits initialQuery={search} />}
        {tab === "events" && <AdminEvents />}
        {tab === "shifts" && <AdminShifts />}
        {tab === "settings" && <AdminSettings actor={session.fullName} adminProtected={Boolean(summary.data?.admin_protected)} />}
      </main>
    </div>
  );
}
