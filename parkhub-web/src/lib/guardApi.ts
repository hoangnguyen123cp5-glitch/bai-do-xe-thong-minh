import * as React from "react";
import type { CustomerBadgeKind } from "@/data/mockGuardGate";

/** Một lượt ra tại cổng #02 (đang bị giữ, hoặc vừa qua cổng) — khớp với get_guard_state() trong web_bao_ve.py */
export interface GuardExitView {
  visit_id: number;
  state: string;
  /** LECH_BIEN | KHONG_CO_LUOT_VAO | VE_HET_HAN | CHO_THU_PHI | DA_SUA_BIEN | "" */
  hold_code: string;
  reason: string;
  plate: string;
  rfid_uid: string;
  link_visit_id: number;
  entry_plate: string;
  entry_rfid: string;
  slot_name: string;
  entry_time: string;
  duration_text: string;
  fee: number;
  customer_kind: CustomerBadgeKind;
  badge_text: string;
  created_at: string;
  exit_time: string;
  has_exit_snapshot: boolean;
  has_entry_snapshot: boolean;
}

export interface GuardParkedView {
  visit_id: number;
  plate: string;
  rfid_uid: string;
  slot_name: string;
  entry_time: string;
  duration_text: string;
  parking_fee: number;
  customer_kind: CustomerBadgeKind;
}

export interface GuardEventRow {
  event_id: number;
  ts: number;
  unit_id: number;
  kind: string;
  plate: string;
  visit_id: number;
  actor: string;
  reason: string;
  amount: number;
}

export interface GuardShiftView {
  shift_id: number;
  actor: string;
  opened_at: string;
  vehicle_count: number;
  system_cash: number;
}

export interface GuardStatePayload {
  ok: boolean;
  is_simulated: boolean;
  bus_label: string;
  exit_gate: {
    online: boolean;
    gate_state_name: string;
    busy: boolean;
    active_visit: number;
  };
  camera_running: boolean;
  holds: GuardExitView[];
  current: GuardExitView | null;
  recent_exits: GuardExitView[];
  parked: GuardParkedView[];
  tariff: {
    base_fee: number;
    base_minutes: number;
    per_hour_fee: number;
    grace_minutes: number;
    lost_ticket_fee: number;
    hold_for_payment: number;
  };
  shift: GuardShiftView | null;
  events: GuardEventRow[];
}

export interface GuardActionResult {
  ok: boolean;
  message: string;
  [key: string]: unknown;
}

/** Gọi API thao tác; lỗi 4xx/409 vẫn trả về thông điệp tiếng Việt của máy chủ. */
export async function guardPost(
  path: string,
  body: Record<string, unknown>
): Promise<GuardActionResult> {
  try {
    const res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = (await res.json().catch(() => ({}))) as Partial<GuardActionResult>;
    return {
      ...data,
      ok: Boolean(res.ok && data.ok !== false),
      message: String(data.message ?? (res.ok ? "Đã thực hiện." : `Lỗi máy chủ (${res.status}).`)),
    };
  } catch {
    return { ok: false, message: "Không kết nối được máy chủ web_bao_ve.py — lệnh CHƯA được gửi tới barie." };
  }
}

/**
 * Hỏi trạng thái cổng ra theo chu kỳ. `online` = lần hỏi gần nhất thành công.
 * `everOnline` cho biết đã từng kết nối được máy chủ trong phiên này hay chưa.
 */
export function useGuardLive(actor: string, enabled: boolean, intervalMs = 800) {
  const [data, setData] = React.useState<GuardStatePayload | null>(null);
  const [online, setOnline] = React.useState(false);
  const [everOnline, setEverOnline] = React.useState(false);
  const [checked, setChecked] = React.useState(false);
  const tickRef = React.useRef(0);

  const refresh = React.useCallback(async () => {
    const tick = ++tickRef.current;
    try {
      const res = await fetch(`/api/guard?actor=${encodeURIComponent(actor)}`, { cache: "no-store" });
      if (!res.ok) throw new Error(String(res.status));
      const payload = (await res.json()) as GuardStatePayload;
      if (tick !== tickRef.current) return;
      setData(payload);
      setOnline(true);
      setEverOnline(true);
    } catch {
      if (tick !== tickRef.current) return;
      setOnline(false);
    } finally {
      setChecked(true);
    }
  }, [actor]);

  React.useEffect(() => {
    if (!enabled) return;
    refresh();
    const timer = window.setInterval(refresh, intervalMs);
    return () => window.clearInterval(timer);
  }, [enabled, intervalMs, refresh]);

  return { data, online, everOnline, checked, refresh };
}

/** "30A12345" -> "30A-123.45"; giữ nguyên nếu không đúng mẫu biển Việt Nam thường gặp. */
export function formatPlateVn(raw: string): string {
  const clean = raw.replace(/[^A-Z0-9]/gi, "").toUpperCase();
  // Ưu tiên đuôi 5 số (30A-123.45), sau đó mới tới đuôi 4 số (30A-1234)
  const five = clean.match(/^(\d{2}[A-Z]{1,2}\d?)(\d{5})$/);
  if (five) return `${five[1]}-${five[2].slice(0, 3)}.${five[2].slice(3)}`;
  const four = clean.match(/^(\d{2}[A-Z]{1,2}\d?)(\d{4})$/);
  if (four) return `${four[1]}-${four[2]}`;
  return raw || "—";
}

export const HOLD_CODE_LABEL: Record<string, string> = {
  LECH_BIEN: "LỆCH BIỂN SỐ",
  KHONG_CO_LUOT_VAO: "KHÔNG CÓ LƯỢT VÀO",
  VE_HET_HAN: "VÉ THÁNG HẾT HẠN",
  CHO_THU_PHI: "CHỜ THU PHÍ",
  DA_SUA_BIEN: "ĐÃ SỬA BIỂN — CHỜ DUYỆT",
};
