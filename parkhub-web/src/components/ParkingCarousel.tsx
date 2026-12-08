import * as React from "react";
import {
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  Inbox,
  RefreshCw,
  WifiOff,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  type ParkingLot,
  getAvailableSpots,
  getOccupancyRate,
} from "@/data/mockParkingLots";
import { cn } from "@/lib/utils";

export interface ParkingCarouselProps {
  lots: ParkingLot[];
  selectedIndex: number;
  onSelectIndex: (index: number) => void;
  isLoading?: boolean;
  hardwareErrorOverride?: string | null;
  onRetryHardware?: () => void;
  onReloadEmpty?: () => void;
}

interface CircularGaugeProps {
  lot: ParkingLot;
  size: number;
  isActive: boolean;
  onClick: () => void;
}

function CircularGauge({ lot, size, isActive, onClick }: CircularGaugeProps) {
  const rate = getOccupancyRate(lot);
  const available = getAvailableSpots(lot);
  const isOver90 = rate > 90;
  const strokeWidth = isActive ? 7 : size >= 160 ? 5 : 4;
  const radius = (size - strokeWidth * 2) / 2;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference * (1 - rate / 100);

  // Chỉ dùng màu đỏ #E11D48 khi >90% (cảnh báo) hoặc mất kết nối; bình thường dùng mực chính #1F1A1C
  const ringStroke = isOver90 ? "#E11D48" : "#1F1A1C";

  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={isActive}
      aria-label={`${lot.shortName}: còn ${available} chỗ trống trên ${lot.capacity}, lấp đầy ${rate}%`}
      style={{ width: size, height: size }}
      className={cn(
        "group relative flex shrink-0 items-center justify-center rounded-full bg-[#FFFFFF] transition-transform duration-200",
        isActive ? "scale-100" : "opacity-80 hover:opacity-100"
      )}
    >
      <svg
        width={size}
        height={size}
        viewBox={`0 0 ${size} ${size}`}
        className="absolute inset-0 -rotate-90"
        aria-hidden="true"
      >
        {/* Vòng nền */}
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="#ECE6E8"
          strokeWidth={strokeWidth}
        />
        {/* Vòng tiến độ tỷ lệ lấp đầy */}
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={ringStroke}
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={dashOffset}
          className="transition-[stroke-dashoffset] duration-500 ease-out"
        />
      </svg>

      {/* Nội dung bên trong vòng tròn */}
      <div className="relative z-10 flex flex-col items-center justify-center px-4 text-center">
        {isActive ? (
          <>
            <span className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#6B6266]">
              CHỖ TRỐNG
            </span>
            <span className="tnum mt-1 text-[56px] font-bold leading-none tracking-[-0.03em] text-[#1F1A1C]">
              {available}
            </span>
            <div className="mt-2.5 flex items-center gap-1.5">
              <span
                aria-hidden="true"
                className={cn(
                  "h-1.5 w-1.5 rounded-full",
                  available > 0 ? "bg-[#16A34A]" : "bg-[#E11D48]"
                )}
              />
              <span
                className={cn(
                  "text-xs font-semibold",
                  available > 0 ? "text-[#16A34A]" : "text-[#E11D48]"
                )}
              >
                {available > 0 ? "Còn chỗ" : "Hết chỗ"}
              </span>
            </div>
            <span className="mt-3 max-w-[190px] truncate text-sm font-semibold text-[#1F1A1C]">
              {lot.shortName}
            </span>
            <span
              className={cn(
                "tnum mt-0.5 text-xs font-medium",
                isOver90 ? "text-[#E11D48]" : "text-[#6B6266]"
              )}
            >
              {rate}% lấp đầy
            </span>
          </>
        ) : size >= 156 ? (
          <>
            <span className="tnum text-[30px] font-bold leading-none text-[#1F1A1C]">
              {available}
            </span>
            <span className="mt-1.5 max-w-[120px] truncate text-xs font-semibold text-[#1F1A1C]">
              {lot.shortName}
            </span>
            <span
              className={cn(
                "tnum mt-0.5 text-[11px] font-medium",
                isOver90 ? "text-[#E11D48]" : "text-[#6B6266]"
              )}
            >
              {rate}%
            </span>
          </>
        ) : (
          <>
            <span className="tnum text-xl font-bold leading-none text-[#1F1A1C]">
              {available}
            </span>
            <span className="mt-1 max-w-[82px] truncate text-[11px] font-medium text-[#6B6266]">
              {lot.code}
            </span>
          </>
        )}
      </div>
    </button>
  );
}

