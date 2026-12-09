import * as React from "react";
import { AlertTriangle, RefreshCw } from "lucide-react";
import { cn } from "@/lib/utils";

export function Card({ className, children }: { className?: string; children: React.ReactNode }) {
  return <section className={cn("rounded-[8px] border border-[#ECE6E8] bg-[#FFFFFF]", className)}>{children}</section>;
}

export function CardHeader({
  eyebrow,
  title,
  right,
}: {
  eyebrow?: string;
  title: string;
  right?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#ECE6E8] px-5 py-4">
      <div>
        {eyebrow && (
          <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#6B6266]">{eyebrow}</p>
        )}
        <h2 className="mt-0.5 text-[16px] font-semibold tracking-[-0.01em] text-[#1F1A1C]">{title}</h2>
      </div>
      {right}
    </div>
  );
}

export function Kpi({
  label,
  value,
  hint,
  tone = "normal",
}: {
  label: string;
  value: React.ReactNode;
  hint?: string;
  tone?: "normal" | "alert" | "ok";
}) {
  return (
    <div
      className={cn(
        "rounded-[8px] border bg-[#FFFFFF] px-4 py-3.5",
        tone === "alert" ? "border-[#E11D48]" : "border-[#ECE6E8]"
      )}
    >
      <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#6B6266]">{label}</p>
      <p
        className={cn(
          "tnum mt-1.5 font-mono text-[28px] font-semibold leading-none",
          tone === "alert" ? "text-[#E11D48]" : tone === "ok" ? "text-[#16A34A]" : "text-[#1F1A1C]"
        )}
      >
        {value}
      </p>
      {hint && <p className="mt-1.5 text-[12px] text-[#6B6266]">{hint}</p>}
    </div>
  );
}

export function Pill({ tone, children }: { tone: "ok" | "warn" | "alert" | "muted" | "dark"; children: React.ReactNode }) {
  const cls = {
    ok: "border-[#16A34A] text-[#16A34A]",
    warn: "border-[#D97706] text-[#B45309] bg-[#FFFBEB]",
    alert: "border-[#E11D48] text-[#E11D48]",
    muted: "border-[#CFC5C9] text-[#6B6266]",
    dark: "border-[#1F1A1C] text-[#1F1A1C]",
  }[tone];
  return (
    <span className={cn("inline-flex items-center whitespace-nowrap rounded-[4px] border px-1.5 py-0.5 text-[11px] font-semibold", cls)}>
      {children}
    </span>
  );
}

export function ErrorBanner({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-[8px] border border-[#E11D48] bg-[#FFFFFF] px-4 py-3 text-[13px] text-[#1F1A1C]">
      <span className="inline-flex items-center gap-2 font-semibold">
        <AlertTriangle className="h-4 w-4 text-[#E11D48]" />
        Không tải được dữ liệu từ máy chủ web_bao_ve.py ({message}).
      </span>
      {onRetry && (
        <button type="button" onClick={onRetry} className="inline-flex h-8 items-center gap-1.5 rounded-[6px] border border-[#CFC5C9] px-3 text-[12px] font-semibold">
          <RefreshCw className="h-3.5 w-3.5" /> Thử lại
        </button>
      )}
    </div>
  );
}

export function Empty({ children }: { children: React.ReactNode }) {
  return <p className="px-5 py-8 text-center text-[13px] text-[#6B6266]">{children}</p>;
}

export function SkeletonRows({ rows = 5 }: { rows?: number }) {
  return (
    <div className="space-y-2 p-5" aria-hidden="true">
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="h-8 animate-pulse rounded-[6px] bg-[#EFE9EB]" />
      ))}
    </div>
  );
}

export const th = "px-3 py-2.5 text-left text-[11px] font-semibold uppercase tracking-[0.06em] text-[#6B6266]";
export const td = "px-3 py-2.5 align-top text-[13px] text-[#1F1A1C]";
export const inputCls =
  "h-9 rounded-[6px] border border-[#CFC5C9] bg-[#FFFFFF] px-2.5 text-[13px] text-[#1F1A1C] focus:border-[#1F1A1C]";
export const btnCls =
  "inline-flex h-9 items-center justify-center gap-1.5 rounded-[6px] border border-[#CFC5C9] bg-[#FFFFFF] px-3 text-[13px] font-semibold text-[#1F1A1C] hover:bg-[#FAF7F8] disabled:opacity-40";
export const btnPrimaryCls =
  "inline-flex h-9 items-center justify-center gap-1.5 rounded-[6px] border border-[#1F1A1C] bg-[#1F1A1C] px-3 text-[13px] font-semibold text-[#FFFFFF] disabled:opacity-40";
