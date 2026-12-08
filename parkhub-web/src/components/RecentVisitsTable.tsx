import * as React from "react";
import {
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  FilterX,
  RotateCcw,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  type TimeRangeFilter,
  type VehicleCategory,
  type VehicleVisitRow,
  type VisitStatus,
  formatVnd,
} from "@/data/mockTrafficData";
import { cn } from "@/lib/utils";

export interface RecentVisitsTableProps {
  visits: VehicleVisitRow[];
  isLoading?: boolean;
  searchQuery: string;
  selectedHour: number | null;
  activeLotCode?: string;
  onResetGlobalFilters?: () => void;
}

/**
 * Ảnh cắt vùng biển số (YOLO crop) khung chữ nhật — KHÔNG cắt tròn, không dùng ảnh stock.
 */
function PlateCropThumbnail({
  plateDisplay,
  twoLinePlate,
}: {
  plateDisplay: string;
  twoLinePlate?: [string, string];
}) {
  return (
    <div
      aria-hidden="true"
      className="inline-flex h-[36px] w-[96px] shrink-0 items-center justify-center overflow-hidden rounded-[3px] border border-[#D8CED1] bg-[#2B2628] p-[3px]"
    >
      <svg
        viewBox="0 0 120 42"
        className="h-full w-full rounded-[1.5px]"
        role="presentation"
      >
        {/* Nền biển trắng ngà & viền dập biển số Việt Nam */}
        <rect x="0.5" y="0.5" width="119" height="41" rx="2" fill="#FCFBF9" />
        <rect
          x="2.5"
          y="2.5"
          width="115"
          height="37"
          rx="1.5"
          fill="none"
          stroke="#1F1A1C"
          strokeWidth="1.4"
        />
        {/* 2 đinh tán nhỏ cố định biển */}
        <circle cx="8" cy="21" r="1.2" fill="#6B6266" />
        <circle cx="112" cy="21" r="1.2" fill="#6B6266" />

        {twoLinePlate ? (
          <>
            <text
              x="60"
              y="17"
              textAnchor="middle"
              fill="#1F1A1C"
              fontFamily="'JetBrains Mono', Consolas, monospace"
              fontSize="12.5"
              fontWeight="700"
              letterSpacing="0.8"
            >
              {twoLinePlate[0]}
            </text>
            <text
              x="60"
              y="33"
              textAnchor="middle"
              fill="#1F1A1C"
              fontFamily="'JetBrains Mono', Consolas, monospace"
              fontSize="13"
              fontWeight="700"
              letterSpacing="0.8"
            >
              {twoLinePlate[1]}
            </text>
          </>
        ) : (
          <text
            x="60"
            y="25.5"
            textAnchor="middle"
            fill="#1F1A1C"
            fontFamily="'JetBrains Mono', Consolas, monospace"
            fontSize="13.5"
            fontWeight="700"
            letterSpacing="0.6"
          >
            {plateDisplay}
          </text>
        )}
      </svg>
    </div>
  );
}

function StatusBadge({ status }: { status: VisitStatus }) {
  if (status === "ALERT") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-[4px] border border-[#E11D48] bg-[#FFFFFF] px-2 py-0.5 text-xs font-semibold text-[#E11D48]">
        <AlertCircle aria-hidden="true" className="h-3 w-3" />
        Cần kiểm tra
      </span>
    );
  }
  if (status === "PARKED" || status === "GUIDING") {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-[4px] border border-[#ECE6E8] bg-[#FAF7F8] px-2 py-0.5 text-xs font-medium text-[#1F1A1C]">
        <span
          aria-hidden="true"
          className="h-1.5 w-1.5 rounded-full bg-[#1F1A1C]"
        />
        Đang đỗ
      </span>
    );
  }
  return (
    <span className="inline-flex items-center rounded-[4px] border border-[#ECE6E8] bg-[#FFFFFF] px-2 py-0.5 text-xs font-medium text-[#6B6266]">
      Đã ra
    </span>
  );
}

