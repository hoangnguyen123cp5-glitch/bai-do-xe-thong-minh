import * as React from "react";
import { DailyTimeline } from "@/components/DailyTimeline";
import type { HourlyTrafficPoint } from "@/data/mockTrafficData";
import {
  EVENT_KIND_LABEL,
  SENSITIVE_EVENT_KINDS,
  type AdminSlot,
  type AdminSummary,
  cleanNote,
  fmtTime,
  fmtVnd,
} from "@/lib/adminApi";
import { HOLD_CODE_LABEL, formatPlateVn } from "@/lib/guardApi";
import { cn } from "@/lib/utils";
import { Card, CardHeader, Empty, Kpi, Pill } from "./AdminShared";

const SLOT_STYLE: Record<AdminSlot["status"], string> = {
  free: "border-[#16A34A] bg-[#FFFFFF]",
  reserved: "border-[#D97706] bg-[#FFFBEB]",
  occupied: "border-[#1F1A1C] bg-[#FAF7F8]",
  check: "border-[#D97706] bg-[#FFFBEB]",
  anomaly: "border-[#E11D48] bg-[#FFFFFF]",
  invalid: "border-dashed border-[#CFC5C9] bg-[#FFFFFF]",
};

function SlotCard({ slot }: { slot: AdminSlot }) {
  return (
    <div className={cn("flex min-h-[92px] flex-col justify-between rounded-[8px] border-2 px-3.5 py-3", SLOT_STYLE[slot.status])}>
      <div className="flex items-center justify-between">
        <span className="font-mono text-[18px] font-bold text-[#1F1A1C]">{slot.name}</span>
        <span
          className={cn(
            "text-[12px] font-semibold",
            slot.status === "free"
              ? "text-[#16A34A]"
              : slot.status === "anomaly"
              ? "text-[#E11D48]"
              : slot.status === "occupied"
              ? "text-[#1F1A1C]"
              : slot.status === "invalid"
              ? "text-[#6B6266]"
              : "text-[#B45309]"
          )}
        >
          {slot.label}
        </span>
      </div>
      <div className="flex items-end justify-between gap-2">
        <span className="font-mono text-[15px] font-semibold text-[#1F1A1C]">{slot.plate ? formatPlateVn(slot.plate) : "—"}</span>
        {slot.visit_id ? <span className="text-[11px] text-[#6B6266]">lượt #{slot.visit_id}</span> : null}
      </div>
    </div>
  );
}

export function AdminOverview({ data }: { data: AdminSummary }) {
  const [selectedHour, setSelectedHour] = React.useState<number | null>(null);
  const maxHour = Math.max(0, ...data.hourly.map((h) => h.entries + h.exits));
  const points: HourlyTrafficPoint[] = data.hourly.map((h) => ({
    hour: h.hour,
    label: `${String(h.hour).padStart(2, "0")}h`,
    entries: h.entries,
    exits: h.exits,
    isPeak: maxHour > 0 && h.entries + h.exits >= Math.max(2, maxHour * 0.8),
  }));
  const sideA = data.slots.filter((s) => s.side === "A");
  const sideB = data.slots.filter((s) => s.side === "B");
  const sensitiveToday = Object.entries(data.event_counts)
    .filter(([k]) => SENSITIVE_EVENT_KINDS.has(k))
    .reduce((acc, [, n]) => acc + n, 0);
  const gateNames: Record<string, string> = { "1": "Cổng vào · ESP32 #01", "2": "Cổng ra · ESP32 #02" };

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Kpi
          label="Chỗ trống"
          value={`${data.available_count}/6`}
          tone={data.available_count === 0 ? "alert" : "normal"}
          hint={`${data.occupied_count} đang đỗ · ${data.reserved_count} đang giữ`}
        />
        <Kpi label="Xe vào hôm nay" value={data.entries_today} />
        <Kpi label="Xe ra hôm nay" value={data.exits_today} />
        <Kpi label="Doanh thu hôm nay" value={fmtVnd(data.revenue_today)} hint="Tổng phí các lượt đã ra" />
        <Kpi
          label="Xe bị giữ ở cổng ra"
          value={data.holds.length}
          tone={data.holds.length ? "alert" : "normal"}
          hint={data.holds.length ? "Bảo vệ đang cần xử lý" : "Không có"}
        />
        <Kpi
          label="Thao tác nhạy cảm"
          value={sensitiveToday}
          tone={sensitiveToday ? "alert" : "normal"}
          hint="Mở thủ công, sửa biển, mất thẻ, lệch biển"
        />
      </div>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
        <Card className="xl:col-span-7">
          <CardHeader eyebrow="Sơ đồ bãi · 6 ô" title="Trạng thái ô đỗ" right={<SlotLegend />} />
          <div className="space-y-3 p-5">
            <div className="grid grid-cols-3 gap-3">{sideA.map((s) => <SlotCard key={s.slot_id} slot={s} />)}</div>
            <div className="flex items-center gap-3 text-[11px] font-semibold uppercase tracking-[0.08em] text-[#6B6266]">
              <span className="h-px flex-1 bg-[#ECE6E8]" /> Lối đi <span className="h-px flex-1 bg-[#ECE6E8]" />
            </div>
            <div className="grid grid-cols-3 gap-3">{sideB.map((s) => <SlotCard key={s.slot_id} slot={s} />)}</div>
          </div>
        </Card>

        <Card className="xl:col-span-5">
          <CardHeader eyebrow="Thiết bị RS-485" title="Hai cổng" right={<span className="text-[12px] text-[#6B6266]">{data.bus_label}</span>} />
          <div className="divide-y divide-[#ECE6E8]">
            {(["1", "2"] as const).map((id) => {
              const g = data.gates[id];
              if (!g) return null;
              return (
                <div key={id} className="flex items-start justify-between gap-3 px-5 py-3.5">
                  <div>
                    <p className="text-[14px] font-semibold text-[#1F1A1C]">{gateNames[id]}</p>
                    <p className="mt-0.5 font-mono text-[12px] text-[#6B6266]">
                      LED: {g.led_line1} {g.led_line2 ? `· ${g.led_line2}` : ""}
                    </p>
                    {g.needs_check && <p className="mt-1 text-[12px] font-semibold text-[#B45309]">Chờ kiểm tra: {g.check_reason}</p>}
                  </div>
                  <Pill tone={!g.online ? "alert" : g.needs_check ? "warn" : "ok"}>{g.online ? g.gate_state_name : "MẤT KẾT NỐI"}</Pill>
                </div>
              );
            })}
          </div>
          <div className="border-t border-[#ECE6E8] px-5 py-3.5">
            <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#6B6266]">Ca đang trực</p>
            {data.open_shifts.length === 0 ? (
              <p className="mt-1 text-[13px] text-[#6B6266]">Chưa có bảo vệ nào mở ca.</p>
            ) : (
              <ul className="mt-1 space-y-1">
                {data.open_shifts.map((s) => (
                  <li key={s.shift_id} className="flex justify-between text-[13px]">
                    <span>
                      <strong>{s.actor}</strong> · từ {fmtTime(s.opened_at, true)}
                    </span>
                    <span className="tnum font-mono">
                      {s.vehicle_count} xe · {fmtVnd(s.system_cash)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {data.shifts_with_discrepancy > 0 && (
              <p className="mt-2 text-[12px] font-semibold text-[#E11D48]">
                {data.shifts_with_discrepancy} ca gần đây bị lệch tiền — xem tab CA TRỰC.
              </p>
            )}
          </div>
        </Card>
      </div>

      {data.holds.length > 0 && (
        <Card className="border-[#E11D48]">
          <CardHeader eyebrow="Cần xử lý" title="Xe đang bị giữ ở cổng ra" />
          <ul className="divide-y divide-[#ECE6E8]">
            {data.holds.map((h) => (
              <li key={h.visit_id} className="flex flex-wrap items-center justify-between gap-2 px-5 py-3 text-[13px]">
                <span className="font-mono text-[15px] font-semibold">{formatPlateVn(h.plate) || h.rfid_uid}</span>
                <Pill tone="warn">{HOLD_CODE_LABEL[h.hold_code] ?? h.hold_code}</Pill>
                <span className="flex-1 text-[#6B6266]">{h.reason}</span>
                <span className="text-[#6B6266]">từ {h.created_at}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <DailyTimeline points={points} selectedHour={selectedHour} onSelectHour={setSelectedHour} />

      <Card>
        <CardHeader eyebrow="Nhật ký" title="Sự kiện gần nhất" />
        {data.recent_events.length === 0 ? (
          <Empty>Chưa có sự kiện nào.</Empty>
        ) : (
          <ul className="divide-y divide-[#ECE6E8]">
            {data.recent_events.map((e) => (
              <li key={e.event_id} className="flex flex-wrap items-baseline gap-x-4 gap-y-1 px-5 py-2.5 text-[13px]">
                <span className="tnum w-[72px] shrink-0 font-mono text-[#6B6266]">{fmtTime(e.ts)}</span>
                <span className="flex shrink-0 items-center gap-1.5">
                  {SENSITIVE_EVENT_KINDS.has(e.kind) && <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-[#E11D48]" />}
                  <span className="font-semibold">{EVENT_KIND_LABEL[e.kind] ?? e.kind}</span>
                </span>
                {e.plate && <span className="font-mono">{formatPlateVn(e.plate)}</span>}
                <span className="min-w-0 flex-1 truncate text-[#6B6266]" title={cleanNote(e.reason)}>
                  {cleanNote(e.reason)}
                </span>
                {e.actor && <span className="text-[#6B6266]">{e.actor}</span>}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

function SlotLegend() {
  const items: [string, string][] = [
    ["border-[#16A34A]", "Trống"],
    ["border-[#1F1A1C]", "Đang đỗ"],
    ["border-[#D97706]", "Giữ / kiểm tra"],
    ["border-[#E11D48]", "Xe lạ"],
  ];
  return (
    <div className="flex flex-wrap gap-3 text-[12px] text-[#6B6266]">
      {items.map(([cls, label]) => (
        <span key={label} className="inline-flex items-center gap-1.5">
          <span className={cn("h-3 w-3 rounded-[3px] border-2", cls)} />
          {label}
        </span>
      ))}
    </div>
  );
}
