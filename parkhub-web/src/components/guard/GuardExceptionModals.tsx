import * as React from "react";
import {
  AlertTriangle,
  Check,
  FileWarning,
  LockOpen,
  Search,
  Volume2,
  X,
} from "lucide-react";
import {
  LOST_TICKET_PENALTY_VND,
  MANUAL_OPEN_REASONS,
  PARKED_VEHICLES_FOR_LOST_TICKET,
  type ParkedLookupVehicle,
  formatCurrencyVnd,
  playMismatchWarningTone,
} from "@/data/mockGuardGate";
import { cn } from "@/lib/utils";

/* 1. MODAL SỬA BIỂN SỐ (F2 hoặc bấm vào biển số) */
export function EditPlateModal({
  initialPlate,
  onSave,
  onClose,
}: {
  initialPlate: string;
  onSave: (newPlate: string, reason: string) => void;
  onClose: () => void;
}) {
  const [plateValue, setPlateValue] = React.useState(initialPlate);
  const [reason, setReason] = React.useState("Biển mờ / bám bẩn làm OCR đọc sai ký tự");
  const inputRef = React.useRef<HTMLInputElement>(null);

  React.useEffect(() => {
    inputRef.current?.focus();
    inputRef.current?.select();
  }, []);

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    const trimmed = plateValue.trim().toUpperCase();
    if (!trimmed) return;
    onSave(trimmed, reason.trim() || "Bảo vệ chỉnh sửa biển số");
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="edit-plate-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#1F1A1C]/60 p-4"
    >
      <div className="w-full max-w-xl rounded-[8px] border-2 border-[#1F1A1C] bg-[#FFFFFF] p-6">
        <div className="flex items-center justify-between border-b border-[#ECE6E8] pb-3">
          <h2 id="edit-plate-title" className="text-[22px] font-bold text-[#1F1A1C]">
            Sửa biển số nhận dạng (F2)
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng cửa sổ"
            className="inline-flex min-h-[56px] min-w-[56px] items-center justify-center rounded-[8px] border border-[#CFC5C9] bg-[#FFFFFF] text-[#1F1A1C]"
          >
            <X className="h-6 w-6" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          <div>
            <label
              htmlFor="plate-edit-input"
              className="block text-[18px] font-semibold text-[#1F1A1C]"
            >
              Biển số thực tế quan sát trên camera (gốc: {initialPlate})
            </label>
            <input
              ref={inputRef}
              id="plate-edit-input"
              type="text"
              value={plateValue}
              onChange={(e) => setPlateValue(e.target.value.toUpperCase())}
              maxLength={14}
              className="mt-2 h-[72px] w-full rounded-[8px] border-2 border-[#1F1A1C] bg-[#FAF7F8] px-4 font-mono text-[48px] font-bold uppercase tracking-[0.04em] text-[#1F1A1C]"
            />
          </div>

          <div>
            <label
              htmlFor="plate-edit-reason"
              className="block text-[18px] font-semibold text-[#1F1A1C]"
            >
              Ghi chú lưu nhật ký kiểm soát
            </label>
            <input
              id="plate-edit-reason"
              type="text"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              className="mt-1.5 min-h-[56px] w-full rounded-[8px] border border-[#CFC5C9] bg-[#FFFFFF] px-3.5 text-[18px] text-[#1F1A1C]"
            />
          </div>

          <div className="grid grid-cols-2 gap-3 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="min-h-[58px] rounded-[8px] border-2 border-[#CFC5C9] bg-[#FFFFFF] px-4 text-[18px] font-bold text-[#1F1A1C]"
            >
              Hủy bỏ (Esc)
            </button>
            <button
              type="submit"
              className="min-h-[58px] rounded-[8px] border-2 border-[#16A34A] bg-[#16A34A] px-4 text-[18px] font-bold text-[#FFFFFF]"
            >
              Cập nhật biển số (Enter)
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

/* 2. NGOẠI LỆ BẮT BUỘC: BIỂN SỐ LÚC RA KHÁC LÚC VÀO (Xác nhận hoặc Từ chối) */
export function MismatchAlertBanner({
  entryPlate,
  exitPlate,
  rfidUid,
  slotCode,
  onConfirmAllow,
  onEditPlate,
  onRejectVehicle,
}: {
  entryPlate: string;
  exitPlate: string;
  rfidUid: string;
  slotCode: string;
  onConfirmAllow: () => void;
  onEditPlate: () => void;
  onRejectVehicle: () => void;
}) {
  return (
    <div
      role="alertdialog"
      aria-labelledby="mismatch-heading"
      className="rounded-[8px] border-[3px] border-[#D97706] bg-[#FFFBEB] p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <AlertTriangle className="h-7 w-7 shrink-0 text-[#D97706]" />
          <div>
            <h2
              id="mismatch-heading"
              className="text-[20px] font-bold text-[#1F1A1C]"
            >
              CẢNH BÁO: BIỂN SỐ LÚC RA KHÁC LÚC VÀO — BẮT BUỘC KIỂM TRA
            </h2>
            <p className="text-[18px] text-[#1F1A1C]">
              Thẻ <span className="font-mono font-bold">{rfidUid}</span> (Ô{" "}
              <span className="font-bold">{slotCode}</span>): Lúc vào{" "}
              <span className="font-mono font-bold underline">{entryPlate}</span>{" "}
              ≠ Lúc ra{" "}
              <span className="font-mono font-bold text-[#DC2626] underline">
                {exitPlate}
              </span>
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={playMismatchWarningTone}
          className="inline-flex min-h-[56px] items-center gap-2 rounded-[8px] border-2 border-[#D97706] bg-[#FFFFFF] px-4 text-[18px] font-bold text-[#1F1A1C]"
        >
          <Volume2 className="h-5 w-5 text-[#D97706]" />
          Phát lại âm báo
        </button>
      </div>

      <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-3">
        <button
          type="button"
          onClick={onRejectVehicle}
          className="min-h-[58px] rounded-[8px] border-2 border-[#DC2626] bg-[#DC2626] px-4 text-[18px] font-bold text-[#FFFFFF]"
        >
          TỪ CHỐI &amp; GIỮ XE KIỂM TRA
        </button>
        <button
          type="button"
          onClick={onEditPlate}
          className="min-h-[58px] rounded-[8px] border-2 border-[#1F1A1C] bg-[#FFFFFF] px-4 text-[18px] font-bold text-[#1F1A1C]"
        >
          DO OCR ĐỌC NHẦM → SỬA BIỂN (F2)
        </button>
        <button
          type="button"
          onClick={onConfirmAllow}
          className="min-h-[58px] rounded-[8px] border-2 border-[#D97706] bg-[#FFFFFF] px-4 text-[18px] font-bold text-[#D97706]"
        >
          XÁC NHẬN ĐÃ ĐỐI CHIẾU GIẤY TỜ
        </button>
      </div>
    </div>
  );
}

/* 3. MODAL MẤT VÉ / MỞ BARRIER THỦ CÔNG (F4) */
export function IncidentAndLostTicketModal({
  initialTab = "lost_ticket",
  parkedVehicles = PARKED_VEHICLES_FOR_LOST_TICKET,
  lostTicketPenalty = LOST_TICKET_PENALTY_VND,
  onResolveLostTicket,
  onManualOpenBarrier,
  onClose,
}: {
  initialTab?: "lost_ticket" | "manual_open";
  /** Danh sách xe đang trong bãi (dữ liệu thật từ /api/guard); mặc định là dữ liệu DEMO */
  parkedVehicles?: ParkedLookupVehicle[];
  /** Phạt mất thẻ theo bảng giá hiện hành */
  lostTicketPenalty?: number;
  onResolveLostTicket: (
    vehicle: ParkedLookupVehicle,
    totalFee: number,
    identityNote: string
  ) => void;
  onManualOpenBarrier: (reason: string, extraNote: string) => void;
  onClose: () => void;
}) {
  const [tab, setTab] = React.useState<"lost_ticket" | "manual_open">(initialTab);
  const [query, setQuery] = React.useState("");
  const [selectedVehicle, setSelectedVehicle] =
    React.useState<ParkedLookupVehicle | null>(parkedVehicles[0] ?? null);
  const [identityDoc, setIdentityDoc] = React.useState("");

  const [selectedReason, setSelectedReason] = React.useState<string>("");
  const [manualNote, setManualNote] = React.useState("");

  const cleanQ = query.replace(/[^A-Z0-9]/gi, "").toUpperCase();
  const matches = parkedVehicles.filter(
    (item) =>
      !cleanQ ||
      item.plateClean.includes(cleanQ) ||
      item.slotCode.toUpperCase().includes(cleanQ)
  );

  const totalLostFee = (selectedVehicle?.parkingFee ?? 0) + lostTicketPenalty;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="incident-modal-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#1F1A1C]/60 p-4"
    >
      <div className="w-full max-w-3xl rounded-[8px] border-2 border-[#1F1A1C] bg-[#FFFFFF] p-6">
        <div className="flex items-center justify-between border-b border-[#ECE6E8] pb-3">
          <h2
            id="incident-modal-title"
            className="text-[22px] font-bold text-[#1F1A1C]"
          >
            Xử lý Mất vé &amp; Mở Barrier thủ công (F4)
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng cửa sổ"
            className="inline-flex min-h-[56px] min-w-[56px] items-center justify-center rounded-[8px] border border-[#CFC5C9] bg-[#FFFFFF] text-[#1F1A1C]"
          >
            <X className="h-6 w-6" />
          </button>
        </div>

        {/* Chuyển giữa 2 nghiệp vụ ngoại lệ */}
        <div className="mt-4 grid grid-cols-2 gap-3">
          <button
            type="button"
            onClick={() => setTab("lost_ticket")}
            className={cn(
              "flex min-h-[56px] items-center justify-center gap-2 rounded-[8px] border-2 px-4 text-[18px] font-bold",
              tab === "lost_ticket"
                ? "border-[#D97706] bg-[#FFFBEB] text-[#1F1A1C]"
                : "border-[#CFC5C9] bg-[#FFFFFF] text-[#6B6266]"
            )}
          >
            <FileWarning className="h-5 w-5 text-[#D97706]" />
            Khách mất thẻ / Mất vé
          </button>
          <button
            type="button"
            onClick={() => setTab("manual_open")}
            className={cn(
              "flex min-h-[56px] items-center justify-center gap-2 rounded-[8px] border-2 px-4 text-[18px] font-bold",
              tab === "manual_open"
                ? "border-[#D97706] bg-[#FFFBEB] text-[#1F1A1C]"
                : "border-[#CFC5C9] bg-[#FFFFFF] text-[#6B6266]"
            )}
          >
            <LockOpen className="h-5 w-5 text-[#D97706]" />
            Mở Barrier thủ công (Ghi nhật ký)
          </button>
        </div>

        {tab === "lost_ticket" ? (
          <div className="mt-5 space-y-4">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3.5 top-1/2 h-5 w-5 -translate-y-1/2 text-[#6B6266]" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value.toUpperCase())}
                placeholder="Nhập biển số xe cần tra cứu (VD: 30A12345)..."
                className="min-h-[56px] w-full rounded-[8px] border-2 border-[#CFC5C9] bg-[#FAF7F8] pl-11 pr-4 font-mono text-[20px] font-bold uppercase text-[#1F1A1C]"
              />
            </div>

            {matches.length === 0 && (
              <p className="rounded-[8px] border border-[#ECE6E8] bg-[#FAF7F8] px-4 py-3 text-[18px] text-[#6B6266]">
                {parkedVehicles.length === 0
                  ? "Không có xe nào đang trong bãi."
                  : "Không tìm thấy xe khớp với biển số đã nhập."}
              </p>
            )}
            <div className="grid max-h-[176px] grid-cols-1 gap-2 overflow-y-auto sm:grid-cols-2">
              {matches.map((veh) => {
                const active = veh.plateClean === selectedVehicle?.plateClean;
                return (
                  <button
                    key={veh.plateClean}
                    type="button"
                    onClick={() => setSelectedVehicle(veh)}
                    className={cn(
                      "flex min-h-[58px] items-center justify-between rounded-[8px] border-2 px-4 py-2 text-left",
                      active
                        ? "border-[#1F1A1C] bg-[#FAF7F8]"
                        : "border-[#ECE6E8] bg-[#FFFFFF]"
                    )}
                  >
                    <div>
                      <span className="font-mono text-[20px] font-bold text-[#1F1A1C]">
                        {veh.plate}
                      </span>
                      <span className="ml-2 text-[18px] text-[#6B6266]">
                        · Ô {veh.slotCode}
                      </span>
                    </div>
                    <span className="tnum text-[18px] font-medium text-[#6B6266]">
                      Vào {veh.entryTime}
                    </span>
                  </button>
                );
              })}
            </div>

            <div className="rounded-[8px] border border-[#CFC5C9] bg-[#FAF7F8] p-4">
              <div className="flex flex-wrap items-center justify-between gap-2 text-[18px]">
                <span>
                  Phí đỗ xe ({selectedVehicle?.durationText ?? "chưa chọn xe"}):{" "}
                  <strong className="tnum">
                    {formatCurrencyVnd(selectedVehicle?.parkingFee ?? 0)}
                  </strong>
                </span>
                <span>
                  Phụ thu mất thẻ RFID quy định:{" "}
                  <strong className="tnum text-[#D97706]">
                    +{formatCurrencyVnd(lostTicketPenalty)}
                  </strong>
                </span>
              </div>
              <div className="mt-2 flex items-baseline justify-between border-t border-[#ECE6E8] pt-2">
                <span className="text-[20px] font-bold text-[#1F1A1C]">
                  TỔNG PHẢI THU MẤT VÉ:
                </span>
                <span className="tnum text-[48px] font-bold leading-none text-[#1F1A1C]">
                  {formatCurrencyVnd(totalLostFee)}
                </span>
              </div>
            </div>

            <div>
              <label
                htmlFor="lost-id-doc"
                className="block text-[18px] font-semibold text-[#1F1A1C]"
              >
                Số CCCD / Cavet xe &amp; Số điện thoại người nhận xe (bắt buộc)
              </label>
              <input
                id="lost-id-doc"
                type="text"
                value={identityDoc}
                onChange={(e) => setIdentityDoc(e.target.value)}
                placeholder="VD: CCCD 001099012345 - SĐT 0912345678"
                className="mt-1.5 min-h-[56px] w-full rounded-[8px] border-2 border-[#CFC5C9] bg-[#FFFFFF] px-3.5 text-[18px] text-[#1F1A1C]"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <button
                type="button"
                onClick={onClose}
                className="min-h-[58px] rounded-[8px] border-2 border-[#CFC5C9] bg-[#FFFFFF] text-[18px] font-bold text-[#1F1A1C]"
              >
                Đóng (Esc)
              </button>
              <button
                type="button"
                disabled={!identityDoc.trim() || !selectedVehicle}
                onClick={() =>
                  selectedVehicle &&
                  onResolveLostTicket(
                    selectedVehicle,
                    totalLostFee,
                    identityDoc.trim()
                  )
                }
                className="min-h-[58px] rounded-[8px] border-2 border-[#16A34A] bg-[#16A34A] text-[18px] font-bold text-[#FFFFFF] disabled:opacity-40"
              >
                XÁC NHẬN THU TIỀN &amp; MỞ BARRIE
              </button>
            </div>
          </div>
        ) : (
          <div className="mt-5 space-y-4">
            <p className="text-[18px] font-semibold text-[#1F1A1C]">
              Chọn lý do mở barrier thủ công (bắt buộc — lưu vào nhật ký quản lý):
            </p>
            <div className="space-y-2.5">
              {MANUAL_OPEN_REASONS.map((reason) => {
                const chosen = selectedReason === reason;
                return (
                  <button
                    key={reason}
                    type="button"
                    onClick={() => setSelectedReason(reason)}
                    className={cn(
                      "flex min-h-[56px] w-full items-center justify-between rounded-[8px] border-2 px-4 text-left text-[18px] font-semibold",
                      chosen
                        ? "border-[#1F1A1C] bg-[#FAF7F8] text-[#1F1A1C]"
                        : "border-[#ECE6E8] bg-[#FFFFFF] text-[#1F1A1C]"
                    )}
                  >
                    <span>{reason}</span>
                    {chosen && <Check className="h-5 w-5 text-[#16A34A]" />}
                  </button>
                );
              })}
            </div>

            <div>
              <label
                htmlFor="manual-open-note"
                className="block text-[18px] font-semibold text-[#1F1A1C]"
              >
                Ghi chú bổ sung (biển số / tên đơn vị nếu có)
              </label>
              <input
                id="manual-open-note"
                type="text"
                value={manualNote}
                onChange={(e) => setManualNote(e.target.value)}
                placeholder="Nhập ghi chú thêm..."
                className="mt-1.5 min-h-[56px] w-full rounded-[8px] border border-[#CFC5C9] bg-[#FFFFFF] px-3.5 text-[18px] text-[#1F1A1C]"
              />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <button
                type="button"
                onClick={onClose}
                className="min-h-[58px] rounded-[8px] border-2 border-[#CFC5C9] bg-[#FFFFFF] text-[18px] font-bold text-[#1F1A1C]"
              >
                Hủy bỏ (Esc)
              </button>
              <button
                type="button"
                disabled={!selectedReason}
                onClick={() =>
                  onManualOpenBarrier(selectedReason, manualNote.trim())
                }
                className="min-h-[58px] rounded-[8px] border-2 border-[#16A34A] bg-[#16A34A] text-[18px] font-bold text-[#FFFFFF] disabled:opacity-40"
              >
                GHI NHẬT KÝ &amp; MỞ BARRIE
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

/* 4. MODAL KẾT CA & ĐỐI SOÁT TIỀN MẶT */
export function EndShiftModal({
  guardName,
  shiftName,
  laneName,
  totalVehicles,
  systemExpectedCash,
  onConfirmHandover,
  onClose,
}: {
  guardName: string;
  shiftName: string;
  laneName: string;
  totalVehicles: number;
  systemExpectedCash: number;
  onConfirmHandover: (actualCash: number, note: string) => void;
  onClose: () => void;
}) {
  const [cashText, setCashText] = React.useState(String(systemExpectedCash));
  const [note, setNote] = React.useState("");

  const actualCash = Number(cashText.replace(/[^0-9]/g, "")) || 0;
  const diff = actualCash - systemExpectedCash;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="end-shift-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#1F1A1C]/60 p-4"
    >
      <div className="w-full max-w-xl rounded-[8px] border-2 border-[#1F1A1C] bg-[#FFFFFF] p-6">
        <div className="flex items-center justify-between border-b border-[#ECE6E8] pb-3">
          <div>
            <h2
              id="end-shift-title"
              className="text-[22px] font-bold text-[#1F1A1C]"
            >
              Kết ca &amp; Bàn giao tiền mặt
            </h2>
            <p className="text-[18px] text-[#6B6266]">
              {guardName} · {shiftName} · {laneName}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng cửa sổ kết ca"
            className="inline-flex min-h-[56px] min-w-[56px] items-center justify-center rounded-[8px] border border-[#CFC5C9] bg-[#FFFFFF] text-[#1F1A1C]"
          >
            <X className="h-6 w-6" />
          </button>
        </div>

        <div className="mt-5 space-y-4">
          <div className="grid grid-cols-2 gap-3 rounded-[8px] border border-[#CFC5C9] bg-[#FAF7F8] p-4">
            <div>
              <p className="text-[18px] text-[#6B6266]">Tổng lượt xe qua làn</p>
              <p className="tnum mt-1 text-[32px] font-bold text-[#1F1A1C]">
                {totalVehicles} xe
              </p>
            </div>
            <div>
              <p className="text-[18px] text-[#6B6266]">Tổng tiền hệ thống tính</p>
              <p className="tnum mt-1 text-[32px] font-bold text-[#1F1A1C]">
                {formatCurrencyVnd(systemExpectedCash)}
              </p>
            </div>
          </div>

          <div>
            <label
              htmlFor="actual-cash-input"
              className="block text-[18px] font-semibold text-[#1F1A1C]"
            >
              Tiền mặt thực tế kiểm đếm tại két (VNĐ)
            </label>
            <input
              id="actual-cash-input"
              type="text"
              inputMode="numeric"
              value={cashText}
              onChange={(e) =>
                setCashText(e.target.value.replace(/[^0-9]/g, ""))
              }
              className="tnum mt-1.5 h-[68px] w-full rounded-[8px] border-2 border-[#1F1A1C] bg-[#FFFFFF] px-4 font-mono text-[42px] font-bold text-[#1F1A1C]"
            />
          </div>

          <div
            className={cn(
              "flex items-center justify-between rounded-[8px] border-2 px-4 py-3 text-[20px] font-bold",
              diff === 0
                ? "border-[#16A34A] bg-[#FFFFFF] text-[#16A34A]"
                : diff < 0
                ? "border-[#DC2626] bg-[#FFFFFF] text-[#DC2626]"
                : "border-[#D97706] bg-[#FFFFFF] text-[#D97706]"
            )}
          >
            <span>Chênh lệch đối soát:</span>
            <span className="tnum font-mono text-[26px]">
              {diff === 0
                ? "Khớp đủ 0 đ"
                : diff > 0
                ? `Thừa +${formatCurrencyVnd(diff)}`
                : `Thiếu -${formatCurrencyVnd(Math.abs(diff))}`}
            </span>
          </div>

          <div>
            <label
              htmlFor="handover-note"
              className="block text-[18px] font-semibold text-[#1F1A1C]"
            >
              Ghi chú bàn giao ca {diff !== 0 ? "(bắt buộc giải trình chênh lệch)" : ""}
            </label>
            <input
              id="handover-note"
              type="text"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Ghi chú tình trạng thiết bị hoặc lý do lệch tiền..."
              className="mt-1.5 min-h-[56px] w-full rounded-[8px] border border-[#CFC5C9] bg-[#FFFFFF] px-3.5 text-[18px] text-[#1F1A1C]"
            />
          </div>

          <div className="grid grid-cols-2 gap-3 pt-1">
            <button
              type="button"
              onClick={onClose}
              className="min-h-[58px] rounded-[8px] border-2 border-[#CFC5C9] bg-[#FFFFFF] text-[18px] font-bold text-[#1F1A1C]"
            >
              Quay lại ca trực
            </button>
            <button
              type="button"
              disabled={diff !== 0 && !note.trim()}
              onClick={() => onConfirmHandover(actualCash, note.trim())}
              className="min-h-[58px] rounded-[8px] border-2 border-[#16A34A] bg-[#16A34A] text-[18px] font-bold text-[#FFFFFF] disabled:opacity-40"
            >
              XÁC NHẬN BÀN GIAO CA
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