function VisitsTableSkeleton() {
  return (
    <section
      aria-label="Đang tải danh sách xe vào ra"
      className="rounded-[8px] border border-[#ECE6E8] bg-[#FFFFFF] p-5 sm:p-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-4 pb-5">
        <div className="space-y-2">
          <Skeleton className="h-3 w-28 rounded-[4px]" />
          <Skeleton className="h-5 w-52 rounded-[4px]" />
        </div>
        <div className="flex gap-2">
          <Skeleton className="h-8 w-32 rounded-[8px]" />
          <Skeleton className="h-8 w-32 rounded-[8px]" />
          <Skeleton className="h-8 w-32 rounded-[8px]" />
        </div>
      </div>

      {/* Skeleton bảng trên desktop */}
      <div className="hidden space-y-3 border-t border-[#ECE6E8] pt-4 md:block">
        {[1, 2, 3, 4, 5].map((row) => (
          <div
            key={row}
            className="flex items-center justify-between gap-4 py-2"
          >
            <Skeleton className="h-[36px] w-[96px] rounded-[3px]" />
            <Skeleton className="h-4 w-28 rounded-[4px]" />
            <Skeleton className="h-4 w-24 rounded-[4px]" />
            <Skeleton className="h-4 w-20 rounded-[4px]" />
            <Skeleton className="h-4 w-20 rounded-[4px]" />
            <Skeleton className="h-4 w-20 rounded-[4px]" />
            <Skeleton className="h-6 w-24 rounded-[4px]" />
          </div>
        ))}
      </div>

      {/* Skeleton danh sách thẻ trên <= 768px */}
      <div className="space-y-3 md:hidden">
        {[1, 2, 3].map((card) => (
          <div
            key={card}
            className="rounded-[8px] border border-[#ECE6E8] p-3.5 space-y-3"
          >
            <div className="flex items-center justify-between">
              <Skeleton className="h-[36px] w-[96px] rounded-[3px]" />
              <Skeleton className="h-6 w-24 rounded-[4px]" />
            </div>
            <Skeleton className="h-4 w-44 rounded-[4px]" />
            <Skeleton className="h-3.5 w-full rounded-[4px]" />
          </div>
        ))}
      </div>
    </section>
  );
}

const PAGE_SIZE = 5;

