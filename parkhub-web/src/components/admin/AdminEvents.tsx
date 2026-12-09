import * as React from "react";
import { EVENT_KIND_LABEL, SENSITIVE_EVENT_KINDS, cleanNote, fmtTime, fmtVnd, usePolling } from "@/lib/adminApi";
import type { GuardEventRow } from "@/lib/guardApi";
import { formatPlateVn } from "@/lib/guardApi";
import { Card, CardHeader, Empty, ErrorBanner, SkeletonRows, inputCls, td, th } from "./AdminShared";

export function AdminEvents() {
  const [kind, setKind] = React.useState("");
  const [actor, setActor] = React.useState("");
  const params = new URLSearchParams({ limit: "300" });
  if (kind) params.set("kind", kind);
  if (actor.trim()) params.set("actor", actor.trim());
  const { data, error, loading, reload } = usePolling<{ events: GuardEventRow[] }>(`/api/events?${params.toString()}`, 5000);
  const rows = data?.events ?? [];

  return (
    <Card>
      <CardHeader
        eyebrow="Kiểm soát"
        title="Nhật ký sự kiện vận hành"
        right={
          <div className="flex flex-wrap items-center gap-2">
            <select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Loại sự kiện" className={inputCls}>
              <option value="">Mọi loại sự kiện</option>
              {Object.entries(EVENT_KIND_LABEL).map(([k, label]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </select>
            <input
              value={actor}
              onChange={(e) => setActor(e.target.value)}
              placeholder="Tên bảo vệ (đúng tên)"
              aria-label="Lọc theo người thực hiện"
              className={`${inputCls} w-48`}
            />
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
        <Empty>Chưa có sự kiện nào khớp bộ lọc.</Empty>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[900px] border-collapse">
            <thead className="border-b border-[#ECE6E8] bg-[#FAF7F8]">
              <tr>
                <th className={th}>Thời điểm</th>
                <th className={th}>Sự kiện</th>
                <th className={th}>Người thực hiện</th>
                <th className={th}>Biển số</th>
                <th className={th}>Lượt</th>
                <th className={`${th} text-right`}>Số tiền</th>
                <th className={th}>Chi tiết</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#ECE6E8]">
              {rows.map((e) => {
                const sensitive = SENSITIVE_EVENT_KINDS.has(e.kind);
                return (
                  <tr key={e.event_id} className="hover:bg-[#FAF7F8]">
                    <td className={`${td} tnum whitespace-nowrap font-mono`}>{fmtTime(e.ts, true)}</td>
                    <td className={`${td} whitespace-nowrap`}>
                      <span className="inline-flex items-center gap-1.5 font-semibold">
                        {sensitive && <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-[#E11D48]" />}
                        {EVENT_KIND_LABEL[e.kind] ?? e.kind}
                      </span>
                    </td>
                    <td className={td}>{e.actor || <span className="text-[#6B6266]">Hệ thống</span>}</td>
                    <td className={`${td} font-mono`}>{e.plate ? formatPlateVn(e.plate) : "—"}</td>
                    <td className={`${td} tnum font-mono text-[#6B6266]`}>{e.visit_id || "—"}</td>
                    <td className={`${td} tnum text-right font-mono`}>{e.amount ? fmtVnd(e.amount) : "—"}</td>
                    <td className={`${td} text-[#6B6266]`}>{cleanNote(e.reason)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
