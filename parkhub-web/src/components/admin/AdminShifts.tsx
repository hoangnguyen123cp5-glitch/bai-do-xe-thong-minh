import { type AdminShiftRow, fmtTime, fmtVnd, usePolling } from "@/lib/adminApi";
import { cn } from "@/lib/utils";
import { Card, CardHeader, Empty, ErrorBanner, Pill, SkeletonRows, td, th } from "./AdminShared";

export function AdminShifts() {
  const { data, error, loading, reload } = usePolling<{ shifts: AdminShiftRow[] }>("/api/shifts?limit=100", 10000);
  const rows = data?.shifts ?? [];
  const totalDiff = rows.reduce((acc, s) => acc + (s.discrepancy ?? 0), 0);

  return (
    <Card>
      <CardHeader
        eyebrow="Đối soát"
        title="Ca trực & bàn giao tiền mặt"
        right={
          <span className="text-[13px] text-[#6B6266]">
            Tổng lệch các ca đã kết:{" "}
            <strong className={cn("tnum font-mono", totalDiff ? "text-[#E11D48]" : "text-[#16A34A]")}>{fmtVnd(totalDiff)}</strong>
          </span>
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
        <Empty>Chưa có ca trực nào. Ca được mở tự động khi bảo vệ đăng nhập màn /guard.</Empty>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[900px] border-collapse">
            <thead className="border-b border-[#ECE6E8] bg-[#FAF7F8]">
              <tr>
                <th className={th}>Ca</th>
                <th className={th}>Người trực</th>
                <th className={th}>Mở ca</th>
                <th className={th}>Kết ca</th>
                <th className={`${th} text-right`}>Số xe ra</th>
                <th className={`${th} text-right`}>Hệ thống tính</th>
                <th className={`${th} text-right`}>Thực đếm</th>
                <th className={`${th} text-right`}>Chênh lệch</th>
                <th className={th}>Ghi chú</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#ECE6E8]">
              {rows.map((s) => {
                const open = s.closed_at === null;
                const diff = s.discrepancy ?? 0;
                return (
                  <tr key={s.shift_id} className={cn(!open && diff !== 0 && "bg-[#FFF5F7]")}>
                    <td className={`${td} tnum font-mono`}>#{s.shift_id}</td>
                    <td className={`${td} font-semibold`}>{s.actor}</td>
                    <td className={`${td} tnum font-mono`}>{fmtTime(s.opened_at, true)}</td>
                    <td className={td}>{open ? <Pill tone="ok">Đang trực</Pill> : <span className="tnum font-mono">{fmtTime(s.closed_at, true)}</span>}</td>
                    <td className={`${td} tnum text-right font-mono`}>{open ? "—" : s.vehicle_count}</td>
                    <td className={`${td} tnum text-right font-mono`}>{open ? "—" : fmtVnd(s.system_cash)}</td>
                    <td className={`${td} tnum text-right font-mono`}>{open ? "—" : fmtVnd(s.counted_cash)}</td>
                    <td className={cn(`${td} tnum text-right font-mono font-semibold`, open ? "text-[#6B6266]" : diff < 0 ? "text-[#E11D48]" : diff > 0 ? "text-[#B45309]" : "text-[#16A34A]")}>
                      {open ? "—" : diff === 0 ? "Khớp" : fmtVnd(diff)}
                    </td>
                    <td className={`${td} text-[#6B6266]`}>{s.note || "—"}</td>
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
