export interface HourlyTrafficPoint {
  hour: number; // 0..23
  label: string; // "00h".."23h"
  entries: number;
  exits: number;
  isPeak: boolean;
  peakNote?: string;
}

export type VehicleCategory = "Ô tô con" | "SUV / CUV" | "Bán tải" | "Vé tháng RFID";
export type VisitStatus = "PARKED" | "EXITED" | "GUIDING" | "ALERT";
export type TimeRangeFilter = "all" | "morning" | "afternoon" | "evening";

export interface VehicleVisitRow {
  id: number;
  plate: string;
  plateDisplay: string;
  twoLinePlate?: [string, string];
  rfidUid: string;
  lotId: string;
  zoneGroup: "DAY-A" | "DAY-B";
  slotCode: "A1" | "A2" | "A3" | "B1" | "B2" | "B3";
  vehicleType: VehicleCategory;
  entryHour: number;
  entryTime: string;
  exitTime: string | null;
  feeVnd: number | null; // null = đang tính, 0 = vé tháng
  isMonthly: boolean;
  status: VisitStatus;
  statusNote?: string;
}

export const MOCK_HOURLY_TRAFFIC: HourlyTrafficPoint[] = [
  { hour: 0, label: "00h", entries: 0, exits: 1, isPeak: false },
  { hour: 1, label: "01h", entries: 0, exits: 0, isPeak: false },
  { hour: 2, label: "02h", entries: 0, exits: 0, isPeak: false },
  { hour: 3, label: "03h", entries: 0, exits: 0, isPeak: false },
  { hour: 4, label: "04h", entries: 1, exits: 0, isPeak: false },
  { hour: 5, label: "05h", entries: 2, exits: 0, isPeak: false },
  { hour: 6, label: "06h", entries: 4, exits: 1, isPeak: false },
  {
    hour: 7,
    label: "07h",
    entries: 9,
    exits: 2,
    isPeak: true,
    peakNote: "Cao điểm sáng: xe vào bãi liên tục",
  },
  {
    hour: 8,
    label: "08h",
    entries: 11,
    exits: 3,
    isPeak: true,
    peakNote: "Đỉnh lưu lượng vào cổng #01",
  },
  { hour: 9, label: "09h", entries: 6, exits: 3, isPeak: false },
  { hour: 10, label: "10h", entries: 4, exits: 4, isPeak: false },
  { hour: 11, label: "11h", entries: 5, exits: 6, isPeak: false },
  {
    hour: 12,
    label: "12h",
    entries: 7,
    exits: 7,
    isPeak: true,
    peakNote: "Cao điểm nghỉ trưa: đảo lượt vào/ra",
  },
  { hour: 13, label: "13h", entries: 5, exits: 3, isPeak: false },
  { hour: 14, label: "14h", entries: 4, exits: 3, isPeak: false },
  { hour: 15, label: "15h", entries: 3, exits: 4, isPeak: false },
  { hour: 16, label: "16h", entries: 4, exits: 6, isPeak: false },
  {
    hour: 17,
    label: "17h",
    entries: 3,
    exits: 10,
    isPeak: true,
    peakNote: "Cao điểm tan tầm tại cổng ra #02",
  },
  {
    hour: 18,
    label: "18h",
    entries: 5,
    exits: 9,
    isPeak: true,
    peakNote: "Cao điểm chiều tối",
  },
  { hour: 19, label: "19h", entries: 4, exits: 5, isPeak: false },
  { hour: 20, label: "20h", entries: 3, exits: 4, isPeak: false },
  { hour: 21, label: "21h", entries: 2, exits: 4, isPeak: false },
  { hour: 22, label: "22h", entries: 1, exits: 3, isPeak: false },
  { hour: 23, label: "23h", entries: 0, exits: 1, isPeak: false },
];

