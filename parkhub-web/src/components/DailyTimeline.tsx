import * as React from "react";
import { Clock } from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { type HourlyTrafficPoint } from "@/data/mockTrafficData";
import { cn } from "@/lib/utils";

export interface DailyTimelineProps {
  points: HourlyTrafficPoint[];
  isLoading?: boolean;
  selectedHour: number | null;
  onSelectHour: (hour: number | null) => void;
}

function DailyTimelineSkeleton() {
  const heights = [
    14, 10, 8, 12, 18, 28, 44, 78, 92, 54, 42, 50, 68, 46, 38, 34, 52, 86, 76,
    46, 36, 30, 20, 12,
  ];
  return (
    <section
      aria-label="Đang tải biểu đồ lưu lượng theo giờ"
      className="rounded-[8px] border border-[#ECE6E8] bg-[#FFFFFF] p-5 sm:p-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-2">
          <Skeleton className="h-3 w-32 rounded-[4px]" />
          <Skeleton className="h-5 w-56 rounded-[4px]" />
        </div>
        <Skeleton className="h-4 w-44 rounded-[4px]" />
      </div>

      <div className="mt-7 border-t border-dashed border-[#ECE6E8] pt-6">
        <div className="flex h-32 items-end justify-between gap-2">
          {heights.map((h, index) => (
            <div
              key={index}
              className="flex flex-1 items-end justify-center gap-1"
            >
              <Skeleton
                style={{ height: `${h}%` }}
                className="w-[3px] rounded-t-[2px]"
              />
              <Skeleton
                style={{ height: `${Math.max(10, h - 18)}%` }}
                className="w-[3px] rounded-t-[2px]"
              />
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

export function DailyTimeline({
  points,
  isLoading = false,
  selectedHour,
  onSelectHour,
}: DailyTimelineProps) {
  if (isLoading) {
    return <DailyTimelineSkeleton />;
  }

  const totalEntries = points.reduce((acc, item) => acc + item.entries, 0);
  const totalExits = points.reduce((acc, item) => acc + item.exits, 0);

  if (points.length === 0 || (totalEntries === 0 && totalExits === 0)) {
    return (
      <section className="rounded-[8px] border border-[#ECE6E8] bg-[#FFFFFF] px-6 py-9 text-center">
        <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full border border-[#ECE6E8] bg-[#FAF7F8] text-[#6B6266]">
          <Clock className="h-4 w-4" />
        </div>
        <h2 className="mt-3 text-sm font-semibold text-[#1F1A1C]">
          Chưa có dữ liệu lưu lượng trong ngày
        </h2>
        <p className="mt-1 text-xs text-[#6B6266]">
          Biểu đồ giờ cao điểm sẽ hiển thị ngay khi có lượt xe đầu tiên đi qua cổng #01 hoặc #02.
        </p>
      </section>
    );
  }

  const maxVal = Math.max(
    1,
    ...points.map((item) => Math.max(item.entries, item.exits))
  );
  const focusedPoint =
    selectedHour !== null
      ? points.find((item) => item.hour === selectedHour) ?? null
      : null;

  const axisMarks = [0, 4, 8, 12, 16, 20, 24];

  return (
    <section
      aria-label="Trục thời gian trong ngày và lưu lượng xe theo giờ"
      className="rounded-[8px] border border-[#ECE6E8] bg-[#FFFFFF] p-5 sm:p-6"
    >
      {/* Header & chú giải */}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.08em] text-[#6B6266]">
            NHỊP VẬN HÀNH TRONG NGÀY · 00H – 24H
          </p>
          <h2 className="mt-1 text-lg font-semibold tracking-[-0.01em] text-[#1F1A1C]">
            Trục thời gian &amp; Lưu lượng qua 2 cổng RS-485
          </h2>
        </div>

        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-[#6B6266]">
          <span className="inline-flex items-center gap-1.5">
            <span
              aria-hidden="true"
              className="h-2 w-2 rounded-full bg-[#E11D48]"
            />
            <span>Giờ cao điểm</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span
              aria-hidden="true"
              className="h-2.5 w-[3px] rounded-[1px] bg-[#1F1A1C]"
            />
            <span className="tnum">Xe vào ({totalEntries})</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span
              aria-hidden="true"
              className="h-2.5 w-[3px] rounded-[1px] bg-[#B8AEB2]"
            />
            <span className="tnum">Xe ra ({totalExits})</span>
          </span>
        </div>
      </div>

      {/* Dòng thông tin khi chọn một khung giờ */}
      <div className="mt-3 flex min-h-[22px] flex-wrap items-center justify-between gap-2 text-xs">
        {focusedPoint ? (
          <div className="flex flex-wrap items-center gap-2 text-[#1F1A1C]">
            <span className="font-semibold text-[#E11D48]">
              Khung {focusedPoint.label}:
            </span>
            <span className="tnum">
              {focusedPoint.entries} lượt vào · {focusedPoint.exits} lượt ra
            </span>
            {focusedPoint.peakNote && (
              <span className="text-[#6B6266]">— {focusedPoint.peakNote}</span>
            )}
            <button
              type="button"
              onClick={() => onSelectHour(null)}
              className="ml-1 underline decoration-[#ECE6E8] underline-offset-4 text-[#6B6266] hover:text-[#1F1A1C]"
            >
              Bỏ chọn giờ
            </button>
          </div>
        ) : (
          <p className="text-[#6B6266]">
            Chấm đỏ đánh dấu khung giờ cao điểm tại cổng vào (#01) và cổng ra (#02). Bấm vào cột giờ bất kỳ để lọc chi tiết.
          </p>
        )}
      </div>

      {/* Vùng cuộn ngang mượt khi màn hình nhỏ (<= 768px) */}
      <div className="mt-5 overflow-x-auto pb-1 no-scrollbar">
        <div className="min-w-[620px]">
          {/* 1. Trục vạch đứt ngang 0h–24h + chấm đỏ đánh dấu giờ cao điểm */}
          <div className="relative pb-2 pt-3">
            {/* Nhãn mốc 0h, 4h, 8h, 12h, 16h, 20h, 24h */}
            <div className="mb-2.5 flex items-center justify-between text-[11px] font-medium text-[#6B6266] tnum">
              {axisMarks.map((mark) => (
                <span key={mark}>{String(mark).padStart(2, "0")}h</span>
              ))}
            </div>

            {/* Đường đứt ngang xuyên suốt 0h-24h */}
            <div className="relative flex items-center">
              <div
                aria-hidden="true"
                className="w-full border-t border-dashed border-[#D8CED1]"
              />
              {/* 24 điểm neo tương ứng 24 giờ trên trục đứt */}
              <div className="absolute inset-x-0 flex items-center justify-between">
                {points.map((pt) => {
                  const isSelected = selectedHour === pt.hour;
                  return (
                    <div
                      key={pt.hour}
                      className="flex flex-1 items-center justify-center"
                    >
                      {pt.isPeak ? (
                        <button
                          type="button"
                          onClick={() =>
                            onSelectHour(isSelected ? null : pt.hour)
                          }
                          title={`${pt.label}: ${pt.peakNote ?? "Giờ cao điểm"}`}
                          aria-label={`Giờ cao điểm ${pt.label}: ${pt.entries} xe vào, ${pt.exits} xe ra`}
                          className={cn(
                            "h-2.5 w-2.5 rounded-full bg-[#E11D48] ring-4 ring-[#FFFFFF] transition-transform",
                            isSelected ? "scale-125" : "hover:scale-110"
                          )}
                        />
                      ) : (
                        <span
                          aria-hidden="true"
                          className="h-1.5 w-1.5 rounded-full bg-[#ECE6E8]"
                        />
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          </div>

          {/* 2. Biểu đồ cột mảnh lượt xe vào / ra theo từng giờ */}
          <div
            role="list"
            aria-label="Lượt xe vào ra từ 00h đến 23h"
            className="mt-4 flex h-[136px] items-end justify-between border-b border-[#ECE6E8]"
          >
            {points.map((pt) => {
              const entryPct = Math.round((pt.entries / maxVal) * 100);
              const exitPct = Math.round((pt.exits / maxVal) * 100);
              const isSelected = selectedHour === pt.hour;

              return (
                <button
                  key={pt.hour}
                  type="button"
                  role="listitem"
                  aria-pressed={isSelected}
                  aria-label={`${pt.label}: ${pt.entries} xe vào, ${pt.exits} xe ra`}
                  onClick={() => onSelectHour(isSelected ? null : pt.hour)}
                  className={cn(
                    "group relative flex h-full flex-1 flex-col items-center justify-end px-0.5 pb-0 pt-2 transition-colors",
                    isSelected ? "bg-[#FAF7F8]" : "hover:bg-[#FAF7F8]"
                  )}
                >
                  <div className="flex h-[108px] items-end justify-center gap-[3px]">
                    {/* Cột mảnh Xe vào */}
                    <span
                      style={{
                        height:
                          pt.entries === 0 ? "2px" : `${Math.max(8, entryPct)}%`,
                      }}
                      className={cn(
                        "w-[3.5px] rounded-t-[1.5px] transition-all duration-300",
                        pt.entries === 0
                          ? "bg-[#ECE6E8]"
                          : isSelected
                          ? "bg-[#E11D48]"
                          : "bg-[#1F1A1C]"
                      )}
                    />
                    {/* Cột mảnh Xe ra */}
                    <span
                      style={{
                        height:
                          pt.exits === 0 ? "2px" : `${Math.max(8, exitPct)}%`,
                      }}
                      className={cn(
                        "w-[3.5px] rounded-t-[1.5px] transition-all duration-300",
                        pt.exits === 0 ? "bg-[#ECE6E8]" : "bg-[#B8AEB2]"
                      )}
                    />
                  </div>

                  {/* Vạch đỏ 2px dưới chân khi khung giờ đang chọn */}
                  {isSelected && (
                    <span
                      aria-hidden="true"
                      className="absolute inset-x-1 bottom-0 h-[2px] bg-[#E11D48]"
                    />
                  )}
                </button>
              );
            })}
          </div>

          {/* Nhãn 24 cột giờ bên dưới */}
          <div className="mt-2 flex items-center justify-between text-[10.5px] tnum">
            {points.map((pt) => {
              const isSelected = selectedHour === pt.hour;
              return (
                <span
                  key={pt.hour}
                  className={cn(
                    "flex-1 text-center",
                    isSelected
                      ? "font-semibold text-[#E11D48]"
                      : pt.isPeak
                      ? "font-medium text-[#1F1A1C]"
                      : "text-[#6B6266]"
                  )}
                >
                  {String(pt.hour).padStart(2, "0")}
                </span>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}
