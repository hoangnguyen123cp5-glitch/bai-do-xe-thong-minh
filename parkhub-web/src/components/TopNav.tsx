import * as React from "react";
import { Search, X } from "lucide-react";
import { Avatar } from "@/components/ui/avatar";
import { Input } from "@/components/ui/input";
import { Separator } from "@/components/ui/separator";
import { cn } from "@/lib/utils";

export type NavTabId =
  | "overview"
  | "lots"
  | "traffic"
  | "monthly"
  | "revenue"
  | "reports";

export interface NavItem {
  id: NavTabId;
  label: string;
}

export const NAV_ITEMS: NavItem[] = [
  { id: "overview", label: "TỔNG QUAN" },
  { id: "lots", label: "BÃI XE" },
  { id: "traffic", label: "XE VÀO/RA" },
  { id: "monthly", label: "VÉ THÁNG" },
  { id: "revenue", label: "DOANH THU" },
  { id: "reports", label: "BÁO CÁO" },
];

export interface TopNavProps {
  activeTab: NavTabId;
  onSelectTab: (tab: NavTabId) => void;
  searchQuery: string;
  onSearchChange: (value: string) => void;
}

export function TopNav({
  activeTab,
  onSelectTab,
  searchQuery,
  onSearchChange,
}: TopNavProps) {
  return (
    <div className="sticky top-0 z-30 bg-[#FAF7F8] px-4 pt-2 sm:px-6">
      <header className="mx-auto max-w-7xl rounded-[8px] border border-[#ECE6E8] bg-[#FFFFFF] shadow-nav">
        <div className="flex min-h-[58px] flex-wrap items-center justify-between gap-x-4 gap-y-2 px-4 sm:px-5 lg:flex-nowrap">
          {/* Logo chữ ParkHub màu đỏ nhấn */}
          <a
            href="#top"
            onClick={(event) => {
              event.preventDefault();
              onSelectTab("overview");
            }}
            className="shrink-0 text-[19px] font-bold tracking-[-0.02em] text-[#E11D48] focus-visible:rounded-[4px]"
          >
            ParkHub
          </a>

          {/* Menu điều hướng chữ IN HOA 600, gạch chân đỏ 2px ở mục đang chọn */}
          <nav
            aria-label="Điều hướng chính"
            className="order-3 flex w-full items-center gap-1 overflow-x-auto border-t border-[#ECE6E8] pt-1 no-scrollbar lg:order-2 lg:w-auto lg:border-t-0 lg:pt-0"
          >
            {NAV_ITEMS.map((item) => {
              const isActive = item.id === activeTab;
              return (
                <button
                  key={item.id}
                  type="button"
                  aria-current={isActive ? "page" : undefined}
                  onClick={() => onSelectTab(item.id)}
                  className={cn(
                    "relative shrink-0 px-2.5 py-3 text-[12px] font-semibold uppercase tracking-[0.06em] transition-colors lg:px-3 lg:py-[19px]",
                    isActive
                      ? "text-[#E11D48]"
                      : "text-[#6B6266] hover:text-[#1F1A1C]"
                  )}
                >
                  {item.label}
                  {isActive && (
                    <span
                      aria-hidden="true"
                      className="absolute inset-x-2.5 bottom-0 h-[2px] bg-[#E11D48] lg:inset-x-3"
                    />
                  )}
                </button>
              );
            })}
          </nav>

          {/* Đường kẻ dọc | Ô tìm biển số | Avatar người dùng */}
          <div className="order-2 flex items-center gap-3 lg:order-3">
            <Separator orientation="vertical" className="hidden h-6 lg:block" />

            <div className="relative w-44 sm:w-52">
              <Search
                aria-hidden="true"
                className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#6B6266]"
              />
              <Input
                value={searchQuery}
                onChange={(event) => onSearchChange(event.target.value.toUpperCase())}
                placeholder="Tìm biển số..."
                aria-label="Tìm biển số xe"
                className="h-8 pl-8 pr-7 font-mono text-xs uppercase tracking-[0.04em]"
              />
              {searchQuery && (
                <button
                  type="button"
                  aria-label="Xóa từ khóa tìm kiếm"
                  onClick={() => onSearchChange("")}
                  className="absolute right-2 top-1/2 -translate-y-1/2 rounded-full p-0.5 text-[#6B6266] hover:text-[#1F1A1C]"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}
            </div>

            <button
              type="button"
              aria-label="Tài khoản bảo vệ trực ca: Nguyễn Hoàng"
              className="rounded-full"
            >
              <Avatar initials="NH" label="Nguyễn Hoàng" />
            </button>
          </div>
        </div>
      </header>
    </div>
  );
}
