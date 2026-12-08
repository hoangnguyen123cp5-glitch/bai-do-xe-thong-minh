import * as React from "react";
import {
  AlertTriangle,
  CheckCircle2,
  CloudOff,
  Edit3,
  LockOpen,
  LogOut,
  RefreshCw,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import { GateCameraPair } from "@/components/guard/GateCameraPair";
import {
  EditPlateModal,
  EndShiftModal,
  IncidentAndLostTicketModal,
  MismatchAlertBanner,
} from "@/components/guard/GuardExceptionModals";
import {
  GUARD_SCENARIOS,
  INITIAL_RECENT_LANE_VISITS,
  type CustomerBadgeKind,
  type GuardScenarioId,
  type LaneRecentPass,
  type ParkedLookupVehicle,
  appendGuardAuditEvent,
  formatCurrencyVnd,
  normalizePlateCompare,
  playMismatchWarningTone,
  saveShiftHandover,
} from "@/data/mockGuardGate";
import { type AuthSession } from "@/lib/authRouter";
import { cn } from "@/lib/utils";

export interface GuardScreenProps {
  session: AuthSession;
  onLogout: () => void;
}

function nowHHMM(): string {
  const d = new Date();
  return `${String(d.getHours()).padStart(2, "0")}:${String(
    d.getMinutes()
  ).padStart(2, "0")}`;
}

function StatusLight({
  label,
  ok,
  warn = false,
}: {
  label: string;
  ok: boolean;
  warn?: boolean;
}) {
  return (
    <span className="inline-flex items-center gap-2 text-[18px] font-semibold text-[#1F1A1C]">
      <span
        aria-hidden="true"
        className={cn(
          "h-3 w-3 rounded-full",
          ok ? "bg-[#16A34A]" : warn ? "bg-[#D97706]" : "bg-[#DC2626]"
        )}
      />
      <span>{label}</span>
    </span>
  );
}

function CustomerTypeBadge({
  kind,
  text,
}: {
  kind: CustomerBadgeKind;
  text: string;
}) {
  if (kind === "MONTHLY_VALID") {
    return (
      <div className="inline-flex min-h-[56px] items-center rounded-[8px] border-2 border-[#16A34A] bg-[#FFFFFF] px-4 py-1.5 text-[20px] font-bold text-[#16A34A]">
        {text}
      </div>
    );
  }
  if (kind === "MONTHLY_EXPIRED") {
    return (
      <div className="inline-flex min-h-[56px] items-center rounded-[8px] border-2 border-[#DC2626] bg-[#FFFFFF] px-4 py-1.5 text-[20px] font-bold text-[#DC2626]">
        {text}
      </div>
    );
  }
  return (
    <div className="inline-flex min-h-[56px] items-center rounded-[8px] border-2 border-[#1F1A1C] bg-[#FAF7F8] px-4 py-1.5 text-[20px] font-bold text-[#1F1A1C]">
      {text}
    </div>
  );
}

export function GuardScreen({ session, onLogout }: GuardScreenProps) {
  const [scenarioId, setScenarioId] =
    React.useState<GuardScenarioId>("monthly_valid");
  const currentScenario = GUARD_SCENARIOS[scenarioId];

  const [exitPlate, setExitPlate] = React.useState(currentScenario.exitPlate);
  const [mismatchConfirmed, setMismatchConfirmed] = React.useState(false);
  const [lastActionBanner, setLastActionBanner] = React.useState<{
    tone: "pass" | "reject" | "warn";
    text: string;
  } | null>(null);

  // Mô phỏng trạng thái kết nối phần cứng & chế độ xử lý Offline
  const [serverOnline, setServerOnline] = React.useState(true);
  const [cameraOnline, setCameraOnline] = React.useState(true);
  const [barrierOnline] = React.useState(true);
  const [offlinePendingCount, setOfflinePendingCount] = React.useState(0);

  // Lịch sử 5 lượt gần nhất của làn + bộ đếm ca trực
  const [recentPasses, setRecentPasses] = React.useState<LaneRecentPass[]>(
    INITIAL_RECENT_LANE_VISITS
  );
  const [shiftVehicles, setShiftVehicles] = React.useState(42);
  const [shiftSystemCash, setShiftSystemCash] = React.useState(945000);

  // Hộp thoại ngoại lệ
  const [showEditPlate, setShowEditPlate] = React.useState(false);
  const [incidentModalTab, setIncidentModalTab] = React.useState<
    "lost_ticket" | "manual_open" | null
  >(null);
  const [showEndShift, setShowEndShift] = React.useState(false);

  // Khi chuyển kịch bản kiểm thử
  const selectScenario = React.useCallback((nextId: GuardScenarioId) => {
    const nextCase = GUARD_SCENARIOS[nextId];
    setScenarioId(nextId);
    setExitPlate(nextCase.exitPlate);
    setMismatchConfirmed(false);
    setLastActionBanner(null);
    if (
      normalizePlateCompare(nextCase.exitPlate) !==
      normalizePlateCompare(nextCase.entryPlate)
    ) {
      playMismatchWarningTone();
    }
  }, []);

  const isPlateMismatch =
    normalizePlateCompare(exitPlate) !==
    normalizePlateCompare(currentScenario.entryPlate);
  const requiresMismatchConfirm = isPlateMismatch && !mismatchConfirmed;

  const anyModalOpen =
    showEditPlate || incidentModalTab !== null || showEndShift;

  const recordPassOutcome = React.useCallback(
    (
      plate: string,
      customerLabel: string,
      feeCollected: number,
      outcome: LaneRecentPass["outcome"],
      bannerText: string,
      tone: "pass" | "reject" | "warn"
    ) => {
      const synced = serverOnline;
      const newEntry: LaneRecentPass = {
        id: `pass-${Date.now()}`,
        passTime: nowHHMM(),
        plate,
        customerLabel,
        feeCollected,
        outcome,
        synced,
      };
      setRecentPasses((prev) => [newEntry, ...prev].slice(0, 5));
      if (outcome !== "REJECT") {
        setShiftVehicles((c) => c + 1);
        setShiftSystemCash((cash) => cash + feeCollected);
      }
      if (!synced) {
        setOfflinePendingCount((n) => n + 1);
      }
      setLastActionBanner({ tone, text: bannerText });
    },
    [serverOnline]
  );

  const handleOpenBarrierNormal = React.useCallback(() => {
    if (requiresMismatchConfirm) {
      playMismatchWarningTone();
      setLastActionBanner({
        tone: "warn",
        text: "Bắt buộc xác nhận cảnh báo LỆCH BIỂN SỐ trước khi mở barrie!",
      });
      return;
    }
    const label =
      currentScenario.customerKind === "MONTHLY_VALID"
        ? "Vé tháng"
        : "Khách lượt";
    recordPassOutcome(
      exitPlate,
      label,
      currentScenario.feeDue,
      "PASS",
      `ĐÃ MỞ BARRIE CHO XE ${exitPlate} — THU ${formatCurrencyVnd(
        currentScenario.feeDue
      )}`,
      "pass"
    );
  }, [
    requiresMismatchConfirm,
    currentScenario.customerKind,
    currentScenario.feeDue,
    exitPlate,
    recordPassOutcome,
  ]);

  const handleRejectVehicle = React.useCallback(() => {
    appendGuardAuditEvent({
      id: `evt-${Date.now()}`,
      timestamp: nowHHMM(),
      guardName: session.fullName,
      laneName: session.laneName,
      type: "REJECT_EXIT",
      plate: exitPlate,
      detail: isPlateMismatch
        ? `Từ chối cho ra do lệch biển (Vào: ${currentScenario.entryPlate} / Ra: ${exitPlate})`
        : "Bảo vệ từ chối mở cổng tại chốt",
      amountVnd: 0,
      synced: serverOnline,
    });
    recordPassOutcome(
      exitPlate,
      "Từ chối qua cổng",
      0,
      "REJECT",
      `ĐÃ TỪ CHỐI XE ${exitPlate} — GIỮ BARRIE ĐÓNG & LƯU NHẬT KÝ`,
      "reject"
    );
  }, [
    session.fullName,
    session.laneName,
    exitPlate,
    isPlateMismatch,
    currentScenario.entryPlate,
    serverOnline,
    recordPassOutcome,
  ]);

  // Phím tắt toàn màn hình: Enter (Mở barrie), Esc (Từ chối / đóng modal), F2 (Sửa biển), F4 (Mất vé/Sự cố)
  React.useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (anyModalOpen) {
        if (event.key === "Escape") {
          event.preventDefault();
          setShowEditPlate(false);
          setIncidentModalTab(null);
          setShowEndShift(false);
        }
        return;
      }

      const tag = (event.target as HTMLElement | null)?.tagName;
      const inInput = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT";

      if (event.key === "F2") {
        event.preventDefault();
        setShowEditPlate(true);
      } else if (event.key === "F4") {
        event.preventDefault();
        setIncidentModalTab("lost_ticket");
      } else if (event.key === "Enter" && !inInput) {
        event.preventDefault();
        handleOpenBarrierNormal();
      } else if (event.key === "Escape" && !inInput) {
        event.preventDefault();
        handleRejectVehicle();
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [anyModalOpen, handleOpenBarrierNormal, handleRejectVehicle]);

  const handleSyncOfflineQueue = () => {
    setServerOnline(true);
    setOfflinePendingCount(0);
    setRecentPasses((prev) => prev.map((item) => ({ ...item, synced: true })));
    setLastActionBanner({
      tone: "pass",
      text: "Đã kết nối lại máy chủ Pi 3B và đồng bộ toàn bộ dữ liệu Offline.",
    });
  };

  return (
    <div
      className={cn(
        "flex min-h-screen flex-col bg-[#FAF7F8] text-[#1F1A1C]",
        requiresMismatchConfirm && "border-[8px] border-[#D97706] bg-[#FFFBEB]"
      )}
    >
      {/* 1. THANH TRÊN CỐ ĐỊNH CAO 56PX */}
      <header className="flex h-[56px] shrink-0 items-center justify-between border-b-2 border-[#CFC5C9] bg-[#FFFFFF] pl-4 pr-0">
        <div className="flex items-center gap-4">
          <span className="rounded-[6px] border-2 border-[#1F1A1C] bg-[#1F1A1C] px-3 py-1 text-[18px] font-bold tracking-[0.02em] text-[#FFFFFF]">
            {session.laneName}
          </span>
          <span className="text-[18px] font-semibold text-[#1F1A1C]">
            {session.fullName} ·{" "}
            <span className="text-[#6B6266]">{session.shiftName}</span>
          </span>
        </div>

        <div className="flex items-center gap-5">
          <div
            aria-label="Trạng thái kết nối thiết bị"
            className="hidden items-center gap-5 xl:flex"
          >
            <StatusLight label="Camera" ok={cameraOnline} />
            <StatusLight label="Barrier" ok={barrierOnline} />
            <StatusLight
              label={serverOnline ? "Máy chủ" : "Máy chủ (Offline)"}
              ok={serverOnline}
              warn={!serverOnline}
            />
          </div>

          <button
            type="button"
            onClick={() => setShowEndShift(true)}
            className="inline-flex h-[56px] min-w-[140px] items-center justify-center gap-2 border-l-2 border-[#CFC5C9] bg-[#FFFFFF] px-5 text-[18px] font-bold text-[#1F1A1C] hover:bg-[#FAF7F8]"
          >
            <LogOut className="h-5 w-5" />
            KẾT CA
          </button>
        </div>
      </header>

      {/* BANNER KHI MẤT KẾT NỐI MÁY CHỦ — VẪN CHO XỬ LÝ OFFLINE */}
      {!serverOnline && (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-3 border-b-2 border-[#D97706] bg-[#FFFBEB] px-4 py-2.5 text-[18px] text-[#1F1A1C]"
        >
          <div className="flex items-center gap-2.5 font-semibold">
            <CloudOff className="h-5 w-5 shrink-0 text-[#D97706]" />
            <span>
              MẤT KẾT NỐI MÁY CHỦ — Đang cho phép xử lý Offline tại chốt. Chờ
              đồng bộ:{" "}
              <strong className="tnum text-[#D97706]">
                {offlinePendingCount} lượt
              </strong>
              .
            </span>
          </div>
          <button
            type="button"
            onClick={handleSyncOfflineQueue}
            className="inline-flex min-h-[56px] items-center gap-2 rounded-[8px] border-2 border-[#D97706] bg-[#FFFFFF] px-4 text-[18px] font-bold text-[#1F1A1C]"
          >
            <RefreshCw className="h-5 w-5 text-[#D97706]" />
            Kết nối &amp; Đồng bộ lại
          </button>
        </div>
      )}

      {/* KHUNG CẢNH BÁO CAM BẮT BUỘC XÁC NHẬN KHI LỆCH BIỂN SỐ */}
      {requiresMismatchConfirm && (
        <div className="px-4 pt-3">
          <MismatchAlertBanner
            entryPlate={currentScenario.entryPlate}
            exitPlate={exitPlate}
            rfidUid={currentScenario.rfidUid}
            slotCode={currentScenario.slotCode}
            onRejectVehicle={handleRejectVehicle}
            onEditPlate={() => setShowEditPlate(true)}
            onConfirmAllow={() => {
              setMismatchConfirmed(true);
              appendGuardAuditEvent({
                id: `evt-${Date.now()}`,
                timestamp: nowHHMM(),
                guardName: session.fullName,
                laneName: session.laneName,
                type: "MISMATCH_RESOLVE",
                plate: exitPlate,
                detail: `Xác nhận cho qua sau khi kiểm tra lệch biển (Vào: ${currentScenario.entryPlate} / Ra: ${exitPlate})`,
                amountVnd: currentScenario.feeDue,
                synced: serverOnline,
              });
              setLastActionBanner({
                tone: "warn",
                text: "Đã xác nhận đối chiếu giấy tờ — bấm MỞ BARRIE (Enter) để cho xe qua.",
              });
            }}
          />
        </div>
      )}

      {/* VÙNG CHÍNH CHIA TRÁI (~60%) VÀ PHẢI (~40%) */}
      <main className="grid flex-1 grid-cols-1 gap-4 p-4 lg:grid-cols-12">
        {/* 2. CỘT TRÁI (~60% = 7/12 cột): Cặp ảnh Camera Vào/Ra + 5 lượt gần nhất */}
        <section className="flex flex-col justify-between gap-4 lg:col-span-7">
          <GateCameraPair
            exitPlate={exitPlate}
            entryPlate={currentScenario.entryPlate}
            exitTwoLine={
              exitPlate === currentScenario.exitPlate
                ? currentScenario.exitTwoLine
                : undefined
            }
            entryTwoLine={currentScenario.entryTwoLine}
            exitCaption={currentScenario.exitFrameCaption}
            entryCaption={currentScenario.entryFrameCaption}
            rfidUid={currentScenario.rfidUid}
            slotCode={currentScenario.slotCode}
            isMismatch={isPlateMismatch}
            onCameraOnlineChange={setCameraOnline}
            onOcrPlateDetected={(detected) => {
              setExitPlate(detected);
              setMismatchConfirmed(false);
            }}
          />

          {/* 4. DƯỚI: 5 LƯỢT XE GẦN NHẤT CỦA LÀN (Chỉ xem, không lọc, chữ >= 18px) */}
          <div className="rounded-[8px] border-2 border-[#CFC5C9] bg-[#FFFFFF]">
            <div className="flex items-center justify-between border-b border-[#ECE6E8] bg-[#FAF7F8] px-4 py-2">
              <h2 className="text-[18px] font-bold text-[#1F1A1C]">
                5 lượt xe gần nhất của làn
              </h2>
              <span className="text-[18px] text-[#6B6266]">Chỉ xem</span>
            </div>
            <ul className="divide-y divide-[#ECE6E8]">
              {recentPasses.map((item) => (
                <li
                  key={item.id}
                  className="flex flex-wrap items-center justify-between gap-3 px-4 py-2 text-[18px]"
                >
                  <div className="flex items-center gap-4">
                    <span className="tnum font-mono font-semibold text-[#6B6266]">
                      {item.passTime}
                    </span>
                    <span className="font-mono font-bold text-[#1F1A1C]">
                      {item.plate}
                    </span>
                    <span className="text-[#6B6266]">{item.customerLabel}</span>
                  </div>

                  <div className="flex items-center gap-4">
                    <span className="tnum font-mono font-bold text-[#1F1A1C]">
                      {formatCurrencyVnd(item.feeCollected)}
                    </span>
                    <span
                      className={cn(
                        "font-bold",
                        item.outcome === "REJECT"
                          ? "text-[#DC2626]"
                          : item.outcome === "PASS"
                          ? "text-[#16A34A]"
                          : "text-[#D97706]"
                      )}
                    >
                      {item.outcome === "REJECT"
                        ? "Từ chối"
                        : item.outcome === "MANUAL"
                        ? "Mở thủ công"
                        : item.outcome === "LOST_TICKET"
                        ? "Mất vé"
                        : "Đã qua"}
                      {!item.synced ? " (Offline)" : ""}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* 3. CỘT PHẢI (~40% = 5/12 cột): Biển số lớn + Loại khách + Phí + Nút chạm >= 56px */}
        <section className="flex flex-col justify-between gap-3.5 rounded-[8px] border-2 border-[#CFC5C9] bg-[#FFFFFF] p-4 lg:col-span-5">
          <div className="space-y-3.5">
            {/* Biển số nhận dạng 48–56px, bấm trực tiếp để sửa */}
            <div>
              <div className="flex items-center justify-between">
                <span className="text-[18px] font-bold text-[#6B6266]">
                  BIỂN SỐ NHẬN DẠNG (Bấm để sửa · F2)
                </span>
                {isPlateMismatch ? (
                  <span className="text-[18px] font-bold text-[#D97706]">
                    Khác biển lúc vào ({currentScenario.entryPlate})
                  </span>
                ) : (
                  <span className="text-[18px] font-bold text-[#16A34A]">
                    Khớp biển lúc vào
                  </span>
                )}
              </div>

              <button
                type="button"
                onClick={() => setShowEditPlate(true)}
                title="Bấm để sửa biển số (F2)"
                className={cn(
                  "mt-1.5 flex min-h-[78px] w-full items-center justify-between rounded-[8px] border-2 bg-[#FAF7F8] px-4 text-left",
                  isPlateMismatch ? "border-[#D97706]" : "border-[#1F1A1C]"
                )}
              >
                <span className="font-mono text-[48px] font-bold leading-none tracking-[0.03em] text-[#1F1A1C] xl:text-[54px]">
                  {exitPlate}
                </span>
                <Edit3 className="h-7 w-7 shrink-0 text-[#6B6266]" />
              </button>
            </div>

            {/* Badge loại khách lớn + Giờ vào & Thời gian đỗ */}
            <div className="flex flex-wrap items-center justify-between gap-2">
              <CustomerTypeBadge
                kind={currentScenario.customerKind}
                text={currentScenario.customerBadgeText}
              />
              <span className="font-mono text-[18px] font-semibold text-[#6B6266]">
                Ô {currentScenario.slotCode} · RFID {currentScenario.rfidUid}
              </span>
            </div>

            <div className="grid grid-cols-2 gap-3 rounded-[8px] border border-[#ECE6E8] bg-[#FAF7F8] px-4 py-3 text-[18px]">
              <div>
                <span className="text-[#6B6266]">Giờ vào: </span>
                <strong className="tnum font-mono text-[22px] text-[#1F1A1C]">
                  {currentScenario.entryTime}
                </strong>
              </div>
              <div>
                <span className="text-[#6B6266]">Thời gian đỗ: </span>
                <strong className="tnum text-[20px] text-[#1F1A1C]">
                  {currentScenario.durationText}
                </strong>
              </div>
            </div>

            {/* PHÍ PHẢI THU: Số rất lớn 52–60px */}
            <div className="rounded-[8px] border-2 border-[#1F1A1C] bg-[#FFFFFF] px-4 py-3">
              <p className="text-[18px] font-bold uppercase text-[#6B6266]">
                PHÍ PHẢI THU
              </p>
              <p className="tnum mt-1 font-mono text-[52px] font-bold leading-none text-[#1F1A1C] xl:text-[60px]">
                {formatCurrencyVnd(currentScenario.feeDue)}
              </p>
            </div>

            {/* Phản hồi thao tác vừa thực hiện */}
            {lastActionBanner && (
              <div
                role="status"
                className={cn(
                  "flex items-center gap-2.5 rounded-[8px] border-2 px-3.5 py-2.5 text-[18px] font-bold",
                  lastActionBanner.tone === "pass"
                    ? "border-[#16A34A] bg-[#FFFFFF] text-[#16A34A]"
                    : lastActionBanner.tone === "reject"
                    ? "border-[#DC2626] bg-[#FFFFFF] text-[#DC2626]"
                    : "border-[#D97706] bg-[#FFFBEB] text-[#1F1A1C]"
                )}
              >
                {lastActionBanner.tone === "pass" ? (
                  <CheckCircle2 className="h-6 w-6 shrink-0" />
                ) : lastActionBanner.tone === "reject" ? (
                  <XCircle className="h-6 w-6 shrink-0" />
                ) : (
                  <ShieldAlert className="h-6 w-6 shrink-0 text-[#D97706]" />
                )}
                <span>{lastActionBanner.text}</span>
              </div>
            )}
          </div>

          {/* CỤM NÚT HÀNH ĐỘNG (>= 56px, chỉ dùng màu ngữ nghĩa #16A34A / #DC2626 / #D97706) */}
          <div className="space-y-2.5 pt-1">
            {/* Nút chính xanh #16A34A to nhất */}
            <button
              type="button"
              onClick={handleOpenBarrierNormal}
              className={cn(
                "flex min-h-[68px] w-full items-center justify-center gap-3 rounded-[8px] border-2 px-5 text-[22px] font-bold text-[#FFFFFF]",
                requiresMismatchConfirm
                  ? "border-[#D97706] bg-[#D97706]"
                  : "border-[#16A34A] bg-[#16A34A]"
              )}
            >
              <span>
                {requiresMismatchConfirm
                  ? "CẦN XÁC NHẬN LỆCH BIỂN TRƯỚC KHI MỞ"
                  : "MỞ BARRIE — Enter"}
              </span>
            </button>

            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
              <button
                type="button"
                onClick={handleRejectVehicle}
                className="min-h-[58px] rounded-[8px] border-2 border-[#DC2626] bg-[#FFFFFF] px-3 text-[18px] font-bold text-[#DC2626]"
              >
                TỪ CHỐI – Esc
              </button>
              <button
                type="button"
                onClick={() => setShowEditPlate(true)}
                className="min-h-[58px] rounded-[8px] border-2 border-[#1F1A1C] bg-[#FFFFFF] px-3 text-[18px] font-bold text-[#1F1A1C]"
              >
                SỬA BIỂN – F2
              </button>
              <button
                type="button"
                onClick={() => setIncidentModalTab("lost_ticket")}
                className="min-h-[58px] rounded-[8px] border-2 border-[#D97706] bg-[#FFFFFF] px-3 text-[18px] font-bold text-[#D97706]"
              >
                MẤT VÉ / SỰ CỐ – F4
              </button>
            </div>

            <button
              type="button"
              onClick={() => setIncidentModalTab("manual_open")}
              className="flex min-h-[56px] w-full items-center justify-center gap-2 rounded-[8px] border-2 border-[#CFC5C9] bg-[#FAF7F8] px-4 text-[18px] font-semibold text-[#1F1A1C]"
            >
              <LockOpen className="h-5 w-5 text-[#D97706]" />
              Mở Barrier thủ công (bắt buộc chọn lý do)
            </button>
          </div>
        </section>
      </main>

      {/* THANH CHUYỂN NHANH 3 TRẠNG THÁI DỮ LIỆU GIẢ ĐỂ KIỂM THỬ BƯỚC 1 */}
      <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-[#CFC5C9] bg-[#FFFFFF] px-4 py-2 text-[18px]">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-bold text-[#6B6266]">Kiểm thử kịch bản:</span>
          {(
            ["monthly_valid", "visitor", "mismatch"] as GuardScenarioId[]
          ).map((id) => {
            const item = GUARD_SCENARIOS[id];
            const active = scenarioId === id;
            return (
              <button
                key={id}
                type="button"
                onClick={() => selectScenario(id)}
                className={cn(
                  "min-h-[56px] rounded-[8px] border-2 px-4 font-semibold",
                  active
                    ? "border-[#1F1A1C] bg-[#1F1A1C] text-[#FFFFFF]"
                    : "border-[#CFC5C9] bg-[#FAF7F8] text-[#1F1A1C]"
                )}
              >
                {item.scenarioLabel}
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setServerOnline((v) => !v)}
            className={cn(
              "min-h-[56px] rounded-[8px] border-2 px-4 font-semibold",
              !serverOnline
                ? "border-[#D97706] bg-[#FFFBEB] text-[#D97706]"
                : "border-[#CFC5C9] bg-[#FAF7F8] text-[#1F1A1C]"
            )}
          >
            {serverOnline ? "Giả lập Mất máy chủ" : "Đang Offline máy chủ"}
          </button>
          <button
            type="button"
            onClick={onLogout}
            className="min-h-[56px] rounded-[8px] border-2 border-[#CFC5C9] bg-[#FFFFFF] px-4 font-semibold text-[#6B6266]"
          >
            Đổi vai trò (/login)
          </button>
        </div>
      </footer>

      {/* CÁC HỘP THOẠI NGOẠI LỆ & KẾT CA */}
      {showEditPlate && (
        <EditPlateModal
          initialPlate={exitPlate}
          onClose={() => setShowEditPlate(false)}
          onSave={(newPlate, reason) => {
            const oldPlate = exitPlate;
            setExitPlate(newPlate);
            setShowEditPlate(false);
            appendGuardAuditEvent({
              id: `evt-${Date.now()}`,
              timestamp: nowHHMM(),
              guardName: session.fullName,
              laneName: session.laneName,
              type: "PLATE_EDIT",
              plate: newPlate,
              detail: `Sửa biển từ ${oldPlate} -> ${newPlate}. Lý do: ${reason}`,
              amountVnd: 0,
              synced: serverOnline,
            });
            setLastActionBanner({
              tone: "pass",
              text: `Đã sửa biển số thành ${newPlate} và lưu nhật ký kiểm soát.`,
            });
          }}
        />
      )}

      {incidentModalTab !== null && (
        <IncidentAndLostTicketModal
          initialTab={incidentModalTab}
          onClose={() => setIncidentModalTab(null)}
          onResolveLostTicket={(
            vehicle: ParkedLookupVehicle,
            totalFee: number,
            identityNote: string
          ) => {
            setIncidentModalTab(null);
            setExitPlate(vehicle.plate);
            setMismatchConfirmed(true);
            appendGuardAuditEvent({
              id: `evt-${Date.now()}`,
              timestamp: nowHHMM(),
              guardName: session.fullName,
              laneName: session.laneName,
              type: "LOST_TICKET",
              plate: vehicle.plate,
              detail: `Xử lý mất thẻ RFID (${vehicle.rfidUid}, Ô ${vehicle.slotCode}). Giấy tờ: ${identityNote}`,
              amountVnd: totalFee,
              synced: serverOnline,
            });
            recordPassOutcome(
              vehicle.plate,
              "Mất thẻ RFID",
              totalFee,
              "LOST_TICKET",
              `ĐÃ XỬ LÝ MẤT VÉ XE ${vehicle.plate} — THU ${formatCurrencyVnd(
                totalFee
              )} & MỞ BARRIE`,
              "warn"
            );
          }}
          onManualOpenBarrier={(reason: string, extraNote: string) => {
            setIncidentModalTab(null);
            appendGuardAuditEvent({
              id: `evt-${Date.now()}`,
              timestamp: nowHHMM(),
              guardName: session.fullName,
              laneName: session.laneName,
              type: "MANUAL_OPEN",
              plate: exitPlate,
              detail: `Mở thủ công: ${reason}${
                extraNote ? ` (${extraNote})` : ""
              }`,
              amountVnd: 0,
              synced: serverOnline,
            });
            recordPassOutcome(
              exitPlate,
              `Thủ công: ${reason}`,
              0,
              "MANUAL",
              `ĐÃ MỞ BARRIE THỦ CÔNG (${reason}) — ĐÃ GHI NHẬT KÝ QUẢN LÝ`,
              "warn"
            );
          }}
        />
      )}

      {showEndShift && (
        <EndShiftModal
          guardName={session.fullName}
          shiftName={session.shiftName}
          laneName={session.laneName}
          totalVehicles={shiftVehicles}
          systemExpectedCash={shiftSystemCash}
          onClose={() => setShowEndShift(false)}
          onConfirmHandover={(actualCash: number, note: string) => {
            saveShiftHandover({
              id: `shift-${Date.now()}`,
              closedAt: nowHHMM(),
              guardName: session.fullName,
              shiftName: session.shiftName,
              laneName: session.laneName,
              totalVehicles: shiftVehicles,
              systemExpectedCash: shiftSystemCash,
              actualCountedCash: actualCash,
              discrepancy: actualCash - shiftSystemCash,
              note,
            });
            setShowEndShift(false);
            onLogout();
          }}
        />
      )}
    </div>
  );
}
