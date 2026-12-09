import * as React from "react";
import {
  CheckCircle2,
  CloudOff,
  Edit3,
  FlaskConical,
  LockOpen,
  LogOut,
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
  LOST_TICKET_PENALTY_VND,
  PARKED_VEHICLES_FOR_LOST_TICKET,
  type CustomerBadgeKind,
  type GuardScenarioId,
  type LaneRecentPass,
  type ParkedLookupVehicle,
  formatCurrencyVnd,
  normalizePlateCompare,
  playMismatchWarningTone,
} from "@/data/mockGuardGate";
import { type AuthSession } from "@/lib/authRouter";
import {
  HOLD_CODE_LABEL,
  type GuardExitView,
  formatPlateVn,
  guardPost,
  useGuardLive,
} from "@/lib/guardApi";
import { cn } from "@/lib/utils";

export interface GuardScreenProps {
  session: AuthSession;
  onLogout: () => void;
}

/** Dữ liệu hiển thị cho xe đang ở cổng ra — dùng chung cho chế độ máy chủ thật và DEMO */
interface ExitViewModel {
  key: string;
  exitPlate: string;
  entryPlate: string;
  exitTwoLine?: [string, string];
  entryTwoLine?: [string, string];
  rfidUid: string;
  slotCode: string;
  customerKind: CustomerBadgeKind;
  customerBadgeText: string;
  entryTime: string;
  durationText: string;
  feeDue: number;
  exitFrameCaption: string;
  entryFrameCaption: string;
  /** id lượt chờ (EXIT_HOLD) nếu barie đang bị giữ; null = không có xe chờ */
  holdVisitId: number | null;
  holdCode: string;
  holdReason: string;
  entryImageUrl: string | null;
  isMismatch: boolean;
  hasVehicle: boolean;
}

type Banner = { tone: "pass" | "reject" | "warn"; text: string } | null;

