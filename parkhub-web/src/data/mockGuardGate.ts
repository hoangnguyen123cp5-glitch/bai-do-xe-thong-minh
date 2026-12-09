export type CustomerBadgeKind =
  | "MONTHLY_VALID"
  | "VISITOR"
  | "MONTHLY_EXPIRED"
  | "UNKNOWN";

export type GuardScenarioId = "monthly_valid" | "visitor" | "mismatch";

export interface GuardGateCase {
  id: GuardScenarioId;
  scenarioLabel: string;
  exitPlate: string;
  entryPlate: string;
  exitTwoLine?: [string, string];
  entryTwoLine?: [string, string];
  rfidUid: string;
  slotCode: "A1" | "A2" | "A3" | "B1" | "B2" | "B3";
  customerKind: CustomerBadgeKind;
  customerBadgeText: string;
  entryTime: string;
  durationText: string;
  feeDue: number;
  exitFrameCaption: string;
  entryFrameCaption: string;
}

export interface LaneRecentPass {
  id: string;
  passTime: string;
  plate: string;
  customerLabel: string;
  feeCollected: number;
  outcome: "PASS" | "REJECT" | "MANUAL" | "LOST_TICKET" | "OPENING";
  synced: boolean;
}

export interface ParkedLookupVehicle {
  plate: string;
  plateClean: string;
  slotCode: string;
  rfidUid: string;
  entryTime: string;
  durationText: string;
  parkingFee: number;
  customerKind: CustomerBadgeKind;
  /** id lượt vào trong SQLite (chỉ có khi dùng dữ liệu thật) */
  inVisitId?: number;
}

export interface GuardAuditEvent {
  id: string;
  timestamp: string;
  guardName: string;
  laneName: string;
  type:
    | "PLATE_EDIT"
    | "MISMATCH_RESOLVE"
    | "LOST_TICKET"
    | "MANUAL_OPEN"
    | "REJECT_EXIT";
  plate: string;
  detail: string;
  amountVnd: number;
  synced: boolean;
}

export interface ShiftHandoverRecord {
  id: string;
  closedAt: string;
  guardName: string;
  shiftName: string;
  laneName: string;
  totalVehicles: number;
  systemExpectedCash: number;
  actualCountedCash: number;
  discrepancy: number;
  note: string;
}

export const LOST_TICKET_PENALTY_VND = 50000;

export const MANUAL_OPEN_REASONS: string[] = [
  "Xe ưu tiên (Cứu thương / PCCC / Công vụ)",
  "Đầu đọc RFID RC522 hoặc Camera bị lỗi đọc",
  "Khách vừa vào xin quay đầu ngay tại cổng",
  "Sự cố mất phản hồi RS-485 trên ESP32 #02",
];

/**
 * 3 trạng thái bắt buộc trên /guard để kiểm thử trực tiếp:
 * 1. Vé tháng hợp lệ (0 đ)
 * 2. Khách lượt (35.000 đ)
 * 3. Biển số lúc ra khác lúc vào -> kích hoạt khung cam toàn màn hình + âm báo
 */
export const GUARD_SCENARIOS: Record<GuardScenarioId, GuardGateCase> = {
  monthly_valid: {
    id: "monthly_valid",
    scenarioLabel: "1. Vé tháng hợp lệ",
    exitPlate: "59-A1 123.45",
    entryPlate: "59-A1 123.45",
    exitTwoLine: ["59-A1", "123.45"],
    entryTwoLine: ["59-A1", "123.45"],
    rfidUid: "C2D48E11",
    slotCode: "A1",
    customerKind: "MONTHLY_VALID",
    customerBadgeText: "VÉ THÁNG – còn 12 ngày",
    entryTime: "08:05",
    durationText: "02 giờ 21 phút",
    feeDue: 0,
    exitFrameCaption: "CAM CỔNG RA #02 · TRỰC TIẾP",
    entryFrameCaption: "ẢNH LƯU LÚC VÀO #01 · 08:05 · Ô A1",
  },
  visitor: {
    id: "visitor",
    scenarioLabel: "2. Khách lượt",
    exitPlate: "30A-123.45",
    entryPlate: "30A-123.45",
    rfidUid: "A3B14C09",
    slotCode: "B2",
    customerKind: "VISITOR",
    customerBadgeText: "KHÁCH LƯỢT",
    entryTime: "07:50",
    durationText: "02 giờ 36 phút",
    feeDue: 35000,
    exitFrameCaption: "CAM CỔNG RA #02 · TRỰC TIẾP",
    entryFrameCaption: "ẢNH LƯU LÚC VÀO #01 · 07:50 · Ô B2",
  },
  mismatch: {
    id: "mismatch",
    scenarioLabel: "3. Biển số không khớp",
    exitPlate: "30K-991.04",
    entryPlate: "29H-678.90",
    rfidUid: "F0912B77",
    slotCode: "B3",
    customerKind: "VISITOR",
    customerBadgeText: "KHÁCH LƯỢT",
    entryTime: "08:12",
    durationText: "02 giờ 14 phút",
    feeDue: 30000,
    exitFrameCaption: "CAM CỔNG RA #02 · ĐỌC RA: 30K-991.04",
    entryFrameCaption: "ẢNH LÚC VÀO #01 (THẺ F0912B77) · 29H-678.90",
  },
};

