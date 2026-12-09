import * as React from "react";
import { Search } from "lucide-react";
import {
  CUSTOMER_KIND_LABEL,
  VISIT_STATE_LABEL,
  type AdminVisitRow,
  cleanNote,
  fmtTime,
  fmtVnd,
  todayIso,
  usePolling,
} from "@/lib/adminApi";
import { formatPlateVn } from "@/lib/guardApi";
import { Card, CardHeader, Empty, ErrorBanner, Pill, SkeletonRows, inputCls, td, th } from "./AdminShared";

function stateTone(state: string): "ok" | "warn" | "alert" | "muted" | "dark" {
  if (state === "PARKED" || state === "EXITED") return "ok";
  if (state === "CANCELLED") return "muted";
  if (state === "EXIT_HOLD" || state === "CHECK_REQUIRED") return "warn";
  return "dark";
}

export function AdminVisits({ initialQuery }: { initialQuery: string }) {
  const [q, setQ] = React.useState(initialQuery);
  const [direction, setDirection] = React.useState("");
  const [date, setDate] = React.useState(todayIso());
  React.useEffect(() => setQ(initialQuery), [initialQuery]);

  const params = new URLSearchParams();
  if (q) params.set("q", q.replace(/[^A-Z0-9]/gi, "").toUpperCase());
  if (direction) params.set("direction", direction);
  if (date) params.set("date", date);
  const { data, error, loading, reload } = usePolling<{ visits: AdminVisitRow[] }>(`/api/visits?${params.toString()}`, 5000);
  const rows = data?.visits ?? [];

  return (
    <Card>
      <CardHeader
        eyebrow="Tra cứu"
        title="Lượt xe vào / ra"
        right={
          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[#6B6266]" />
              <input
                value={q}
                onChange={(e) => setQ(e.target.value.toUpperCase())}
                placeholder="Biển số hoặc mã thẻ"
                aria-label="Tìm biển số hoặc mã thẻ"
                className={`${inputCls} w-48 pl-8 font-mono`}
              />
            </div>
            <select value={direction} onChange={(e) => setDirection(e.target.value)} aria-label="Hướng" className={inputCls}>
              <option value="">Vào và ra</option>
              <option value="IN">Chỉ lượt vào</option>
              <option value="OUT">Chỉ lượt ra</option>
            </select>
            <input type="date" value={date} onChange={(e) => setDate(e.target.value)} aria-label="Ngày" className={inputCls} />
            <button type="button" onClick={() => setDate("")} className="text-[12px] font-semibold text-[#6B6266] underline">
              Mọi ngày
            </button>
          </div>
        }
      />
      {error && (
        <div className="p-4">
          <ErrorBanner message={error} onRetry={reload} />
        </div>
      )}
      {loading && !data ? (
        <SkeletonRows />
      ) : rows.length === 0 ? (
        <Empty>Không có lượt xe nào khớp bộ lọc.</Empty>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[980px] border-collapse">
            <thead className="border-b border-[#ECE6E8] bg-[#FAF7F8]">
              <tr>
                <th className={th}>#</th>
                <th className={th}>Hướng</th>
                <th className={th}>Biển số</th>
                <th className={th}>Thẻ RFID</th>
                <th className={th}>Ô</th>
                <th className={th}>Trạng thái</th>
                <th className={th}>Tạo lúc</th>
                <th className={th}>Qua cổng</th>
                <th className={`${th} text-right`}>Phí</th>
                <th className={th}>Ghi chú</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#ECE6E8]">
              {rows.map((v) => (
                <tr key={v.visit_id} className="hover:bg-[#FAF7F8]">
                  <td className={`${td} tnum font-mono text-[#6B6266]`}>{v.visit_id}</td>
                  <td className={td}>{v.direction === "IN" ? "Vào" : "Ra"}</td>
                  <td className={`${td} font-mono font-semibold`}>{formatPlateVn(v.plate)}</td>
                  <td className={`${td} font-mono text-[#6B6266]`}>{v.rfid_uid || "—"}</td>
                  <td className={`${td} font-mono`}>{v.slot_name || "—"}</td>
                  <td className={td}>
                    <Pill tone={stateTone(v.state)}>{VISIT_STATE_LABEL[v.state] ?? v.state}</Pill>
                  </td>
                  <td className={`${td} tnum font-mono`}>{fmtTime(v.created_at, true)}</td>
                  <td className={`${td} tnum font-mono`}>
                    {fmtTime(v.direction === "IN" ? v.entry_time : v.exit_time, true)}
                  </td>
                  <td className={`${td} tnum text-right font-mono`}>
                    {v.direction === "OUT" ? (
                      <span title={CUSTOMER_KIND_LABEL[v.customer_kind] ?? ""}>{fmtVnd(v.fee)}</span>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className={`${td} max-w-[280px] truncate text-[#6B6266]`} title={cleanNote(v.note)}>
                    {cleanNote(v.note) || "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
