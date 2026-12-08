export interface HardwareHealth {
  cameraConnected: boolean;
  barrierConnected: boolean;
  message?: string;
}

export interface ParkingLot {
  id: string;
  code: string;
  name: string;
  shortName: string;
  zoneLabel: string;
  capacity: number;
  occupied: number;
  openingHours: string;
  monthlyPassCount: number;
  warning: string | null;
  hardware: HardwareHealth;
}

/**
 * 5 cụm giám sát phản ánh đúng kiến trúc thực tế của hệ thống:
 * - Bãi chính 6 ô (A1, A2, A3 bên trái · B1, B2, B3 bên phải), thứ tự ưu tiên A1 -> B1 -> A2 -> B2 -> A3 -> B3
 * - Máy chủ trung tâm Raspberry Pi 3B (YOLOv8n + EasyOCR + SQLite + Modbus RTU 19.200 8E1)
 * - ESP32 #01 (Cổng vào: RFID RC522, Servo SG90, IR1/IR2, OLED SSD1306)
 * - ESP32 #02 (Cổng ra: RFID RC522, Servo SG90, IR1/IR2, LCD 1602)
 */
export const MOCK_PARKING_LOTS: ParkingLot[] = [
  {
    id: "zone-all",
    code: "BAI-6O",
    name: "Toàn Bãi Mô Hình · 6 Ô (A1–B3)",
    shortName: "Toàn Bãi (A1–B3)",
    zoneLabel: "Pi 3B Master · Ưu tiên A1 → B1 → A2 → B2 → A3 → B3",
    capacity: 6,
    occupied: 4,
    openingHours: "05:30 – 23:30",
    monthlyPassCount: 3,
    warning: null,
    hardware: {
      cameraConnected: true,
      barrierConnected: true,
    },
  },
  {
    id: "zone-a",
    code: "DAY-A",
    name: "Dãy A · Bên Trái (A1, A2, A3)",
    shortName: "Dãy A Bên Trái",
    zoneLabel: "Hướng OLED: RẼ TRÁI · Ô thứ 1–3",
    capacity: 3,
    occupied: 2,
    openingHours: "05:30 – 23:30",
    monthlyPassCount: 2,
    warning: null,
    hardware: {
      cameraConnected: true,
      barrierConnected: true,
    },
  },
  {
    id: "zone-b",
    code: "DAY-B",
    name: "Dãy B · Bên Phải (B1, B2, B3)",
    shortName: "Dãy B Bên Phải",
    zoneLabel: "Hướng OLED: RẼ PHẢI · Ô thứ 1–3",
    capacity: 3,
    occupied: 3,
    openingHours: "05:30 – 23:30",
    monthlyPassCount: 1,
    warning: "Dãy B đã kín 3/3 ô (100% > 90%) — Pi 3B tự động cấp tiếp ô A3.",
    hardware: {
      cameraConnected: true,
      barrierConnected: true,
    },
  },
  {
    id: "gate-in-01",
    code: "ESP32-01",
    name: "Cổng Vào #01 · OLED & RC522",
    shortName: "Cổng Vào #01",
    zoneLabel: "RS-485 Slave 01 · Servo SG90 · OLED SSD1306",
    capacity: 6,
    occupied: 4,
    openingHours: "24/7 (Modbus 200ms)",
    monthlyPassCount: 3,
    warning: null,
    hardware: {
      cameraConnected: true,
      barrierConnected: true,
    },
  },
  {
    id: "gate-out-02",
    code: "ESP32-02",
    name: "Cổng Ra #02 · LCD 1602 & RC522",
    shortName: "Cổng Ra #02",
    zoneLabel: "RS-485 Slave 02 · Servo SG90 · LCD 1602 I2C",
    capacity: 6,
    occupied: 6,
    openingHours: "24/7 (Modbus 200ms)",
    monthlyPassCount: 3,
    warning: "Mô phỏng cảnh báo: Mất phản hồi FC04 từ ESP32 #02 hoặc lệch biển số/thẻ RFID.",
    hardware: {
      cameraConnected: false,
      barrierConnected: false,
      message:
        "Không nhận được khung FC04 từ ESP32 #02 (Cổng ra · LCD 1602) trên bus RS-485 19.200 8E1. Kiểm tra nguồn 5V Servo hoặc dây A+/B-.",
    },
  },
];

export function getOccupancyRate(lot: ParkingLot): number {
  if (lot.capacity <= 0) return 0;
  return Math.min(100, Math.round((lot.occupied / lot.capacity) * 100));
}

export function getAvailableSpots(lot: ParkingLot): number {
  return Math.max(0, lot.capacity - lot.occupied);
}