export const INITIAL_RECENT_LANE_VISITS: LaneRecentPass[] = [
  {
    id: "pass-103",
    passTime: "10:18",
    plate: "15A-882.19",
    customerLabel: "Khách lượt",
    feeCollected: 30000,
    outcome: "PASS",
    synced: true,
  },
  {
    id: "pass-102",
    passTime: "10:09",
    plate: "50-LD 044.11",
    customerLabel: "Vé tháng",
    feeCollected: 0,
    outcome: "PASS",
    synced: true,
  },
  {
    id: "pass-101",
    passTime: "09:54",
    plate: "99A-319.04",
    customerLabel: "Khách lượt",
    feeCollected: 40000,
    outcome: "PASS",
    synced: true,
  },
  {
    id: "pass-100",
    passTime: "09:41",
    plate: "29C-774.10",
    customerLabel: "Mất thẻ RFID",
    feeCollected: 75000,
    outcome: "LOST_TICKET",
    synced: true,
  },
  {
    id: "pass-99",
    passTime: "09:26",
    plate: "30E-902.11",
    customerLabel: "Vé tháng",
    feeCollected: 0,
    outcome: "PASS",
    synced: true,
  },
];

export const PARKED_VEHICLES_FOR_LOST_TICKET: ParkedLookupVehicle[] = [
  {
    plate: "30A-123.45",
    plateClean: "30A12345",
    slotCode: "B2",
    rfidUid: "A3B14C09",
    entryTime: "07:50",
    durationText: "02 giờ 36 phút",
    parkingFee: 35000,
    customerKind: "VISITOR",
  },
  {
    plate: "30K-556.78",
    plateClean: "30K55678",
    slotCode: "B1",
    rfidUid: "7B19D302",
    entryTime: "07:31",
    durationText: "02 giờ 55 phút",
    parkingFee: 40000,
    customerKind: "VISITOR",
  },
  {
    plate: "29H-678.90",
    plateClean: "29H67890",
    slotCode: "B3",
    rfidUid: "F0912B77",
    entryTime: "08:12",
    durationText: "02 giờ 14 phút",
    parkingFee: 30000,
    customerKind: "VISITOR",
  },
  {
    plate: "30F-410.88",
    plateClean: "30F41088",
    slotCode: "A3",
    rfidUid: "11B82D44",
    entryTime: "06:40",
    durationText: "03 giờ 46 phút",
    parkingFee: 45000,
    customerKind: "MONTHLY_EXPIRED",
  },
];

export function normalizePlateCompare(plate: string): string {
  return plate.replace(/[^A-Z0-9]/gi, "").toUpperCase();
}

export function formatCurrencyVnd(amount: number): string {
  return `${amount.toLocaleString("vi-VN")} đ`;
}

/**
 * Phát âm báo cảnh báo đôi (880 Hz -> 587 Hz) bằng Web Audio API khi biển số lúc ra khác lúc vào.
 */
export function playMismatchWarningTone(): void {
  try {
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext })
        .webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const now = ctx.currentTime;

    const notes = [
      { freq: 880, start: 0, dur: 0.14 },
      { freq: 587, start: 0.18, dur: 0.18 },
      { freq: 880, start: 0.42, dur: 0.16 },
    ];

    notes.forEach(({ freq, start, dur }) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "triangle";
      osc.frequency.setValueAtTime(freq, now + start);
      gain.gain.setValueAtTime(0.16, now + start);
      gain.gain.exponentialRampToValueAtTime(0.001, now + start + dur);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(now + start);
      osc.stop(now + start + dur + 0.02);
    });

    window.setTimeout(() => {
      ctx.close().catch(() => undefined);
    }, 800);
  } catch {
    // Bỏ qua nếu trình duyệt chặn âm thanh trước tương tác đầu tiên
  }
}

const AUDIT_STORAGE_KEY = "parkhub_guard_audit_events_v1";
const HANDOVER_STORAGE_KEY = "parkhub_shift_handovers_v1";

export function appendGuardAuditEvent(event: GuardAuditEvent): void {
  try {
    const raw = window.localStorage.getItem(AUDIT_STORAGE_KEY);
    const prev: GuardAuditEvent[] = raw ? JSON.parse(raw) : [];
    const next = [event, ...prev].slice(0, 200);
    window.localStorage.setItem(AUDIT_STORAGE_KEY, JSON.stringify(next));
  } catch {
    // Bỏ qua nếu localStorage không khả dụng
  }
}

export function saveShiftHandover(record: ShiftHandoverRecord): void {
  try {
    const raw = window.localStorage.getItem(HANDOVER_STORAGE_KEY);
    const prev: ShiftHandoverRecord[] = raw ? JSON.parse(raw) : [];
    const next = [record, ...prev].slice(0, 50);
    window.localStorage.setItem(HANDOVER_STORAGE_KEY, JSON.stringify(next));
  } catch {
    // Bỏ qua nếu localStorage không khả dụng
  }
}