export const MOCK_VISITS: VehicleVisitRow[] = [
  {
    id: 108,
    plate: "30A12345",
    plateDisplay: "30A-123.45",
    rfidUid: "A3B14C09",
    lotId: "zone-b",
    zoneGroup: "DAY-B",
    slotCode: "B2",
    vehicleType: "Ô tô con",
    entryHour: 9,
    entryTime: "09:42:18",
    exitTime: null,
    feeVnd: null,
    isMonthly: false,
    status: "PARKED",
    statusNote: "OLED #01 dẫn RẼ PHẢI -> B2",
  },
  {
    id: 107,
    plate: "59A112345",
    plateDisplay: "59-A1 123.45",
    twoLinePlate: ["59-A1", "123.45"],
    rfidUid: "C2D48E11",
    lotId: "zone-a",
    zoneGroup: "DAY-A",
    slotCode: "A1",
    vehicleType: "Vé tháng RFID",
    entryHour: 8,
    entryTime: "08:15:04",
    exitTime: null,
    feeVnd: 0,
    isMonthly: true,
    status: "PARKED",
  },
  {
    id: 106,
    plate: "29H67890",
    plateDisplay: "29H-678.90",
    rfidUid: "F0912B77",
    lotId: "zone-b",
    zoneGroup: "DAY-B",
    slotCode: "B3",
    vehicleType: "SUV / CUV",
    entryHour: 8,
    entryTime: "08:03:51",
    exitTime: null,
    feeVnd: null,
    isMonthly: false,
    status: "ALERT",
    statusNote: "Quá 45s sau cổng vào chưa khớp ô",
  },
  {
    id: 105,
    plate: "50LD04411",
    plateDisplay: "50LD-044.11",
    twoLinePlate: ["50-LD", "044.11"],
    rfidUid: "884E10CA",
    lotId: "zone-a",
    zoneGroup: "DAY-A",
    slotCode: "A2",
    vehicleType: "Vé tháng RFID",
    entryHour: 7,
    entryTime: "07:48:22",
    exitTime: null,
    feeVnd: 0,
    isMonthly: true,
    status: "PARKED",
  },
  {
    id: 104,
    plate: "30K55678",
    plateDisplay: "30K-556.78",
    rfidUid: "7B19D302",
    lotId: "zone-b",
    zoneGroup: "DAY-B",
    slotCode: "B1",
    vehicleType: "Bán tải",
    entryHour: 7,
    entryTime: "07:31:10",
    exitTime: null,
    feeVnd: null,
    isMonthly: false,
    status: "PARKED",
  },
  {
    id: 103,
    plate: "15A88219",
    plateDisplay: "15A-882.19",
    rfidUid: "55E09A14",
    lotId: "zone-a",
    zoneGroup: "DAY-A",
    slotCode: "A3",
    vehicleType: "Ô tô con",
    entryHour: 7,
    entryTime: "07:12:40",
    exitTime: "09:20:15",
    feeVnd: 30000,
    isMonthly: false,
    status: "EXITED",
  },
  {
    id: 102,
    plate: "30G40122",
    plateDisplay: "30G-401.22",
    rfidUid: "19C4A881",
    lotId: "zone-b",
    zoneGroup: "DAY-B",
    slotCode: "B2",
    vehicleType: "SUV / CUV",
    entryHour: 12,
    entryTime: "12:18:09",
    exitTime: "14:05:44",
    feeVnd: 25000,
    isMonthly: false,
    status: "EXITED",
  },
  {
    id: 101,
    plate: "99A31904",
    plateDisplay: "99A-319.04",
    twoLinePlate: ["99A", "319.04"],
    rfidUid: "64B21F90",
    lotId: "zone-a",
    zoneGroup: "DAY-A",
    slotCode: "A1",
    vehicleType: "Ô tô con",
    entryHour: 13,
    entryTime: "13:05:33",
    exitTime: "16:40:12",
    feeVnd: 40000,
    isMonthly: false,
    status: "EXITED",
  },
  {
    id: 100,
    plate: "29C77410",
    plateDisplay: "29C-774.10",
    rfidUid: "31D80C45",
    lotId: "zone-b",
    zoneGroup: "DAY-B",
    slotCode: "B1",
    vehicleType: "Bán tải",
    entryHour: 17,
    entryTime: "17:14:27",
    exitTime: "18:52:03",
    feeVnd: 25000,
    isMonthly: false,
    status: "EXITED",
  },
  {
    id: 99,
    plate: "30E90211",
    plateDisplay: "30E-902.11",
    rfidUid: "92FA441B",
    lotId: "zone-a",
    zoneGroup: "DAY-A",
    slotCode: "A2",
    vehicleType: "Vé tháng RFID",
    entryHour: 18,
    entryTime: "18:22:50",
    exitTime: "21:10:08",
    feeVnd: 0,
    isMonthly: true,
    status: "EXITED",
  },
  {
    id: 98,
    plate: "51H33812",
    plateDisplay: "51H-338.12",
    rfidUid: "4E71B903",
    lotId: "zone-b",
    zoneGroup: "DAY-B",
    slotCode: "B3",
    vehicleType: "SUV / CUV",
    entryHour: 19,
    entryTime: "19:08:14",
    exitTime: "21:45:39",
    feeVnd: 30000,
    isMonthly: false,
    status: "EXITED",
  },
  {
    id: 97,
    plate: "30F11820",
    plateDisplay: "30F-118.20",
    rfidUid: "0A93E217",
    lotId: "zone-a",
    zoneGroup: "DAY-A",
    slotCode: "A3",
    vehicleType: "Ô tô con",
    entryHour: 6,
    entryTime: "06:35:00",
    exitTime: "07:05:19",
    feeVnd: 15000,
    isMonthly: false,
    status: "EXITED",
  },
];

export function formatVnd(amount: number | null, isMonthly: boolean): string {
  if (isMonthly) return "Vé tháng";
  if (amount === null) return "Đang tính";
  return `${amount.toLocaleString("vi-VN")} đ`;
}