export function RecentVisitsTable({
  visits,
  isLoading = false,
  searchQuery,
  selectedHour,
  activeLotCode,
  onResetGlobalFilters,
}: RecentVisitsTableProps) {
  const [zoneFilter, setZoneFilter] = React.useState<string>("ALL");
  const [typeFilter, setTypeFilter] = React.useState<string>("ALL");
  const [timeFilter, setTimeFilter] = React.useState<TimeRangeFilter>("all");
  const [page, setPage] = React.useState(1);

  // Đồng bộ nhanh bộ lọc khu vực khi người dùng chuyển vòng tròn sang Dãy A hoặc Dãy B
  React.useEffect(() => {
    if (activeLotCode === "DAY-A" || activeLotCode === "DAY-B") {
      setZoneFilter(activeLotCode);
    } else if (activeLotCode === "BAI-6O") {
      setZoneFilter("ALL");
    }
  }, [activeLotCode]);

  // Reset về trang 1 mỗi khi điều kiện lọc đổi
  React.useEffect(() => {
    setPage(1);
  }, [zoneFilter, typeFilter, timeFilter, searchQuery, selectedHour]);

  if (isLoading) {
    return <VisitsTableSkeleton />;
  }

  const normalizedQuery = searchQuery.replace(/[^A-Z0-9]/gi, "").toUpperCase();

  const filtered = visits.filter((item) => {
    if (zoneFilter !== "ALL" && item.zoneGroup !== zoneFilter) {
      return false;
    }
    if (typeFilter !== "ALL" && item.vehicleType !== typeFilter) {
      return false;
    }
    if (selectedHour !== null && item.entryHour !== selectedHour) {
      return false;
    }
    if (timeFilter === "morning" && !(item.entryHour >= 6 && item.entryHour < 12)) {
      return false;
    }
    if (timeFilter === "afternoon" && !(item.entryHour >= 12 && item.entryHour < 18)) {
      return false;
    }
    if (timeFilter === "evening" && !(item.entryHour >= 18 || item.entryHour < 6)) {
      return false;
    }
    if (normalizedQuery) {
      const matchPlate = item.plate.toUpperCase().includes(normalizedQuery);
      const matchRfid = item.rfidUid.toUpperCase().includes(normalizedQuery);
      const matchSlot = item.slotCode.toUpperCase().includes(normalizedQuery);
      if (!matchPlate && !matchRfid && !matchSlot) return false;
    }
    return true;
  });

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const startIdx = (safePage - 1) * PAGE_SIZE;
  const pageItems = filtered.slice(startIdx, startIdx + PAGE_SIZE);

  const hasActiveFilters =
    zoneFilter !== "ALL" ||
    typeFilter !== "ALL" ||
    timeFilter !== "all" ||
    Boolean(normalizedQuery) ||
    selectedHour !== null;

  const handleClearAllFilters = () => {
    setZoneFilter("ALL");
    setTypeFilter("ALL");
    setTimeFilter("all");
    onResetGlobalFilters?.();
  };

  return (
    <section
      aria-label="Bảng xe vào ra gần nhất"
      className="rounded-[8px] border border-[#ECE6E8] bg-[#FFFFFF]"
    >
      {/* Thanh tiêu đề & bộ lọc */}
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-[#ECE6E8] p-5 sm:px-6">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#6B6266]">
            NHẬT KÝ SQLITE · CAMERA OCR &amp; THẺ RFID RC522
          </p>
          <h2 className="mt-1 text-lg font-semibold tracking-[-0.01em] text-[#1F1A1C]">
            Lượt xe vào / ra gần nhất
          </h2>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {/* Lọc theo bãi / dãy ô */}
          <select
            aria-label="Lọc theo dãy ô đỗ"
            value={zoneFilter}
            onChange={(e) => setZoneFilter(e.target.value)}
            className="h-8 rounded-[8px] border border-[#ECE6E8] bg-[#FAF7F8] px-2.5 text-xs font-medium text-[#1F1A1C] transition-colors hover:border-[#6B6266]"
          >
            <option value="ALL">Tất cả dãy (A1–B3)</option>
            <option value="DAY-A">Dãy A · Bên trái (A1–A3)</option>
            <option value="DAY-B">Dãy B · Bên phải (B1–B3)</option>
          </select>

          {/* Lọc theo loại xe */}
          <select
            aria-label="Lọc theo loại xe"
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            className="h-8 rounded-[8px] border border-[#ECE6E8] bg-[#FAF7F8] px-2.5 text-xs font-medium text-[#1F1A1C] transition-colors hover:border-[#6B6266]"
          >
            <option value="ALL">Tất cả loại xe</option>
            {(
              ["Ô tô con", "SUV / CUV", "Bán tải", "Vé tháng RFID"] as VehicleCategory[]
            ).map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </select>

          {/* Lọc theo khoảng thời gian */}
          <select
            aria-label="Lọc theo khoảng thời gian"
            value={timeFilter}
            onChange={(e) => setTimeFilter(e.target.value as TimeRangeFilter)}
            className="h-8 rounded-[8px] border border-[#ECE6E8] bg-[#FAF7F8] px-2.5 text-xs font-medium text-[#1F1A1C] transition-colors hover:border-[#6B6266]"
          >
            <option value="all">Cả ngày (00h – 24h)</option>
            <option value="morning">Ca sáng (06h – 12h)</option>
            <option value="afternoon">Ca chiều (12h – 18h)</option>
            <option value="evening">Ca tối (18h – 06h)</option>
          </select>

          {hasActiveFilters && (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={handleClearAllFilters}
              className="gap-1.5 text-xs"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Đặt lại lọc
            </Button>
          )}
        </div>
      </div>

      {/* Empty state khi không có kết quả khớp */}
      {filtered.length === 0 ? (
        <div className="flex flex-col items-center justify-center px-6 py-12 text-center">
          <div className="flex h-10 w-10 items-center justify-center rounded-full border border-[#ECE6E8] bg-[#FAF7F8] text-[#6B6266]">
            <FilterX className="h-4 w-4" />
          </div>
          <h3 className="mt-3 text-sm font-semibold text-[#1F1A1C]">
            Không tìm thấy lượt xe phù hợp
          </h3>
          <p className="mt-1 max-w-sm text-xs text-[#6B6266]">
            Không có bản ghi nào khớp với điều kiện lọc hoặc biển số đang tìm kiếm.
          </p>
          {hasActiveFilters && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={handleClearAllFilters}
              className="mt-4"
            >
              Xóa bộ lọc
            </Button>
          )}
        </div>
      ) : (
        <>
          {/* Bảng chuẩn cho màn hình > 768px */}
          <div className="hidden overflow-x-auto md:block">
            <table className="w-full border-collapse text-left">
              <thead>
                <tr className="border-b border-[#ECE6E8] bg-[#FAF7F8]">
                  <th className="px-6 py-3 text-[11px] font-semibold uppercase tracking-[0.06em] text-[#6B6266]">
                    Ảnh biển số
                  </th>
                  <th className="px-4 py-3 text-[11px] font-semibold uppercase tracking-[0.06em] text-[#6B6266]">
                    Biển số
                  </th>
                  <th className="px-4 py-3 text-[11px] font-semibold uppercase tracking-[0.06em] text-[#6B6266]">
                    Loại xe
                  </th>
                  <th className="px-4 py-3 text-[11px] font-semibold uppercase tracking-[0.06em] text-[#6B6266]">
                    Giờ vào
                  </th>
                  <th className="px-4 py-3 text-[11px] font-semibold uppercase tracking-[0.06em] text-[#6B6266]">
                    Giờ ra
                  </th>
                  <th className="px-4 py-3 text-right text-[11px] font-semibold uppercase tracking-[0.06em] text-[#6B6266]">
                    Phí
                  </th>
                  <th className="px-6 py-3 text-right text-[11px] font-semibold uppercase tracking-[0.06em] text-[#6B6266]">
                    Trạng thái
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#ECE6E8] text-sm">
                {pageItems.map((row) => (
                  <tr
                    key={row.id}
                    className="transition-colors hover:bg-[#FAF7F8]"
                  >
                    <td className="px-6 py-3.5 align-middle">
                      <PlateCropThumbnail
                        plateDisplay={row.plateDisplay}
                        twoLinePlate={row.twoLinePlate}
                      />
                    </td>
                    <td className="px-4 py-3.5 align-middle">
                      <div className="font-mono text-sm font-semibold tracking-[0.03em] text-[#1F1A1C]">
                        {row.plateDisplay}
                      </div>
                      <div className="tnum mt-0.5 text-xs text-[#6B6266]">
                        Ô{" "}
                        <span className="font-semibold text-[#1F1A1C]">
                          {row.slotCode}
                        </span>{" "}
                        · RFID{" "}
                        <span className="font-mono">{row.rfidUid || "—"}</span>
                      </div>
                    </td>
                    <td className="px-4 py-3.5 align-middle text-[#1F1A1C]">
                      <div>{row.vehicleType}</div>
                      {row.statusNote && (
                        <div
                          className={cn(
                            "mt-0.5 text-xs",
                            row.status === "ALERT"
                              ? "text-[#E11D48]"
                              : "text-[#6B6266]"
                          )}
                        >
                          {row.statusNote}
                        </div>
                      )}
                    </td>
                    <td className="tnum px-4 py-3.5 align-middle font-mono text-xs text-[#1F1A1C]">
                      {row.entryTime}
                    </td>
                    <td className="tnum px-4 py-3.5 align-middle font-mono text-xs text-[#6B6266]">
                      {row.exitTime ?? "—"}
                    </td>
                    <td className="tnum px-4 py-3.5 text-right align-middle font-medium text-[#1F1A1C]">
                      {formatVnd(row.feeVnd, row.isMonthly)}
                    </td>
                    <td className="px-6 py-3.5 text-right align-middle">
                      <StatusBadge status={row.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Danh sách thẻ (Card list) cho màn hình <= 768px */}
          <div className="divide-y divide-[#ECE6E8] md:hidden">
            {pageItems.map((row) => (
              <article key={row.id} className="p-4 space-y-3">
                <div className="flex items-center justify-between gap-3">
                  <div className="flex items-center gap-3">
                    <PlateCropThumbnail
                      plateDisplay={row.plateDisplay}
                      twoLinePlate={row.twoLinePlate}
                    />
                    <div>
                      <p className="font-mono text-sm font-semibold text-[#1F1A1C]">
                        {row.plateDisplay}
                      </p>
                      <p className="text-xs text-[#6B6266]">
                        Ô{" "}
                        <span className="font-semibold text-[#1F1A1C]">
                          {row.slotCode}
                        </span>{" "}
                        · {row.vehicleType}
                      </p>
                    </div>
                  </div>
                  <StatusBadge status={row.status} />
                </div>

                <dl className="grid grid-cols-3 gap-2 rounded-[6px] border border-[#ECE6E8] bg-[#FAF7F8] px-3 py-2 text-xs">
                  <div>
                    <dt className="text-[10px] font-semibold uppercase text-[#6B6266]">
                      Giờ vào
                    </dt>
                    <dd className="tnum mt-0.5 font-mono text-[#1F1A1C]">
                      {row.entryTime}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[10px] font-semibold uppercase text-[#6B6266]">
                      Giờ ra
                    </dt>
                    <dd className="tnum mt-0.5 font-mono text-[#6B6266]">
                      {row.exitTime ?? "—"}
                    </dd>
                  </div>
                  <div className="text-right">
                    <dt className="text-[10px] font-semibold uppercase text-[#6B6266]">
                      Phí
                    </dt>
                    <dd className="tnum mt-0.5 font-semibold text-[#1F1A1C]">
                      {formatVnd(row.feeVnd, row.isMonthly)}
                    </dd>
                  </div>
                </dl>

                {row.statusNote && (
                  <p
                    className={cn(
                      "text-xs",
                      row.status === "ALERT"
                        ? "font-medium text-[#E11D48]"
                        : "text-[#6B6266]"
                    )}
                  >
                    {row.statusNote}
                  </p>
                )}
              </article>
            ))}
          </div>

          {/* Phân trang */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#ECE6E8] px-5 py-3.5 sm:px-6">
            <p className="tnum text-xs text-[#6B6266]">
              Hiển thị{" "}
              <span className="font-semibold text-[#1F1A1C]">
                {startIdx + 1}–{Math.min(startIdx + PAGE_SIZE, filtered.length)}
              </span>{" "}
              trên{" "}
              <span className="font-semibold text-[#1F1A1C]">
                {filtered.length}
              </span>{" "}
              lượt xe
            </p>

            <div className="flex items-center gap-1.5">
              <Button
                type="button"
                variant="outline"
                size="iconCircle"
                className="h-8 w-8"
                disabled={safePage <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                aria-label="Trang trước"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
              </Button>

              {Array.from({ length: totalPages }, (_, idx) => idx + 1).map(
                (p) => {
                  const isCurrent = p === safePage;
                  return (
                    <button
                      key={p}
                      type="button"
                      aria-current={isCurrent ? "page" : undefined}
                      onClick={() => setPage(p)}
                      className={cn(
                        "tnum inline-flex h-8 w-8 items-center justify-center rounded-full border text-xs font-semibold transition-colors",
                        isCurrent
                          ? "border-[#E11D48] bg-[#FFFFFF] text-[#E11D48]"
                          : "border-[#ECE6E8] bg-[#FFFFFF] text-[#6B6266] hover:border-[#1F1A1C] hover:text-[#1F1A1C]"
                      )}
                    >
                      {p}
                    </button>
                  );
                }
              )}

              <Button
                type="button"
                variant="outline"
                size="iconCircle"
                className="h-8 w-8"
                disabled={safePage >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                aria-label="Trang sau"
              >
                <ChevronRight className="h-3.5 w-3.5" />
              </Button>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
