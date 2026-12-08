import { type ParkingLot } from "@/data/mockParkingLots";
import { type VehicleVisitRow, type VisitStatus } from "@/data/mockTrafficData";

interface BackendSlot {
  slot_id: number;
  name: "A1" | "A2" | "A3" | "B1" | "B2" | "B3";
  side: "A" | "B";
  status: string;
  occupied: boolean;
}

interface BackendGate {
  online: boolean;
  gate_state: number;
  gate_state_name: string;
  led_line1: string;
  led_line2: string;
  rfid_uid: string;
  needs_check: boolean;
  check_reason: string;
}

interface BackendVisit {
  visit_id: number;
  direction: "IN" | "OUT";
  plate: string;
  rfid_uid: string;
  slot_name: string;
  state: string;
  entry_time: string;
  exit_time: string;
  note: string;
}

export interface BackendStatePayload {
  bus_label: string;
  slot_mode: string;
  auth_mode: "either" | "combined";
  available_count: number;
  occupied_count: number;
  reserved_count: number;
  slots: BackendSlot[];
  gates: Record<string, BackendGate>;
  visits: BackendVisit[];
}

function formatPlateDisplay(raw: string): string {
  const clean = raw.replace(/[^A-Z0-9]/gi, "").toUpperCase();
  const match = clean.match(/^(\d{2}[A-Z][A-Z0-9]?)(\d{3})(\d{2})$/);
  if (match) {
    return `${match[1]}-${match[2]}.${match[3]}`;
  }
  return clean;
}

export function mapBackendToLots(data: BackendStatePayload): ParkingLot[] {
  const slotsA = data.slots.filter((s) => s.side === "A");
  const slotsB = data.slots.filter((s) => s.side === "B");
  const usedAll = Math.min(6, data.occupied_count + data.reserved_count);
  const usedA = slotsA.filter((s) => s.occupied || s.status === "reserved").length;
  const usedB = slotsB.filter((s) => s.occupied || s.status === "reserved").length;
  const rfidParked = data.visits.filter(
    (v) => v.direction === "IN" && v.rfid_uid && v.state === "PARKED"
  ).length;

  const g1 = data.gates["1"];
  const g2 = data.gates["2"];

  return [
    {
      id: "zone-all",
      code: "BAI-6O",
      name: "Toàn Bãi Mô Hình · 6 Ô (A1–B3)",
      shortName: "Toàn Bãi (A1–B3)",
      zoneLabel: `${data.bus_label}`,
      capacity: 6,
      occupied: usedAll,
      openingHours: "24/7 (Trực tiếp Pi 3B)",
      monthlyPassCount: rfidParked,
      warning:
        !g1?.online || !g2?.online
          ? "Phát hiện cổng RS-485 chưa phản hồi FC04."
          : usedAll === 6
          ? "Bãi đã kín cả 6 ô (A1–B3)."
          : null,
      hardware: {
        cameraConnected: true,
        barrierConnected: Boolean(g1?.online),
        message: !g1?.online
          ? "Mất kết nối RS-485 với ESP32 #01 (Cổng vào)."
          : undefined,
      },
    },
    {
      id: "zone-a",
      code: "DAY-A",
      name: "Dãy A · Bên Trái (A1, A2, A3)",
      shortName: "Dãy A Bên Trái",
      zoneLabel: "Hướng OLED: RẼ TRÁI · Ô thứ 1–3",
      capacity: 3,
      occupied: usedA,
      openingHours: "24/7",
      monthlyPassCount: rfidParked,
      warning: usedA === 3 ? "Dãy A đã kín 3/3 ô." : null,
      hardware: { cameraConnected: true, barrierConnected: Boolean(g1?.online) },
    },
    {
      id: "zone-b",
      code: "DAY-B",
      name: "Dãy B · Bên Phải (B1, B2, B3)",
      shortName: "Dãy B Bên Phải",
      zoneLabel: "Hướng OLED: RẼ PHẢI · Ô thứ 1–3",
      capacity: 3,
      occupied: usedB,
      openingHours: "24/7",
      monthlyPassCount: rfidParked,
      warning: usedB === 3 ? "Dãy B đã kín 3/3 ô." : null,
      hardware: { cameraConnected: true, barrierConnected: Boolean(g1?.online) },
    },
    {
      id: "gate-in-01",
      code: "ESP32-01",
      name: "Cổng Vào #01 · OLED & RC522",
      shortName: "Cổng Vào #01",
      zoneLabel: `OLED: ${g1?.led_line1 ?? "—"} ${g1?.led_line2 ?? ""}`.trim(),
      capacity: 6,
      occupied: usedAll,
      openingHours: `Barie: ${g1?.gate_state_name ?? "—"}`,
      monthlyPassCount: rfidParked,
      warning: g1?.needs_check ? g1.check_reason || "Cổng #01 chờ kiểm tra." : null,
      hardware: {
        cameraConnected: true,
        barrierConnected: Boolean(g1?.online),
        message: !g1?.online ? "ESP32 #01 mất phản hồi FC04." : undefined,
      },
    },
    {
      id: "gate-out-02",
      code: "ESP32-02",
      name: "Cổng Ra #02 · LCD 1602 & RC522",
      shortName: "Cổng Ra #02",
      zoneLabel: `LCD 1602: ${g2?.led_line1 ?? "—"}`,
      capacity: 6,
      occupied: usedAll,
      openingHours: `Barie: ${g2?.gate_state_name ?? "—"}`,
      monthlyPassCount: rfidParked,
      warning: g2?.needs_check ? g2.check_reason || "Cổng #02 chờ kiểm tra." : null,
      hardware: {
        cameraConnected: true,
        barrierConnected: Boolean(g2?.online),
        message: !g2?.online ? "ESP32 #02 mất phản hồi FC04." : undefined,
      },
    },
  ];
}

export function mapBackendVisits(data: BackendStatePayload): VehicleVisitRow[] {
  return data.visits
    .filter((v) => v.direction === "IN")
    .map((v) => {
      const slot = (
        ["A1", "A2", "A3", "B1", "B2", "B3"].includes(v.slot_name)
          ? v.slot_name
          : "A1"
      ) as VehicleVisitRow["slotCode"];
      const zoneGroup = slot.startsWith("A") ? "DAY-A" : "DAY-B";
      const hourPart = Number(v.entry_time.split(":")[0]);
      const entryHour = Number.isFinite(hourPart) ? hourPart : 8;

      let status: VisitStatus = "PARKED";
      if (v.state === "EXITED" || v.state === "CANCELLED") status = "EXITED";
      else if (v.state === "CHECK_REQUIRED") status = "ALERT";

      const isMonthly = Boolean(v.rfid_uid);
      return {
        id: v.visit_id,
        plate: v.plate,
        plateDisplay: formatPlateDisplay(v.plate),
        rfidUid: v.rfid_uid || "",
        lotId: zoneGroup === "DAY-A" ? "zone-a" : "zone-b",
        zoneGroup,
        slotCode: slot,
        vehicleType: isMonthly ? "Vé tháng RFID" : "Ô tô con",
        entryHour,
        entryTime: v.entry_time !== "—" ? v.entry_time : "08:00:00",
        exitTime: v.exit_time !== "—" ? v.exit_time : null,
        feeVnd: status === "EXITED" ? (isMonthly ? 0 : 25000) : isMonthly ? 0 : null,
        isMonthly,
        status,
        statusNote: v.note || undefined,
      };
    });
}