function nowHHMM(): string {
  const d = new Date();
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

function StatusLight({ label, ok, warn = false }: { label: string; ok: boolean; warn?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2 text-[18px] font-semibold text-[#1F1A1C]">
      <span
        aria-hidden="true"
        className={cn("h-3 w-3 rounded-full", ok ? "bg-[#16A34A]" : warn ? "bg-[#D97706]" : "bg-[#DC2626]")}
      />
      <span>{label}</span>
    </span>
  );
}

function CustomerTypeBadge({ kind, text }: { kind: CustomerBadgeKind; text: string }) {
  const tone =
    kind === "MONTHLY_VALID"
      ? "border-[#16A34A] bg-[#FFFFFF] text-[#16A34A]"
      : kind === "MONTHLY_EXPIRED"
      ? "border-[#DC2626] bg-[#FFFFFF] text-[#DC2626]"
      : kind === "UNKNOWN"
      ? "border-[#D97706] bg-[#FFFBEB] text-[#1F1A1C]"
      : "border-[#1F1A1C] bg-[#FAF7F8] text-[#1F1A1C]";
  return (
    <div className={cn("inline-flex min-h-[56px] items-center rounded-[8px] border-2 px-4 py-1.5 text-[20px] font-bold", tone)}>
      {text}
    </div>
  );
}

function viewFromLive(item: GuardExitView | null): ExitViewModel {
  if (!item) {
    return {
      key: "idle",
      exitPlate: "—",
      entryPlate: "",
      rfidUid: "—",
      slotCode: "—",
      customerKind: "UNKNOWN",
      customerBadgeText: "CHƯA CÓ XE Ở CỔNG RA",
      entryTime: "—",
      durationText: "—",
      feeDue: 0,
      exitFrameCaption: "CAM CỔNG RA #02",
      entryFrameCaption: "ẢNH LÚC VÀO #01",
      holdVisitId: null,
      holdCode: "",
      holdReason: "",
      entryImageUrl: null,
      isMismatch: false,
      hasVehicle: false,
    };
  }
  const isHold = item.state === "EXIT_HOLD";
  return {
    key: `visit-${item.visit_id}`,
    exitPlate: formatPlateVn(item.plate),
    entryPlate: item.entry_plate ? formatPlateVn(item.entry_plate) : "",
    rfidUid: item.rfid_uid || item.entry_rfid || "—",
    slotCode: item.slot_name || "—",
    customerKind: item.customer_kind,
    customerBadgeText: item.badge_text,
    entryTime: item.entry_time || "—",
    durationText: item.duration_text || "—",
    feeDue: item.fee,
    exitFrameCaption: isHold
      ? `CAM CỔNG RA #02 · ĐANG GIỮ LƯỢT #${item.visit_id}`
      : `CAM CỔNG RA #02 · LƯỢT #${item.visit_id} ĐÃ MỞ`,
    entryFrameCaption: item.link_visit_id
      ? `ẢNH LÚC VÀO #01 · LƯỢT #${item.link_visit_id}${item.slot_name ? ` · Ô ${item.slot_name}` : ""}`
      : "KHÔNG TÌM THẤY LƯỢT VÀO",
    holdVisitId: isHold ? item.visit_id : null,
    holdCode: isHold ? item.hold_code : "",
    holdReason: isHold ? item.reason : "",
    entryImageUrl: item.has_entry_snapshot ? `/api/snapshot/${item.link_visit_id}.jpg` : null,
    isMismatch: isHold && item.hold_code === "LECH_BIEN",
    hasVehicle: true,
  };
}

function recentFromLive(item: GuardExitView): LaneRecentPass {
  const rejected = item.state === "CANCELLED";
  const lost = item.reason.includes("[MAT_THE]") || item.reason.startsWith("Mất thẻ");
  const manual = item.reason.includes("Mở thủ công");
  return {
    id: `visit-${item.visit_id}`,
    passTime: (item.exit_time !== "—" ? item.exit_time : item.created_at).slice(-8, -3) || "—",
    plate: formatPlateVn(item.plate),
    customerLabel: rejected ? "Từ chối / tự hủy" : item.badge_text,
    feeCollected: rejected ? 0 : item.fee,
    outcome: rejected
      ? "REJECT"
      : item.state === "EXIT_OPENING"
      ? "OPENING"
      : lost
      ? "LOST_TICKET"
      : manual
      ? "MANUAL"
      : "PASS",
    synced: true,
  };
}

export function GuardScreen({ session, onLogout }: GuardScreenProps) {
  // ===== Nguồn dữ liệu: máy chủ web_bao_ve.py (thật) hoặc DEMO do người dùng chủ động bật =====
  const [demoMode, setDemoMode] = React.useState(false);
  const live = useGuardLive(session.fullName, !demoMode);
  const liveMode = !demoMode;

  const [banner, setBanner] = React.useState<Banner>(null);
  const [actionPending, setActionPending] = React.useState(false);
  const [mismatchConfirmedKey, setMismatchConfirmedKey] = React.useState<string | null>(null);
  const [cameraOnline, setCameraOnline] = React.useState(true);

  // Hộp thoại ngoại lệ
  const [showEditPlate, setShowEditPlate] = React.useState(false);
  const [incidentModalTab, setIncidentModalTab] = React.useState<"lost_ticket" | "manual_open" | null>(null);
  const [showEndShift, setShowEndShift] = React.useState(false);

  // ===== Trạng thái riêng của chế độ DEMO (không gửi lệnh tới barie) =====
  const [scenarioId, setScenarioId] = React.useState<GuardScenarioId>("monthly_valid");
  const [demoExitPlate, setDemoExitPlate] = React.useState(GUARD_SCENARIOS.monthly_valid.exitPlate);
  const [demoRecent, setDemoRecent] = React.useState<LaneRecentPass[]>(INITIAL_RECENT_LANE_VISITS);

  // Mở ca trực trên máy chủ khi vào màn hình (máy chủ không tạo trùng nếu ca đang mở)
  const shiftOpenedRef = React.useRef(false);
  React.useEffect(() => {
    if (!liveMode || !live.online || shiftOpenedRef.current) return;
    shiftOpenedRef.current = true;
    guardPost("/api/shift/open", { actor: session.fullName }).then((r) => {
      if (!r.ok) {
        shiftOpenedRef.current = false;
        setBanner({ tone: "warn", text: `Chưa mở được ca trực: ${r.message}` });
      }
    });
  }, [liveMode, live.online, session.fullName]);

  // ===== Xe hiện tại ở cổng ra =====
  const view: ExitViewModel = React.useMemo(() => {
    if (liveMode) return viewFromLive(live.data?.current ?? null);
    const sc = GUARD_SCENARIOS[scenarioId];
    const mismatch = normalizePlateCompare(demoExitPlate) !== normalizePlateCompare(sc.entryPlate);
    return {
      key: `demo-${sc.id}`,
      exitPlate: demoExitPlate,
      entryPlate: sc.entryPlate,
      exitTwoLine: demoExitPlate === sc.exitPlate ? sc.exitTwoLine : undefined,
      entryTwoLine: sc.entryTwoLine,
      rfidUid: sc.rfidUid,
      slotCode: sc.slotCode,
      customerKind: sc.customerKind,
      customerBadgeText: sc.customerBadgeText,
      entryTime: sc.entryTime,
      durationText: sc.durationText,
      feeDue: sc.feeDue,
      exitFrameCaption: sc.exitFrameCaption,
      entryFrameCaption: sc.entryFrameCaption,
      holdVisitId: 1,
      holdCode: mismatch ? "LECH_BIEN" : "",
      holdReason: "",
      entryImageUrl: null,
      isMismatch: mismatch,
      hasVehicle: true,
    };
  }, [liveMode, live.data, scenarioId, demoExitPlate]);

  const holdCount = live.data?.holds.length ?? 0;
  const requiresMismatchConfirm = view.isMismatch && mismatchConfirmedKey !== view.key;
  const anyModalOpen = showEditPlate || incidentModalTab !== null || showEndShift;
  const canControl = demoMode || (live.online && Boolean(live.data?.exit_gate.online));

  // Âm báo khi xuất hiện xe lệch biển mới
  const lastAlertKeyRef = React.useRef<string | null>(null);
  React.useEffect(() => {
    if (view.isMismatch && lastAlertKeyRef.current !== view.key) {
      lastAlertKeyRef.current = view.key;
      playMismatchWarningTone();
    }
  }, [view.isMismatch, view.key]);

  const runAction = React.useCallback(
    async (path: string, body: Record<string, unknown>, okTone: "pass" | "warn" | "reject", okText?: string) => {
      setActionPending(true);
      const r = await guardPost(path, { actor: session.fullName, ...body });
      setActionPending(false);
      // Thông điệp máy chủ chứa mã kỹ thuật; khi thành công hiển thị câu ngắn cho bảo vệ.
      setBanner({ tone: r.ok ? okTone : "reject", text: r.ok && okText ? okText : r.message });
      live.refresh();
      return r;
    },
    [session.fullName, live]
  );

  const pushDemoRecent = (entry: Omit<LaneRecentPass, "id" | "passTime" | "synced">, text: string, tone: "pass" | "warn" | "reject") => {
    setDemoRecent((prev) => [{ id: `demo-${Date.now()}`, passTime: nowHHMM(), synced: true, ...entry }, ...prev].slice(0, 5));
    setBanner({ tone, text: `[DEMO] ${text}` });
  };

  // ===== Hành động chính =====
  const handleOpenBarrier = React.useCallback(() => {
    if (actionPending) return;
    if (requiresMismatchConfirm) {
      playMismatchWarningTone();
      setBanner({ tone: "warn", text: "Bắt buộc xác nhận cảnh báo LỆCH BIỂN SỐ trước khi mở barie!" });
      return;
    }
    if (demoMode) {
      pushDemoRecent(
        { plate: view.exitPlate, customerLabel: view.customerBadgeText, feeCollected: view.feeDue, outcome: "PASS" },
        `Đã mở barie cho xe ${view.exitPlate} — thu ${formatCurrencyVnd(view.feeDue)}`,
        "pass"
      );
      return;
    }
    if (view.holdVisitId === null) {
      setBanner({
        tone: "warn",
        text: "Không có xe đang bị giữ ở cổng ra. Xe khớp lượt vào được mở tự động; cần mở ngoài luồng thì dùng 'Mở barie thủ công'.",
      });
      return;
    }
    runAction(
      "/api/guard/approve",
      {
        visit_id: view.holdVisitId,
        fee: view.feeDue,
        reason: view.isMismatch ? "Đã đối chiếu giấy tờ khi lệch biển" : "Bảo vệ xác nhận cho qua",
      },
      "pass",
      `ĐÃ MỞ BARIE CHO XE ${view.exitPlate} — THU ${formatCurrencyVnd(view.feeDue)}`
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [actionPending, requiresMismatchConfirm, demoMode, view, runAction]);

  const handleReject = React.useCallback(() => {
    if (actionPending) return;
    if (demoMode) {
      pushDemoRecent(
        { plate: view.exitPlate, customerLabel: "Từ chối qua cổng", feeCollected: 0, outcome: "REJECT" },
        `Đã từ chối xe ${view.exitPlate} — giữ barie đóng`,
        "reject"
      );
      return;
    }
    if (view.holdVisitId === null) {
      setBanner({ tone: "warn", text: "Không có xe đang bị giữ để từ chối." });
      return;
    }
    runAction(
      "/api/guard/reject",
      { visit_id: view.holdVisitId, reason: view.isMismatch ? "Từ chối do lệch biển số" : "Bảo vệ từ chối mở cổng" },
      "reject",
      `ĐÃ TỪ CHỐI XE ${view.exitPlate} — GIỮ BARIE ĐÓNG & LƯU NHẬT KÝ`
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [actionPending, demoMode, view, runAction]);

  const openEditPlate = React.useCallback(() => {
    if (!demoMode && view.holdVisitId === null) {
      setBanner({ tone: "warn", text: "Chỉ sửa biển cho xe đang bị giữ ở cổng ra." });
      return;
    }
    setShowEditPlate(true);
  }, [demoMode, view.holdVisitId]);

  // Phím tắt: Enter (Mở barie), Esc (Từ chối / đóng hộp thoại), F2 (Sửa biển), F4 (Mất vé/Sự cố)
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
        openEditPlate();
      } else if (event.key === "F4") {
        event.preventDefault();
        setIncidentModalTab("lost_ticket");
      } else if (event.key === "Enter" && !inInput) {
        event.preventDefault();
        handleOpenBarrier();
      } else if (event.key === "Escape" && !inInput) {
        event.preventDefault();
        handleReject();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [anyModalOpen, handleOpenBarrier, handleReject, openEditPlate]);

  // ===== Dữ liệu phụ cho danh sách & hộp thoại =====
  const recentPasses: LaneRecentPass[] = liveMode
    ? (live.data?.recent_exits ?? []).map(recentFromLive)
    : demoRecent;

  const parkedVehicles: ParkedLookupVehicle[] = liveMode
    ? (live.data?.parked ?? []).map((p) => ({
        plate: formatPlateVn(p.plate),
        plateClean: normalizePlateCompare(p.plate),
        slotCode: p.slot_name || "—",
        rfidUid: p.rfid_uid || "—",
        entryTime: p.entry_time,
        durationText: p.duration_text,
        parkingFee: p.parking_fee,
        customerKind: p.customer_kind,
        inVisitId: p.visit_id,
      }))
    : PARKED_VEHICLES_FOR_LOST_TICKET;

  const lostPenalty = liveMode ? live.data?.tariff.lost_ticket_fee ?? LOST_TICKET_PENALTY_VND : LOST_TICKET_PENALTY_VND;
  const shiftVehicles = liveMode ? live.data?.shift?.vehicle_count ?? 0 : 42;
  const shiftCash = liveMode ? live.data?.shift?.system_cash ?? 0 : 945000;
  const serverLabel = demoMode ? "Máy chủ (DEMO)" : live.online ? "Máy chủ" : "Máy chủ (mất kết nối)";

  const selectScenario = (id: GuardScenarioId) => {
    setScenarioId(id);
    setDemoExitPlate(GUARD_SCENARIOS[id].exitPlate);
    setMismatchConfirmedKey(null);
    setBanner(null);
  };

  return (
    <div
      className={cn(
        "flex min-h-screen flex-col bg-[#FAF7F8] text-[#1F1A1C]",
        requiresMismatchConfirm && "border-[8px] border-[#D97706] bg-[#FFFBEB]"
      )}
    >
      {/* 1. THANH TRÊN 56PX */}
      <header className="flex h-[56px] shrink-0 items-center justify-between border-b-2 border-[#CFC5C9] bg-[#FFFFFF] pl-4 pr-0">
        <div className="flex items-center gap-4">
          <span className="rounded-[6px] border-2 border-[#1F1A1C] bg-[#1F1A1C] px-3 py-1 text-[18px] font-bold tracking-[0.02em] text-[#FFFFFF]">
            {session.laneName}
          </span>
          <span className="text-[18px] font-semibold text-[#1F1A1C]">
            {session.fullName} · <span className="text-[#6B6266]">{session.shiftName}</span>
          </span>
          {demoMode && (
            <span className="rounded-[6px] border-2 border-[#D97706] bg-[#FFFBEB] px-3 py-1 text-[18px] font-bold text-[#D97706]">
              DEMO
            </span>
          )}
        </div>
        <div className="flex items-center gap-5">
          <div aria-label="Trạng thái kết nối thiết bị" className="hidden items-center gap-5 xl:flex">
            <StatusLight label="Camera" ok={cameraOnline} />
            <StatusLight
              label={liveMode ? `Barie #02${live.data ? ` · ${live.data.exit_gate.gate_state_name}` : ""}` : "Barie (DEMO)"}
              ok={demoMode || Boolean(live.data?.exit_gate.online)}
              warn={demoMode}
            />
            <StatusLight label={serverLabel} ok={demoMode || live.online} warn={demoMode} />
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

      {/* MẤT KẾT NỐI MÁY CHỦ: không còn đường điều khiển barie từ màn hình này */}
      {liveMode && live.checked && !live.online && (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-3 border-b-2 border-[#DC2626] bg-[#FFFFFF] px-4 py-2.5 text-[18px] text-[#1F1A1C]">
          <div className="flex items-center gap-2.5 font-semibold">
            <CloudOff className="h-5 w-5 shrink-0 text-[#DC2626]" />
            <span>
              {live.everOnline ? "MẤT KẾT NỐI MÁY CHỦ" : "CHƯA KẾT NỐI ĐƯỢC MÁY CHỦ web_bao_ve.py"} — màn hình này KHÔNG điều khiển được
              barie. Dùng nút mở cơ khí tại cổng và ghi sổ tay; nhập lại khi có kết nối.
            </span>
          </div>
          {!live.everOnline && (
            <button
              type="button"
              onClick={() => setDemoMode(true)}
              className="inline-flex min-h-[56px] items-center gap-2 rounded-[8px] border-2 border-[#CFC5C9] bg-[#FAF7F8] px-4 text-[18px] font-bold text-[#1F1A1C]"
            >
              <FlaskConical className="h-5 w-5" />
              Xem bằng dữ liệu DEMO
            </button>
          )}
        </div>
      )}
      {liveMode && live.online && live.data && !live.data.exit_gate.online && (
        <div role="alert" className="border-b-2 border-[#DC2626] bg-[#FFFFFF] px-4 py-2.5 text-[18px] font-semibold text-[#1F1A1C]">
          Máy chủ đang chạy nhưng MẤT LIÊN LẠC RS-485 với ESP32 #02 (cổng ra) — kiểm tra nguồn và cáp A/B.
        </div>
      )}
      {demoMode && (
        <div role="status" className="border-b-2 border-[#D97706] bg-[#FFFBEB] px-4 py-2.5 text-[18px] font-semibold text-[#1F1A1C]">
          Đang xem bằng DỮ LIỆU DEMO — mọi thao tác chỉ để thử giao diện, không gửi lệnh tới barie và không lưu vào máy chủ.
        </div>
      )}
      {liveMode && holdCount > 1 && (
        <div role="status" className="border-b-2 border-[#D97706] bg-[#FFFBEB] px-4 py-2 text-[18px] font-semibold">
          Có {holdCount} lượt đang chờ xử lý ở cổng ra — đang hiển thị lượt mới nhất.
        </div>
      )}

      {/* CẢNH BÁO LỆCH BIỂN: bắt buộc xác nhận */}
      {requiresMismatchConfirm && (
        <div className="px-4 pt-3">
          <MismatchAlertBanner
            entryPlate={view.entryPlate || "—"}
            exitPlate={view.exitPlate}
            rfidUid={view.rfidUid}
            slotCode={view.slotCode}
            onRejectVehicle={handleReject}
            onEditPlate={openEditPlate}
            onConfirmAllow={() => {
              setMismatchConfirmedKey(view.key);
              setBanner({ tone: "warn", text: "Đã xác nhận đối chiếu giấy tờ — bấm MỞ BARIE (Enter) để cho xe qua." });
            }}
          />
        </div>
      )}

      <main className="grid flex-1 grid-cols-1 gap-4 p-4 lg:grid-cols-12">
        {/* 2. CỘT TRÁI: camera + ảnh lúc vào + 5 lượt gần nhất */}
        <section className="flex flex-col justify-between gap-4 lg:col-span-7">
          <GateCameraPair
            exitPlate={view.exitPlate}
            entryPlate={view.entryPlate}
            exitTwoLine={view.exitTwoLine}
            entryTwoLine={view.entryTwoLine}
            exitCaption={view.exitFrameCaption}
            entryCaption={view.entryFrameCaption}
            rfidUid={view.rfidUid}
            slotCode={view.slotCode}
            isMismatch={view.isMismatch}
            onCameraOnlineChange={setCameraOnline}
            onOcrPlateDetected={(detected) => {
              if (demoMode) {
                setDemoExitPlate(detected);
                setMismatchConfirmedKey(null);
              }
            }}
            autoDispatch={liveMode}
            defaultSourceMode={liveMode ? "pi_stream" : "live_local"}
            entryImageUrl={view.entryImageUrl}
            entryIsDemo={demoMode}
          />

          <div className="rounded-[8px] border-2 border-[#CFC5C9] bg-[#FFFFFF]">
            <div className="flex items-center justify-between border-b border-[#ECE6E8] bg-[#FAF7F8] px-4 py-2">
              <h2 className="text-[18px] font-bold text-[#1F1A1C]">5 lượt xe gần nhất của làn</h2>
              <span className="text-[18px] text-[#6B6266]">Chỉ xem</span>
            </div>
            {recentPasses.length === 0 ? (
              <p className="px-4 py-3 text-[18px] text-[#6B6266]">Chưa có lượt xe ra nào.</p>
            ) : (
              <ul className="divide-y divide-[#ECE6E8]">
                {recentPasses.map((item) => (
                  <li key={item.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-2 text-[18px]">
                    <div className="flex items-center gap-4">
                      <span className="tnum font-mono font-semibold text-[#6B6266]">{item.passTime}</span>
                      <span className="font-mono font-bold text-[#1F1A1C]">{item.plate}</span>
                      <span className="text-[#6B6266]">{item.customerLabel}</span>
                    </div>
                    <div className="flex items-center gap-4">
                      <span className="tnum font-mono font-bold text-[#1F1A1C]">{formatCurrencyVnd(item.feeCollected)}</span>
                      <span
                        className={cn(
                          "font-bold",
                          item.outcome === "REJECT" ? "text-[#DC2626]" : item.outcome === "PASS" ? "text-[#16A34A]" : "text-[#D97706]"
                        )}
                      >
                        {item.outcome === "REJECT"
                          ? "Từ chối"
                          : item.outcome === "OPENING"
                          ? "Đang mở cổng"
                          : item.outcome === "MANUAL"
                          ? "Mở thủ công"
                          : item.outcome === "LOST_TICKET"
                          ? "Mất vé"
                          : "Đã qua"}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </section>

        {/* 3. CỘT PHẢI: biển số, loại khách, phí, nút */}
        <section className="flex flex-col justify-between gap-3.5 rounded-[8px] border-2 border-[#CFC5C9] bg-[#FFFFFF] p-4 lg:col-span-5">
          <div className="space-y-3.5">
            {view.holdVisitId !== null && !demoMode && (
              <div className="flex items-center gap-2.5 rounded-[8px] border-2 border-[#D97706] bg-[#FFFBEB] px-3.5 py-2.5 text-[18px] font-bold text-[#1F1A1C]">
                <ShieldAlert className="h-6 w-6 shrink-0 text-[#D97706]" />
                <span>
                  ĐANG GIỮ BARIE · {HOLD_CODE_LABEL[view.holdCode] ?? "CHỜ BẢO VỆ"}
                  {view.holdReason ? <span className="block text-[18px] font-semibold text-[#6B6266]">{view.holdReason}</span> : null}
                </span>
              </div>
            )}

            <div>
              <div className="flex items-center justify-between">
                <span className="text-[18px] font-bold text-[#6B6266]">BIỂN SỐ NHẬN DẠNG (Bấm để sửa · F2)</span>
                {!view.hasVehicle ? null : view.isMismatch ? (
                  <span className="text-[18px] font-bold text-[#D97706]">Khác biển lúc vào ({view.entryPlate || "—"})</span>
                ) : view.entryPlate ? (
                  <span className="text-[18px] font-bold text-[#16A34A]">Khớp biển lúc vào</span>
                ) : (
                  <span className="text-[18px] font-bold text-[#D97706]">Chưa có lượt vào</span>
                )}
              </div>
              <button
                type="button"
                onClick={openEditPlate}
                title="Bấm để sửa biển số (F2)"
                className={cn(
                  "mt-1.5 flex min-h-[78px] w-full items-center justify-between rounded-[8px] border-2 bg-[#FAF7F8] px-4 text-left",
                  view.isMismatch ? "border-[#D97706]" : "border-[#1F1A1C]"
                )}
              >
                <span className="font-mono text-[48px] font-bold leading-none tracking-[0.03em] text-[#1F1A1C] xl:text-[54px]">
                  {view.exitPlate}
                </span>
                <Edit3 className="h-7 w-7 shrink-0 text-[#6B6266]" />
              </button>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <CustomerTypeBadge kind={view.customerKind} text={view.customerBadgeText} />
              <span className="font-mono text-[18px] font-semibold text-[#6B6266]">
                Ô {view.slotCode} · RFID {view.rfidUid}
              </span>
            </div>

            <div className="grid grid-cols-2 gap-3 rounded-[8px] border border-[#ECE6E8] bg-[#FAF7F8] px-4 py-3 text-[18px]">
              <div>
                <span className="text-[#6B6266]">Giờ vào: </span>
                <strong className="tnum font-mono text-[22px] text-[#1F1A1C]">{view.entryTime}</strong>
              </div>
              <div>
                <span className="text-[#6B6266]">Thời gian đỗ: </span>
                <strong className="tnum text-[20px] text-[#1F1A1C]">{view.durationText}</strong>
              </div>
            </div>

            <div className="rounded-[8px] border-2 border-[#1F1A1C] bg-[#FFFFFF] px-4 py-3">
              <p className="text-[18px] font-bold uppercase text-[#6B6266]">
                {view.holdVisitId !== null || demoMode || !view.hasVehicle ? "PHÍ PHẢI THU" : "PHÍ LƯỢT VỪA QUA"}
              </p>
              <p className="tnum mt-1 font-mono text-[52px] font-bold leading-none text-[#1F1A1C] xl:text-[60px]">
                {view.hasVehicle ? formatCurrencyVnd(view.feeDue) : "—"}
              </p>
            </div>

            {banner && (
              <div
                role="status"
                className={cn(
                  "flex items-center gap-2.5 rounded-[8px] border-2 px-3.5 py-2.5 text-[18px] font-bold",
                  banner.tone === "pass"
                    ? "border-[#16A34A] bg-[#FFFFFF] text-[#16A34A]"
                    : banner.tone === "reject"
                    ? "border-[#DC2626] bg-[#FFFFFF] text-[#DC2626]"
                    : "border-[#D97706] bg-[#FFFBEB] text-[#1F1A1C]"
                )}
              >
                {banner.tone === "pass" ? (
                  <CheckCircle2 className="h-6 w-6 shrink-0" />
                ) : banner.tone === "reject" ? (
                  <XCircle className="h-6 w-6 shrink-0" />
                ) : (
                  <ShieldAlert className="h-6 w-6 shrink-0 text-[#D97706]" />
                )}
                <span>{banner.text}</span>
              </div>
            )}
          </div>

          <div className="space-y-2.5 pt-1">
            <button
              type="button"
              onClick={handleOpenBarrier}
              disabled={actionPending || !canControl}
              className={cn(
                "flex min-h-[68px] w-full items-center justify-center gap-3 rounded-[8px] border-2 px-5 text-[22px] font-bold text-[#FFFFFF] disabled:opacity-40",
                requiresMismatchConfirm ? "border-[#D97706] bg-[#D97706]" : "border-[#16A34A] bg-[#16A34A]"
              )}
            >
              {actionPending
                ? "ĐANG GỬI LỆNH…"
                : requiresMismatchConfirm
                ? "CẦN XÁC NHẬN LỆCH BIỂN TRƯỚC KHI MỞ"
                : "MỞ BARIE — Enter"}
            </button>
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
              <button
                type="button"
                onClick={handleReject}
                disabled={actionPending || !canControl}
                className="min-h-[58px] rounded-[8px] border-2 border-[#DC2626] bg-[#FFFFFF] px-3 text-[18px] font-bold text-[#DC2626] disabled:opacity-40"
              >
                TỪ CHỐI – Esc
              </button>
              <button
                type="button"
                onClick={openEditPlate}
                disabled={actionPending || !canControl}
                className="min-h-[58px] rounded-[8px] border-2 border-[#1F1A1C] bg-[#FFFFFF] px-3 text-[18px] font-bold text-[#1F1A1C] disabled:opacity-40"
              >
                SỬA BIỂN – F2
              </button>
              <button
                type="button"
                onClick={() => setIncidentModalTab("lost_ticket")}
                disabled={actionPending || !canControl}
                className="min-h-[58px] rounded-[8px] border-2 border-[#D97706] bg-[#FFFFFF] px-3 text-[18px] font-bold text-[#D97706] disabled:opacity-40"
              >
                MẤT VÉ / SỰ CỐ – F4
              </button>
            </div>
            <button
              type="button"
              onClick={() => setIncidentModalTab("manual_open")}
              disabled={actionPending || !canControl}
              className="flex min-h-[56px] w-full items-center justify-center gap-2 rounded-[8px] border-2 border-[#CFC5C9] bg-[#FAF7F8] px-4 text-[18px] font-semibold text-[#1F1A1C] disabled:opacity-40"
            >
              <LockOpen className="h-5 w-5 text-[#D97706]" />
              Mở barie thủ công (bắt buộc chọn lý do)
            </button>
          </div>
        </section>
      </main>

      {/* CHÂN TRANG: nguồn dữ liệu + công cụ DEMO */}
      <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-[#CFC5C9] bg-[#FFFFFF] px-4 py-2 text-[18px]">
        <div className="flex flex-wrap items-center gap-2">
          {demoMode ? (
            <>
              <span className="font-bold text-[#6B6266]">Kịch bản DEMO:</span>
              {(["monthly_valid", "visitor", "mismatch"] as GuardScenarioId[]).map((id) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => selectScenario(id)}
                  className={cn(
                    "min-h-[56px] rounded-[8px] border-2 px-4 font-semibold",
                    scenarioId === id ? "border-[#1F1A1C] bg-[#1F1A1C] text-[#FFFFFF]" : "border-[#CFC5C9] bg-[#FAF7F8] text-[#1F1A1C]"
                  )}
                >
                  {GUARD_SCENARIOS[id].scenarioLabel}
                </button>
              ))}
            </>
          ) : (
            <span className="text-[#6B6266]">
              Nguồn: <strong className="text-[#1F1A1C]">{live.data?.bus_label ?? "đang kết nối máy chủ…"}</strong>
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => {
              setDemoMode((v) => !v);
              setBanner(null);
              setMismatchConfirmedKey(null);
            }}
            className={cn(
              "min-h-[56px] rounded-[8px] border-2 px-4 font-semibold",
              demoMode ? "border-[#D97706] bg-[#FFFBEB] text-[#D97706]" : "border-[#CFC5C9] bg-[#FAF7F8] text-[#1F1A1C]"
            )}
          >
            {demoMode ? "Thoát DEMO — dùng máy chủ thật" : "Chế độ DEMO"}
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

      {/* HỘP THOẠI */}
      {showEditPlate && (
        <EditPlateModal
          initialPlate={view.exitPlate}
          onClose={() => setShowEditPlate(false)}
          onSave={async (newPlate, reason) => {
            setShowEditPlate(false);
            if (demoMode) {
              setDemoExitPlate(newPlate);
              setMismatchConfirmedKey(null);
              setBanner({ tone: "pass", text: `[DEMO] Đã sửa biển thành ${newPlate}.` });
              return;
            }
            if (view.holdVisitId === null) return;
            setMismatchConfirmedKey(null);
            await runAction("/api/guard/correct-plate", { visit_id: view.holdVisitId, plate: newPlate, reason }, "pass");
          }}
        />
      )}

      {incidentModalTab !== null && (
        <IncidentAndLostTicketModal
          initialTab={incidentModalTab}
          parkedVehicles={parkedVehicles}
          lostTicketPenalty={lostPenalty}
          onClose={() => setIncidentModalTab(null)}
          onResolveLostTicket={async (vehicle, totalFee, identityNote) => {
            setIncidentModalTab(null);
            if (demoMode || vehicle.inVisitId === undefined) {
              pushDemoRecent(
                { plate: vehicle.plate, customerLabel: "Mất thẻ RFID", feeCollected: totalFee, outcome: "LOST_TICKET" },
                `Đã xử lý mất vé xe ${vehicle.plate} — thu ${formatCurrencyVnd(totalFee)}`,
                "warn"
              );
              return;
            }
            await runAction(
              "/api/guard/lost-ticket",
              { in_visit_id: vehicle.inVisitId, identity_note: identityNote },
              "warn",
              `ĐÃ XỬ LÝ MẤT VÉ XE ${vehicle.plate} — THU ${formatCurrencyVnd(totalFee)} & MỞ BARIE`
            );
          }}
          onManualOpenBarrier={async (reason, extraNote) => {
            setIncidentModalTab(null);
            const fullReason = extraNote ? `${reason} (${extraNote})` : reason;
            if (demoMode) {
              pushDemoRecent(
                { plate: view.exitPlate, customerLabel: `Thủ công: ${reason}`, feeCollected: 0, outcome: "MANUAL" },
                `Đã mở barie thủ công (${reason})`,
                "warn"
              );
              return;
            }
            await runAction(
              "/api/guard/manual-open",
              { reason: fullReason, plate: view.hasVehicle ? view.exitPlate : "" },
              "warn",
              `ĐÃ MỞ BARIE THỦ CÔNG (${reason}) — ĐÃ GHI NHẬT KÝ QUẢN LÝ`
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
          systemExpectedCash={shiftCash}
          onClose={() => setShowEndShift(false)}
          onConfirmHandover={async (actualCash, note) => {
            if (demoMode) {
              setShowEndShift(false);
              onLogout();
              return;
            }
            const shiftId = live.data?.shift?.shift_id;
            if (!shiftId) {
              setShowEndShift(false);
              setBanner({ tone: "reject", text: "Không tìm thấy ca đang mở trên máy chủ — chưa kết ca được." });
              return;
            }
            const r = await guardPost("/api/shift/close", { shift_id: shiftId, counted_cash: actualCash, note });
            setShowEndShift(false);
            if (r.ok) {
              shiftOpenedRef.current = false;
              onLogout();
            } else {
              setBanner({ tone: "reject", text: `Kết ca thất bại: ${r.message}` });
            }
          }}
        />
      )}
    </div>
  );
}