function ParkingCarouselSkeleton() {
  return (
    <section
      aria-label="Đang tải danh sách bãi xe"
      className="grid grid-cols-1 items-center gap-8 py-8 lg:grid-cols-[230px_1fr_270px] lg:py-12"
    >
      {/* Trái: tiêu đề + 2 nút tròn */}
      <div className="space-y-4">
        <Skeleton className="h-3 w-28 rounded-[4px]" />
        <Skeleton className="h-8 w-52 rounded-[6px]" />
        <Skeleton className="h-7 w-40 rounded-[6px]" />
        <div className="flex items-center gap-2.5 pt-2">
          <Skeleton className="h-10 w-10 rounded-full" />
          <Skeleton className="h-10 w-10 rounded-full" />
        </div>
      </div>

      {/* Giữa: Skeleton hình tròn nhiều kích cỡ */}
      <div className="flex items-center justify-center gap-4 overflow-hidden py-2">
        <Skeleton className="hidden h-[112px] w-[112px] shrink-0 rounded-full border border-[#ECE6E8] xl:block" />
        <Skeleton className="hidden h-[164px] w-[164px] shrink-0 rounded-full border border-[#ECE6E8] sm:block" />
        <div className="flex h-[240px] w-[240px] shrink-0 flex-col items-center justify-center rounded-full border-[6px] border-[#ECE6E8] bg-[#FFFFFF] lg:h-[280px] lg:w-[280px]">
          <Skeleton className="h-3 w-16 rounded-[4px]" />
          <Skeleton className="mt-3 h-12 w-20 rounded-[6px]" />
          <Skeleton className="mt-3 h-3.5 w-28 rounded-[4px]" />
        </div>
        <Skeleton className="hidden h-[164px] w-[164px] shrink-0 rounded-full border border-[#ECE6E8] sm:block" />
        <Skeleton className="hidden h-[112px] w-[112px] shrink-0 rounded-full border border-[#ECE6E8] xl:block" />
      </div>

      {/* Phải: danh sách bullet */}
      <div className="space-y-4 border-t border-[#ECE6E8] pt-5 lg:border-l lg:border-t-0 lg:pl-7 lg:pt-0">
        {[1, 2, 3, 4].map((item) => (
          <div key={item} className="flex items-start gap-3">
            <Skeleton className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full" />
            <div className="flex-1 space-y-1.5">
              <Skeleton className="h-3 w-20 rounded-[4px]" />
              <Skeleton className="h-4 w-40 rounded-[4px]" />
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

export function ParkingCarousel({
  lots,
  selectedIndex,
  onSelectIndex,
  isLoading = false,
  hardwareErrorOverride = null,
  onRetryHardware,
  onReloadEmpty,
}: ParkingCarouselProps) {
  if (isLoading) {
    return <ParkingCarouselSkeleton />;
  }

  if (lots.length === 0) {
    return (
      <section className="py-10">
        <div className="mx-auto flex max-w-md flex-col items-center rounded-[8px] border border-[#ECE6E8] bg-[#FFFFFF] px-6 py-10 text-center">
          <div className="flex h-11 w-11 items-center justify-center rounded-full border border-[#ECE6E8] bg-[#FAF7F8] text-[#6B6266]">
            <Inbox className="h-5 w-5" />
          </div>
          <h2 className="mt-4 text-base font-semibold text-[#1F1A1C]">
            Chưa có bãi xe nào được cấu hình
          </h2>
          <p className="mt-1.5 text-sm text-[#6B6266]">
            Hệ thống chưa nhận được danh sách khu vực đỗ xe. Tải lại dữ liệu hoặc kiểm tra cấu hình máy chủ.
          </p>
          {onReloadEmpty && (
            <Button
              variant="outline"
              size="sm"
              className="mt-5 gap-2"
              onClick={onReloadEmpty}
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Tải lại danh sách bãi
            </Button>
          )}
        </div>
      </section>
    );
  }

  const safeIndex = ((selectedIndex % lots.length) + lots.length) % lots.length;
  const activeLot = lots[safeIndex];
  const activeRate = getOccupancyRate(activeLot);
  const activeAvailable = getAvailableSpots(activeLot);

  const handlePrev = () => {
    onSelectIndex((safeIndex - 1 + lots.length) % lots.length);
  };

  const handleNext = () => {
    onSelectIndex((safeIndex + 1) % lots.length);
  };

  // Sắp xếp 5 bãi đối xứng quanh bãi đang chọn (-2, -1, 0, +1, +2) cho màn hình desktop
  const orderedSlots = [-2, -1, 0, 1, 2]
    .filter((offset) => Math.abs(offset) < lots.length)
    .map((offset) => {
      const idx = (safeIndex + offset + lots.length) % lots.length;
      return { lot: lots[idx], index: idx, offset };
    });

  const hasHardwareIssue =
    Boolean(hardwareErrorOverride) ||
    !activeLot.hardware.cameraConnected ||
    !activeLot.hardware.barrierConnected;

  const hardwareErrorText =
    hardwareErrorOverride ||
    activeLot.hardware.message ||
    "Mất kết nối với thiết bị Camera hoặc Barrier tại khu vực này.";

  return (
    <section aria-label="Bộ chọn bãi đỗ xe" className="py-6 lg:py-10">
      {/* Cảnh báo mất kết nối Camera / Barrier — nền trắng, viền đỏ 1px, không tô đỏ diện rộng */}
      {hasHardwareIssue && (
        <div
          role="alert"
          className="mb-7 flex flex-wrap items-center justify-between gap-4 rounded-[8px] border border-[#E11D48] bg-[#FFFFFF] px-4 py-3"
        >
          <div className="flex items-start gap-3">
            <WifiOff
              aria-hidden="true"
              className="mt-0.5 h-4 w-4 shrink-0 text-[#E11D48]"
            />
            <div>
              <p className="text-sm font-semibold text-[#1F1A1C]">
                Mất kết nối Camera / Barrier —{" "}
                <span className="text-[#E11D48]">{activeLot.shortName}</span>
              </p>
              <p className="mt-0.5 text-xs text-[#6B6266]">
                {hardwareErrorText}
              </p>
            </div>
          </div>
          {onRetryHardware && (
            <Button
              variant="outlineAccent"
              size="sm"
              className="gap-1.5"
              onClick={onRetryHardware}
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Thử kết nối lại
            </Button>
          )}
        </div>
      )}

      <div className="grid grid-cols-1 items-center gap-8 lg:grid-cols-[230px_1fr_270px]">
        {/* Cột trái: Tiêu đề bãi đang chọn + 2 nút tròn viền mảnh ‹ › */}
        <div className="flex flex-col justify-between gap-5">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#6B6266]">
              {activeLot.zoneLabel}
            </p>
            <h1 className="mt-2 text-[26px] font-bold leading-[1.2] tracking-[-0.02em] text-[#1F1A1C] lg:text-[28px]">
              {activeLot.name}
            </h1>
            <p className="tnum mt-2 text-xs font-medium text-[#6B6266]">
              Bãi {String(safeIndex + 1).padStart(2, "0")} /{" "}
              {String(lots.length).padStart(2, "0")} · Mã {activeLot.code}
            </p>
          </div>

          <div className="flex items-center gap-2.5">
            <Button
              type="button"
              variant="outline"
              size="iconCircle"
              onClick={handlePrev}
              aria-label="Chọn bãi trước đó"
            >
              <ChevronLeft className="h-4 w-4" />
            </Button>
            <Button
              type="button"
              variant="outline"
              size="iconCircle"
              onClick={handleNext}
              aria-label="Chọn bãi tiếp theo"
            >
              <ChevronRight className="h-4 w-4" />
            </Button>
          </div>
        </div>

        {/* Cột giữa (Desktop >= 1024px): Hàng ngang các vòng tròn to ở giữa (~280px), nhỏ dần hai bên */}
        <div className="hidden items-center justify-center gap-4 lg:flex">
          {orderedSlots.map(({ lot, index, offset }) => {
            const abs = Math.abs(offset);
            const size = abs === 0 ? 280 : abs === 1 ? 164 : 112;
            const hideOnTightDesktop = abs === 2 ? "hidden xl:flex" : "flex";
            return (
              <div
                key={`${lot.id}-${offset}`}
                className={cn("items-center justify-center", hideOnTightDesktop)}
              >
                <CircularGauge
                  lot={lot}
                  size={size}
                  isActive={offset === 0}
                  onClick={() => onSelectIndex(index)}
                />
              </div>
            );
          })}
        </div>

        {/* Cột giữa (Tablet / 768px < 1024px): Chuyển thành dải lướt ngang các vòng tròn */}
        <div className="flex items-center gap-4 overflow-x-auto pb-2 pt-1 snap-x snap-mandatory no-scrollbar lg:hidden">
          {lots.map((lot, index) => {
            const isActive = index === safeIndex;
            return (
              <div key={lot.id} className="snap-center">
                <CircularGauge
                  lot={lot}
                  size={isActive ? 236 : 164}
                  isActive={isActive}
                  onClick={() => onSelectIndex(index)}
                />
              </div>
            );
          })}
        </div>

        {/* Cột phải: Danh sách bullet chấm đỏ gồm sức chứa, giờ mở cửa, số xe vé tháng, cảnh báo */}
        <div className="border-t border-[#ECE6E8] pt-5 lg:border-l lg:border-t-0 lg:pl-7 lg:pt-0">
          <ul className="space-y-4">
            <li className="flex items-start gap-3">
              <span
                aria-hidden="true"
                className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-[#E11D48]"
              />
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#6B6266]">
                  Sức chứa
                </p>
                <p className="tnum mt-0.5 text-sm font-semibold text-[#1F1A1C]">
                  {activeLot.capacity} chỗ{" "}
                  <span className="font-normal text-[#6B6266]">
                    · đang đỗ {activeLot.occupied} (
                    <span
                      className={cn(
                        activeRate > 90
                          ? "font-semibold text-[#E11D48]"
                          : "text-[#6B6266]"
                      )}
                    >
                      {activeRate}%
                    </span>
                    )
                  </span>
                </p>
              </div>
            </li>

            <li className="flex items-start gap-3">
              <span
                aria-hidden="true"
                className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-[#E11D48]"
              />
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#6B6266]">
                  Giờ mở cửa
                </p>
                <p className="tnum mt-0.5 text-sm font-semibold text-[#1F1A1C]">
                  {activeLot.openingHours}
                </p>
              </div>
            </li>

            <li className="flex items-start gap-3">
              <span
                aria-hidden="true"
                className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-[#E11D48]"
              />
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#6B6266]">
                  Số xe vé tháng
                </p>
                <p className="tnum mt-0.5 text-sm font-semibold text-[#1F1A1C]">
                  {activeLot.monthlyPassCount} xe{" "}
                  <span className="font-normal text-[#6B6266]">
                    · còn{" "}
                    <span
                      className={cn(
                        "font-semibold",
                        activeAvailable > 0
                          ? "text-[#16A34A]"
                          : "text-[#E11D48]"
                      )}
                    >
                      {activeAvailable} chỗ
                    </span>
                  </span>
                </p>
              </div>
            </li>

            <li className="flex items-start gap-3">
              <span
                aria-hidden="true"
                className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-[#E11D48]"
              />
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-[0.06em] text-[#6B6266]">
                  Cảnh báo hiện tại
                </p>
                {activeLot.warning ? (
                  <p className="mt-0.5 flex items-start gap-1.5 text-sm font-medium text-[#E11D48]">
                    <AlertTriangle
                      aria-hidden="true"
                      className="mt-0.5 h-3.5 w-3.5 shrink-0"
                    />
                    <span>{activeLot.warning}</span>
                  </p>
                ) : (
                  <p className="mt-0.5 text-sm text-[#6B6266]">
                    Không có cảnh báo. Camera và barrier ổn định.
                  </p>
                )}
              </div>
            </li>
          </ul>
        </div>
      </div>
    </section>
  );
}
