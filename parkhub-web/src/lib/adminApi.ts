import * as React from "react";
import type { GuardEventRow, GuardExitView } from "@/lib/guardApi";

export interface AdminSlot {
  slot_id: number;
  name: string;
  side: "A" | "B";
  status: "free" | "reserved" | "occupied" | "check" | "anomaly" | "invalid";
  label: string;
  plate: string;
  rfid: string;
  visit_id: number;
}

export interface AdminGate {
  online: boolean;
  gate_state_name: string;
  led_line1: string;
  led_line2: string;
  active_visit: number;
  needs_check: boolean;
  check_reason: string;
}

export interface AdminShiftRow {
  shift_id: number;
  actor: string;
  opened_at: number;
  closed_at: number | null;
  vehicle_count: number;
  system_cash: number;
  counted_cash: number | null;
  note: string;
  discrepancy?: number | null;
}

export interface AdminTariff {
  base_fee: number;
  base_minutes: number;
  per_hour_fee: number;
  grace_minutes: number;
  lost_ticket_fee: number;
  hold_for_payment: number;
}

export interface AdminSummary {
  ok: boolean;
  date: string;
  is_simulated: boolean;
  bus_label: string;
  admin_protected: boolean;
  available_count: number;
  occupied_count: number;
  reserved_count: number;
  slots: AdminSlot[];
  gates: Record<string, AdminGate>;
  entries_today: number;
  exits_today: number;
  revenue_today: number;
  hourly: { hour: number; entries: number; exits: number }[];
  event_counts: Record<string, number>;
  holds: GuardExitView[];
  open_shifts: AdminShiftRow[];
  shifts_with_discrepancy: number;
  recent_events: GuardEventRow[];
  tariff: AdminTariff;
}

export interface AdminVisitRow {
  visit_id: number;
  direction: "IN" | "OUT";
  plate: string;
  rfid_uid: string;
  slot_name: string;
  state: string;
  created_at: number;
  entry_time: number | null;
  exit_time: number | null;
  fee: number;
  customer_kind: string;
  link_visit_id: number;
  note: string;
}

export interface MonthlyPassRow {
  pass_id: number;
  plate: string;
  rfid_uid: string;
  owner: string;
  valid_until: number;
}

export const EVENT_KIND_LABEL: Record<string, string> = {
  EXIT_HOLD: "Giữ xe ở cổng ra",
  EXIT_APPROVED: "Bảo vệ cho qua",
  MISMATCH_RESOLVE: "Cho qua khi lệch biển",
  REJECT_EXIT: "Từ chối xe ra",
  PLATE_EDIT: "Sửa biển số",
  MANUAL_OPEN: "Mở barie thủ công",
  LOST_TICKET: "Xử lý mất thẻ",
  AUTO_CANCEL_HOLD: "Tự hủy lượt chờ",
  SHIFT_OPEN: "Mở ca",
  SHIFT_CLOSE: "Kết ca",
  TARIFF_CHANGE: "Đổi cấu hình / vé tháng",
};

/** Sự kiện cần quản lý để ý (dễ thất thoát hoặc bất thường) */
export const SENSITIVE_EVENT_KINDS = new Set(["MANUAL_OPEN", "MISMATCH_RESOLVE", "LOST_TICKET", "PLATE_EDIT"]);

export const VISIT_STATE_LABEL: Record<string, string> = {
  RESERVED: "Đang giữ ô",
  OPENING: "Đang mở cổng vào",
  PASSED_GATE: "Đã qua cổng vào",
  PARKED: "Đang đỗ",
  EXIT_OPENING: "Đang mở cổng ra",
  EXITED: "Đã ra",
  CANCELLED: "Đã hủy",
  CHECK_REQUIRED: "Cần kiểm tra",
  EXIT_HOLD: "Bị giữ ở cổng ra",
};

export const CUSTOMER_KIND_LABEL: Record<string, string> = {
  MONTHLY_VALID: "Vé tháng",
  MONTHLY_EXPIRED: "Vé tháng hết hạn",
  VISITOR: "Khách lượt",
  UNKNOWN: "Không rõ",
};

/** Bỏ mã kỹ thuật dạng "[KHONG_CO_LUOT_VAO] " trong ghi chú/nhật ký trước khi hiển thị */
export function cleanNote(text: string): string {
  return text.replace(/\[[A-Z_]+\]\s*/g, "").trim();
}

export function fmtVnd(amount: number | null | undefined): string {
  if (amount === null || amount === undefined) return "—";
  return `${amount.toLocaleString("vi-VN")} đ`;
}

export function fmtTime(epoch: number | null | undefined, withDate = false): string {
  if (!epoch) return "—";
  const d = new Date(epoch * 1000);
  const hh = String(d.getHours()).padStart(2, "0");
  const mm = String(d.getMinutes()).padStart(2, "0");
  const ss = String(d.getSeconds()).padStart(2, "0");
  if (!withDate) return `${hh}:${mm}:${ss}`;
  return `${String(d.getDate()).padStart(2, "0")}/${String(d.getMonth() + 1).padStart(2, "0")} ${hh}:${mm}`;
}

export function todayIso(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

const PW_KEY = "parkhub_admin_password";

export function getAdminPassword(): string {
  try {
    return window.sessionStorage.getItem(PW_KEY) ?? "";
  } catch {
    return "";
  }
}

export function setAdminPassword(value: string): void {
  try {
    window.sessionStorage.setItem(PW_KEY, value);
  } catch {
    // Trình duyệt chặn sessionStorage: người dùng nhập lại mỗi lần
  }
}

export async function adminGet<T>(path: string): Promise<T> {
  const res = await fetch(path, { cache: "no-store" });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return (await res.json()) as T;
}

/** POST cho thao tác ghi của quản lý; tự gửi kèm mật khẩu quản lý (nếu đã nhập). */
export async function adminPost(path: string, body: Record<string, unknown>): Promise<{ ok: boolean; message: string; [k: string]: unknown }> {
  try {
    const res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Admin-Password": getAdminPassword() },
      body: JSON.stringify(body),
    });
    const data = (await res.json().catch(() => ({}))) as { ok?: boolean; message?: string };
    return {
      ...data,
      ok: Boolean(res.ok && data.ok !== false),
      message: String(data.message ?? (res.ok ? "Đã lưu." : `Lỗi máy chủ (${res.status}).`)),
    };
  } catch {
    return { ok: false, message: "Không kết nối được máy chủ web_bao_ve.py." };
  }
}

/** Tải dữ liệu theo chu kỳ (intervalMs = 0: chỉ tải khi gọi reload). */
export function usePolling<T>(path: string | null, intervalMs: number) {
  const [data, setData] = React.useState<T | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [loading, setLoading] = React.useState(true);
  const seq = React.useRef(0);

  const reload = React.useCallback(async () => {
    if (!path) return;
    const my = ++seq.current;
    try {
      const payload = await adminGet<T>(path);
      if (my !== seq.current) return;
      setData(payload);
      setError(null);
    } catch (exc) {
      if (my !== seq.current) return;
      setError(exc instanceof Error ? exc.message : "Lỗi tải dữ liệu");
    } finally {
      if (my === seq.current) setLoading(false);
    }
  }, [path]);

  React.useEffect(() => {
    setLoading(true);
    reload();
    if (!intervalMs) return;
    const t = window.setInterval(reload, intervalMs);
    return () => window.clearInterval(t);
  }, [reload, intervalMs]);

  return { data, error, loading, reload };
}
