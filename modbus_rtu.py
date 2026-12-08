"""Giao thức Modbus RTU, bảng thanh ghi và bộ mô phỏng ESP32 cho bãi đỗ 6 ô."""

from __future__ import annotations

from dataclasses import dataclass
import struct
import time
from typing import Protocol


UNIT_ENTRANCE = 1
UNIT_EXIT = 2

HOLDING_COUNT = 8
INPUT_COUNT_BASE = 13
INPUT_COUNT = 20

FC_READ_HOLDING = 0x03
FC_READ_INPUT = 0x04
FC_WRITE_MULTIPLE = 0x10

EXC_ILLEGAL_FUNCTION = 0x01
EXC_ILLEGAL_ADDRESS = 0x02
EXC_ILLEGAL_VALUE = 0x03
EXC_SERVER_FAILURE = 0x04

OP_NONE = 0
OP_UPDATE_LED = 1
OP_OPEN_GATE = 2

LED_AVAILABLE = 0
LED_READING_PLATE = 1
LED_GUIDE_SLOT = 2
LED_LOT_FULL = 3
LED_WAIT_CHECK = 4
LED_EXIT_INVITE = 5
LED_WAIT_SLOT = 6
LED_GATE_OPENING = 7
LED_GATE_CLOSING = 8
LED_DEVICE_ERROR = 9

RESULT_NONE = 0
RESULT_ACCEPTED = 1
RESULT_BUSY_OR_WRONG_VISIT = 2
RESULT_INVALID_DATA = 3
RESULT_DEVICE_OR_SLOT_ERROR = 4

GATE_UNKNOWN = 0
GATE_CLOSED = 1
GATE_OPENING = 2
GATE_OPEN = 3
GATE_CLOSING = 4
GATE_FAULT = 5

IN_FRONT_SENSOR = 1 << 0
IN_BARRIER_ZONE = 1 << 1
IN_PAST_SENSOR = 1 << 2
IN_OPEN_LIMIT = 1 << 3
IN_CLOSED_LIMIT = 1 << 4
GATE_INPUTS_MASK = 0x001F

ALL_SLOTS_MASK = 0x003F
UNKNOWN_AVAILABLE_COUNT = 0xFFFF


@dataclass(frozen=True)
class SlotInfo:
    slot_id: int
    name: str
    bit: int
    side_label: str
    row_number: int

    @property
    def mask(self) -> int:
        return 1 << self.bit

    @property
    def led_line1(self) -> str:
        return f"RẼ {self.side_label} → {self.name}"

    @property
    def led_line2(self) -> str:
        return f"Ô THỨ {self.row_number}"


SLOTS: dict[int, SlotInfo] = {
    1: SlotInfo(1, "A1", 0, "TRÁI", 1),
    2: SlotInfo(2, "A2", 1, "TRÁI", 2),
    3: SlotInfo(3, "A3", 2, "TRÁI", 3),
    4: SlotInfo(4, "B1", 3, "PHẢI", 1),
    5: SlotInfo(5, "B2", 4, "PHẢI", 2),
    6: SlotInfo(6, "B3", 5, "PHẢI", 3),
}

SLOT_BY_NAME: dict[str, SlotInfo] = {info.name: info for info in SLOTS.values()}
# Thứ tự ưu tiên đề xuất: A1, B1, A2, B2, A3, B3.
SLOT_PRIORITY: tuple[int, ...] = (1, 4, 2, 5, 3, 6)


def compute_available_mask(valid_mask: int, occupied_mask: int, reserved_mask: int) -> int:
    """Tính mặt nạ các ô có dữ liệu hợp lệ, đang trống và chưa giữ cho lượt khác."""
    return valid_mask & ~(occupied_mask | reserved_mask) & ALL_SLOTS_MASK


def choose_best_slot(available_mask: int) -> int:
    """Chọn mã ô (1–6) theo thứ tự ưu tiên A1, B1, A2, B2, A3, B3; trả 0 nếu hết ô."""
    for slot_id in SLOT_PRIORITY:
        if available_mask & SLOTS[slot_id].mask:
            return slot_id
    return 0


def format_led_text(led_shown: int, slot_shown: int, available_count: int) -> tuple[str, str]:
    """Trả về nội dung hai dòng hiển thị trên bảng LED theo mã màn hình 0–9."""
    if led_shown == LED_AVAILABLE:
        if available_count == UNKNOWN_AVAILABLE_COUNT:
            return ("CHỜ KIỂM TRA", "")
        return (f"CÒN {available_count} CHỖ", "MỜI XE VÀO" if available_count > 0 else "")
    if led_shown == LED_READING_PLATE:
        return ("ĐANG ĐỌC BIỂN", "GIỮ XE ĐỨNG YÊN")
    if led_shown == LED_GUIDE_SLOT and slot_shown in SLOTS:
        slot = SLOTS[slot_shown]
        return (slot.led_line1, slot.led_line2)
    if led_shown == LED_LOT_FULL:
        return ("BÃI ĐẦY", "XIN VUI LÒNG CHỜ")
    if led_shown == LED_WAIT_CHECK:
        return ("CHỜ KIỂM TRA", "LIÊN HỆ NHÂN VIÊN")
    if led_shown == LED_EXIT_INVITE:
        return ("MỜI XE RA", "CHÚC THƯỢNG LỘ")
    if led_shown == LED_WAIT_SLOT:
        return ("CHỜ CẤP Ô", "ĐANG GIỮ CHỖ TRƯỚC")
    if led_shown == LED_GATE_OPENING:
        return ("ĐANG MỞ CỔNG", "XIN CHỜ MỞ HẾT")
    if led_shown == LED_GATE_CLOSING:
        return ("ĐANG ĐÓNG CỔNG", "KHÔNG ĐI QUA")
    return ("LỖI THIẾT BỊ", "MẤT KẾT NỐI")


def pack_u32_words(value: int) -> tuple[int, int]:
    """Tách số U32 thành (word cao, word thấp) 16 bit."""
    if not 0 <= value <= 0xFFFFFFFF:
        raise ValueError(f"Giá trị U32 nằm ngoài phạm vi: {value}")
    return (value >> 16) & 0xFFFF, value & 0xFFFF


def unpack_u32_words(high: int, low: int) -> int:
    """Ghép hai thanh ghi 16 bit (word cao trước, word thấp sau) thành U32."""
    return ((high & 0xFFFF) << 16) | (low & 0xFFFF)


def normalize_rfid_uid(uid_hex: str) -> str:
    """Chuẩn hóa mã thẻ RFID dạng hex in hoa (4 đến 8 byte, tức 8..16 ký tự hex chẵn)."""
    cleaned = "".join(ch for ch in uid_hex.strip().upper() if ch not in (" ", ":", "-"))
    if not cleaned:
        return ""
    if len(cleaned) % 2 != 0 or not (4 <= len(cleaned) // 2 <= 8):
        raise ValueError(f"Mã thẻ RFID phải gồm 4..8 byte hex chẵn, nhận: {uid_hex!r}")
    bytes.fromhex(cleaned)
    return cleaned


def pack_rfid_uid_words(uid_hex: str) -> tuple[int, tuple[int, int, int, int]]:
    """Đóng gói chuỗi UID hex thành (độ dài byte, 4 thanh ghi 16 bit ở offset 16..19)."""
    cleaned = normalize_rfid_uid(uid_hex)
    if not cleaned:
        return 0, (0, 0, 0, 0)
    raw = bytes.fromhex(cleaned)
    padded = raw.ljust(8, b"\x00")
    words = struct.unpack(">4H", padded)
    return len(raw), (words[0], words[1], words[2], words[3])


def unpack_rfid_uid_words(uid_len: int, words4: tuple[int, int, int, int]) -> str:
    """Giải mã (độ dài byte, 4 thanh ghi 16 bit) thành chuỗi UID hex in hoa."""
    if uid_len <= 0:
        return ""
    safe_len = min(8, uid_len)
    raw = struct.pack(">4H", *(w & 0xFFFF for w in words4))[:safe_len]
    return raw.hex().upper()


@dataclass(frozen=True)
class HoldingCommand:
    """Khối 8 thanh ghi holding (offset 0–7) Pi gửi xuống ESP32 qua FC16."""

    cmd_seq: int
    visit_id: int
    op: int
    led_mode: int
    slot_id: int
    available_count: int

    def to_words(self) -> tuple[int, int, int, int, int, int, int, int]:
        for name, val in (("op", self.op), ("led_mode", self.led_mode),
                          ("slot_id", self.slot_id), ("available_count", self.available_count)):
            if not 0 <= val <= 0xFFFF:
                raise ValueError(f"Trường {name} vượt 16 bit: {val}")
        seq_hi, seq_lo = pack_u32_words(self.cmd_seq)
        vis_hi, vis_lo = pack_u32_words(self.visit_id)
        return (
            seq_hi,
            seq_lo,
            vis_hi,
            vis_lo,
            self.op,
            self.led_mode,
            self.slot_id,
            self.available_count,
        )

    @classmethod
    def from_words(cls, words: list[int] | tuple[int, ...]) -> HoldingCommand:
        if len(words) != HOLDING_COUNT:
            raise ValueError(f"Cần đúng {HOLDING_COUNT} thanh ghi holding, nhận {len(words)}")
        return cls(
            cmd_seq=unpack_u32_words(words[0], words[1]),
            visit_id=unpack_u32_words(words[2], words[3]),
            op=words[4] & 0xFFFF,
            led_mode=words[5] & 0xFFFF,
            slot_id=words[6] & 0xFFFF,
            available_count=words[7] & 0xFFFF,
        )


@dataclass(frozen=True)
class InputSnapshot:
    """Bản chụp 20 thanh ghi input (offset 0–19, gồm cả RFID RC522) Pi đọc từ ESP32 qua FC04."""

    ack_seq: int
    result: int
    gate_state: int
    gate_inputs: int
    last_passed_visit: int
    occupied_mask: int
    valid_mask: int
    active_visit: int
    led_shown: int
    slot_shown: int
    rfid_seq: int = 0
    rfid_uid: str = ""

    def to_words(self) -> tuple[int, ...]:
        ack_hi, ack_lo = pack_u32_words(self.ack_seq)
        pass_hi, pass_lo = pack_u32_words(self.last_passed_visit)
        act_hi, act_lo = pack_u32_words(self.active_visit)
        rfid_hi, rfid_lo = pack_u32_words(self.rfid_seq)
        uid_len, uid_words = pack_rfid_uid_words(self.rfid_uid)
        return (
            ack_hi,
            ack_lo,
            self.result & 0xFFFF,
            self.gate_state & 0xFFFF,
            self.gate_inputs & GATE_INPUTS_MASK,
            pass_hi,
            pass_lo,
            self.occupied_mask & ALL_SLOTS_MASK,
            self.valid_mask & ALL_SLOTS_MASK,
            act_hi,
            act_lo,
            self.led_shown & 0xFFFF,
            self.slot_shown & 0xFFFF,
            rfid_hi,
            rfid_lo,
            uid_len & 0xFFFF,
            uid_words[0],
            uid_words[1],
            uid_words[2],
            uid_words[3],
        )

    @classmethod
    def from_words(cls, words: list[int] | tuple[int, ...]) -> InputSnapshot:
        if len(words) not in (INPUT_COUNT_BASE, INPUT_COUNT):
            raise ValueError(f"Cần {INPUT_COUNT} thanh ghi input, nhận {len(words)}")
        rfid_seq = 0
        rfid_uid = ""
        if len(words) == INPUT_COUNT:
            rfid_seq = unpack_u32_words(words[13], words[14])
            uid_len = words[15] & 0xFFFF
            if 4 <= uid_len <= 8:
                rfid_uid = unpack_rfid_uid_words(
                    uid_len, (words[16], words[17], words[18], words[19])
                )
        return cls(
            ack_seq=unpack_u32_words(words[0], words[1]),
            result=words[2] & 0xFFFF,
            gate_state=words[3] & 0xFFFF,
            gate_inputs=words[4] & GATE_INPUTS_MASK,
            last_passed_visit=unpack_u32_words(words[5], words[6]),
            occupied_mask=words[7] & ALL_SLOTS_MASK,
            valid_mask=words[8] & ALL_SLOTS_MASK,
            active_visit=unpack_u32_words(words[9], words[10]),
            led_shown=words[11] & 0xFFFF,
            slot_shown=words[12] & 0xFFFF,
            rfid_seq=rfid_seq,
            rfid_uid=rfid_uid,
        )


class ModbusError(RuntimeError):
    """Lỗi truyền thông, CRC hoặc ngoại lệ từ thiết bị Modbus RTU."""


class ModbusExceptionError(ModbusError):
    """Thiết bị trả về mã ngoại lệ chuẩn của giao thức Modbus."""

    def __init__(self, unit_id: int, function_code: int, exception_code: int):
        self.unit_id = unit_id
        self.function_code = function_code
        self.exception_code = exception_code
        super().__init__(
            f"Thiết bị {unit_id:02d} báo ngoại lệ Modbus 0x{exception_code:02X} "
            f"cho hàm 0x{function_code:02X}"
        )


def crc16_modbus(data: bytes | bytearray | memoryview) -> int:
    """Tính CRC-16/MODBUS (đa thức đảo 0xA001, khởi tạo 0xFFFF)."""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 0x0001:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc & 0xFFFF


def append_crc(pdu_with_unit: bytes) -> bytes:
    """Đính kèm 2 byte CRC-16 (byte thấp trước, byte cao sau) vào cuối khung."""
    crc = crc16_modbus(pdu_with_unit)
    return pdu_with_unit + struct.pack("<H", crc)


def verify_frame_crc(frame: bytes) -> bool:
    """Kiểm tra độ dài tối thiểu và CRC-16 của khung Modbus RTU."""
    if len(frame) < 4:
        return False
    expected = crc16_modbus(frame[:-2])
    received = struct.unpack("<H", frame[-2:])[0]
    return expected == received


def build_read_request(unit_id: int, function_code: int, start: int, count: int) -> bytes:
    if not 1 <= unit_id <= 247:
        raise ValueError(f"Địa chỉ thiết bị không hợp lệ: {unit_id}")
    if function_code not in (FC_READ_HOLDING, FC_READ_INPUT):
        raise ValueError(f"Mã hàm đọc không hỗ trợ: 0x{function_code:02X}")
    body = struct.pack(">BBHH", unit_id, function_code, start, count)
    return append_crc(body)


def build_fc16_request(unit_id: int, start: int, words: list[int] | tuple[int, ...]) -> bytes:
    if not 1 <= unit_id <= 247:
        raise ValueError(f"Địa chỉ thiết bị không hợp lệ: {unit_id}")
    if not 1 <= len(words) <= 123:
        raise ValueError(f"Số lượng thanh ghi FC16 không hợp lệ: {len(words)}")
    count = len(words)
    header = struct.pack(">BBHHB", unit_id, FC_WRITE_MULTIPLE, start, count, count * 2)
    payload = b"".join(struct.pack(">H", w & 0xFFFF) for w in words)
    return append_crc(header + payload)


def parse_read_response(unit_id: int, function_code: int, count: int, frame: bytes) -> tuple[int, ...]:
    if not verify_frame_crc(frame):
        raise ModbusError(f"Khung phản hồi từ thiết bị {unit_id:02d} sai CRC hoặc bị cụt ({len(frame)} byte)")
    rx_unit, rx_fc = frame[0], frame[1]
    if rx_unit != unit_id:
        raise ModbusError(f"Sai địa chỉ phản hồi: chờ {unit_id:02d}, nhận {rx_unit:02d}")
    if rx_fc == (function_code | 0x80):
        if len(frame) != 5:
            raise ModbusError("Khung ngoại lệ Modbus sai độ dài")
        raise ModbusExceptionError(unit_id, function_code, frame[2])
    if rx_fc != function_code:
        raise ModbusError(f"Sai mã hàm phản hồi: chờ 0x{function_code:02X}, nhận 0x{rx_fc:02X}")
    expected_bytes = count * 2
    if len(frame) != 3 + expected_bytes + 2 or frame[2] != expected_bytes:
        raise ModbusError(f"Độ dài dữ liệu đọc không khớp: nhận {len(frame)} byte")
    return struct.unpack(f">{count}H", frame[3:-2])


def parse_fc16_response(unit_id: int, start: int, count: int, frame: bytes) -> None:
    if not verify_frame_crc(frame):
        raise ModbusError(f"Phản hồi FC16 từ thiết bị {unit_id:02d} sai CRC hoặc bị cụt ({len(frame)} byte)")
    rx_unit, rx_fc = frame[0], frame[1]
    if rx_unit != unit_id:
        raise ModbusError(f"Sai địa chỉ phản hồi FC16: chờ {unit_id:02d}, nhận {rx_unit:02d}")
    if rx_fc == (FC_WRITE_MULTIPLE | 0x80):
        if len(frame) != 5:
            raise ModbusError("Khung ngoại lệ FC16 sai độ dài")
        raise ModbusExceptionError(unit_id, FC_WRITE_MULTIPLE, frame[2])
    if rx_fc != FC_WRITE_MULTIPLE or len(frame) != 8:
        raise ModbusError("Khung xác nhận FC16 không hợp lệ")
    rx_start, rx_count = struct.unpack(">HH", frame[2:6])
    if rx_start != start or rx_count != count:
        raise ModbusError(
            f"Xác nhận FC16 lệch vùng ghi: chờ ({start}, {count}), nhận ({rx_start}, {rx_count})"
        )


class RtuTransport(Protocol):
    """Giao diện truyền nhận khung nhị phân trên đường RS-485."""

    def transceive(self, request: bytes, expected_len: int) -> bytes:
        ...

    def close(self) -> None:
        ...


class SerialRtuTransport:
    """Truyền Modbus RTU qua cổng USB–RS-485 (mặc định 19.200 baud, 8E1)."""

    def __init__(self, port: str, baudrate: int = 19200, timeout: float = 0.18):
        try:
            import serial  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ImportError(
                "Thiếu thư viện pyserial để mở USB–RS-485. "
                "Cài bằng: pip install pyserial"
            ) from exc
        self._serial = serial.Serial(
            port=port,
            baudrate=baudrate,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_EVEN,
            stopbits=serial.STOPBITS_ONE,
            timeout=timeout,
            write_timeout=timeout,
        )
        # Khoảng lặng 3.5 ký tự trên đường truyền (11 bit/ký tự ở 8E1, tối thiểu 1.75 ms).
        self._silent_interval = max(0.002, 3.5 * 11 / max(1200, baudrate))
        self._last_io = 0.0

    def transceive(self, request: bytes, expected_len: int) -> bytes:
        elapsed = time.monotonic() - self._last_io
        if elapsed < self._silent_interval:
            time.sleep(self._silent_interval - elapsed)
        self._serial.reset_input_buffer()
        self._serial.write(request)
        self._serial.flush()
        # Đọc trước 3 byte đầu để nhận biết nhanh khung ngoại lệ 5 byte.
        head = self._serial.read(3)
        if len(head) < 3:
            self._last_io = time.monotonic()
            return head
        if head[1] & 0x80:
            rest = self._serial.read(2)
        else:
            remaining = max(2, expected_len - 3)
            rest = self._serial.read(remaining)
        self._last_io = time.monotonic()
        return head + rest

    def close(self) -> None:
        if self._serial.is_open:
            self._serial.close()


class ModbusRtuClient:
    """Modbus RTU client trên Raspberry Pi giao tiếp với hai ESP32."""

    def __init__(self, transport: RtuTransport):
        self.transport = transport

    def read_holding_command(self, unit_id: int) -> HoldingCommand:
        req = build_read_request(unit_id, FC_READ_HOLDING, 0, HOLDING_COUNT)
        raw = self.transport.transceive(req, 3 + HOLDING_COUNT * 2 + 2)
        words = parse_read_response(unit_id, FC_READ_HOLDING, HOLDING_COUNT, raw)
        return HoldingCommand.from_words(words)

    def read_snapshot(self, unit_id: int) -> InputSnapshot:
        req = build_read_request(unit_id, FC_READ_INPUT, 0, INPUT_COUNT)
        raw = self.transport.transceive(req, 3 + INPUT_COUNT * 2 + 2)
        words = parse_read_response(unit_id, FC_READ_INPUT, INPUT_COUNT, raw)
        return InputSnapshot.from_words(words)

    def write_command(self, unit_id: int, command: HoldingCommand) -> None:
        words = command.to_words()
        req = build_fc16_request(unit_id, 0, words)
        raw = self.transport.transceive(req, 8)
        parse_fc16_response(unit_id, 0, HOLDING_COUNT, raw)

    def close(self) -> None:
        self.transport.close()


class SimulatedEsp32Unit:
    """Mô phỏng đầy đủ firmware Modbus RTU và máy trạng thái cổng của một ESP32."""

    def __init__(
        self,
        unit_id: int,
        occupied_mask: int = 0,
        valid_mask: int | None = None,
        comm_timeout_s: float = 5.0,
        local_slot_sensors: bool = True,
    ):
        if unit_id not in (UNIT_ENTRANCE, UNIT_EXIT):
            raise ValueError("Chỉ hỗ trợ thiết bị 01 (cổng vào) và 02 (cổng ra)")
        self.unit_id = unit_id
        self.online = True
        self.comm_timeout_s = comm_timeout_s
        self.local_slot_sensors = local_slot_sensors and (unit_id == UNIT_ENTRANCE)
        self._last_bus_at = time.monotonic()

        self._holding: tuple[int, ...] = (0,) * HOLDING_COUNT
        self.ack_seq = 0
        self.result = RESULT_NONE
        self._cached_seq = 0
        self._cached_words: tuple[int, ...] = ()
        self._cached_result = RESULT_NONE

        self.gate_state = GATE_CLOSED
        self.gate_inputs = IN_CLOSED_LIMIT
        self.last_passed_visit = 0
        self.active_visit = 0
        self._last_opened_visit = 0

        self.rfid_seq = 0
        self.rfid_uid = ""

        if self.local_slot_sensors:
            self.occupied_mask = occupied_mask & ALL_SLOTS_MASK
            self.valid_mask = ALL_SLOTS_MASK if valid_mask is None else (valid_mask & ALL_SLOTS_MASK)
        else:
            self.occupied_mask = 0
            self.valid_mask = 0

        self._idle_led_mode = LED_AVAILABLE if unit_id == UNIT_ENTRANCE else LED_WAIT_CHECK
        self._active_led_mode = self._idle_led_mode
        self._active_slot_id = 0
        self._available_count = (
            compute_available_mask(self.valid_mask, self.occupied_mask, 0).bit_count()
            if unit_id == UNIT_ENTRANCE
            else 0
        )
        # Theo dõi tiến trình xe đi qua vùng cổng: 0 chưa tới sau cổng, 1 đã chạm cảm biến sau cổng.
        self._reached_past_sensor = False

    def set_slot_sensors(self, occupied_mask: int, valid_mask: int = ALL_SLOTS_MASK) -> None:
        if self.unit_id != UNIT_ENTRANCE:
            return
        self.local_slot_sensors = True
        self.occupied_mask = occupied_mask & ALL_SLOTS_MASK
        self.valid_mask = valid_mask & ALL_SLOTS_MASK

    def tap_rfid(self, uid_hex: str) -> str:
        """Mô phỏng quẹt thẻ RFID RC522 tại cổng: tăng bộ đếm RFID_SEQ và lưu UID."""
        cleaned = normalize_rfid_uid(uid_hex)
        if not cleaned:
            raise ValueError("Mã thẻ RFID không được để trống")
        self.rfid_seq += 1
        self.rfid_uid = cleaned
        return cleaned

    def set_vehicle_sensors(self, *, front: bool, barrier: bool, past: bool) -> None:
        """Cập nhật ba cảm biến phát hiện xe quanh cổng và tự đóng khi xe đã qua an toàn."""
        limits = self.gate_inputs & (IN_OPEN_LIMIT | IN_CLOSED_LIMIT)
        bits = limits
        if front:
            bits |= IN_FRONT_SENSOR
        if barrier:
            bits |= IN_BARRIER_ZONE
        if past:
            bits |= IN_PAST_SENSOR
        self.gate_inputs = bits

        if self.gate_state == GATE_CLOSING and barrier:
            # Có vật cản trong vùng chắn khi đang hạ -> nâng lại thanh chắn để an toàn.
            self.gate_state = GATE_OPENING
            self.gate_inputs &= ~IN_CLOSED_LIMIT
            return

        if self.active_visit != 0 and self.gate_state == GATE_OPEN:
            if past:
                self._reached_past_sensor = True
            if self._reached_past_sensor and not barrier and not past:
                self.last_passed_visit = self.active_visit
                self._start_closing()

    def finish_opening(self) -> None:
        """Mô phỏng thanh chắn chạm công tắc hành trình mở hết."""
        if self.gate_state == GATE_OPENING:
            self.gate_state = GATE_OPEN
            self.gate_inputs = (self.gate_inputs & ~IN_CLOSED_LIMIT) | IN_OPEN_LIMIT

    def finish_closing(self) -> None:
        """Mô phỏng thanh chắn chạm công tắc hành trình đóng hết và kết thúc chu kỳ cổng."""
        if self.gate_state == GATE_CLOSING and not (self.gate_inputs & IN_BARRIER_ZONE):
            self.gate_state = GATE_CLOSED
            self.gate_inputs = (self.gate_inputs & ~IN_OPEN_LIMIT) | IN_CLOSED_LIMIT
            self.active_visit = 0
            self._active_slot_id = 0
            self._reached_past_sensor = False

    def abort_open_without_pass(self) -> None:
        """Đóng cổng khi xe lùi bỏ lượt và toàn bộ vùng cổng đã trống (không ghi LAST_PASSED_VISIT)."""
        if self.gate_state == GATE_OPEN and not (self.gate_inputs & (IN_FRONT_SENSOR | IN_BARRIER_ZONE | IN_PAST_SENSOR)):
            self._start_closing()

    def set_fault(self, faulted: bool) -> None:
        if faulted:
            self.gate_state = GATE_FAULT
            self.gate_inputs &= ~(IN_OPEN_LIMIT | IN_CLOSED_LIMIT)
        elif self.gate_state == GATE_FAULT:
            self.gate_state = GATE_CLOSED
            self.gate_inputs = (self.gate_inputs & ~IN_OPEN_LIMIT) | IN_CLOSED_LIMIT
            self.active_visit = 0
            self._active_slot_id = 0

    def _start_closing(self) -> None:
        self.gate_state = GATE_CLOSING
        self.gate_inputs &= ~(IN_OPEN_LIMIT | IN_CLOSED_LIMIT)

    def _compute_led_output(self, now: float) -> tuple[int, int]:
        if self.gate_state == GATE_FAULT or (now - self._last_bus_at) > self.comm_timeout_s:
            return LED_DEVICE_ERROR, 0
        if self.gate_state == GATE_OPENING:
            return LED_GATE_OPENING, 0
        if self.gate_state == GATE_CLOSING:
            return LED_GATE_CLOSING, 0
        if self.gate_state == GATE_OPEN and self.active_visit != 0:
            if self.unit_id == UNIT_EXIT:
                return LED_EXIT_INVITE, 0
            if self._active_led_mode == LED_GUIDE_SLOT and self._active_slot_id in SLOTS:
                return LED_GUIDE_SLOT, self._active_slot_id
            return self._active_led_mode, 0
        if self.active_visit != 0:
            return self._active_led_mode, 0
        return self._idle_led_mode, 0

    def snapshot(self, now: float | None = None) -> InputSnapshot:
        ts = time.monotonic() if now is None else now
        led_shown, slot_shown = self._compute_led_output(ts)
        return InputSnapshot(
            ack_seq=self.ack_seq,
            result=self.result,
            gate_state=self.gate_state,
            gate_inputs=self.gate_inputs,
            last_passed_visit=self.last_passed_visit,
            occupied_mask=self.occupied_mask if self.local_slot_sensors else 0,
            valid_mask=self.valid_mask if self.local_slot_sensors else 0,
            active_visit=self.active_visit,
            led_shown=led_shown,
            slot_shown=slot_shown,
            rfid_seq=self.rfid_seq,
            rfid_uid=self.rfid_uid,
        )

    def _validate_and_apply(self, words: tuple[int, ...]) -> int:
        cmd = HoldingCommand.from_words(words)
        if cmd.cmd_seq == 0:
            return RESULT_INVALID_DATA

        # Gửi lại đúng cùng CMD_SEQ và cùng 8 thanh ghi -> trả kết quả đã lưu, không kích hoạt lặp.
        if cmd.cmd_seq == self._cached_seq:
            if words == self._cached_words:
                return self._cached_result
            return RESULT_INVALID_DATA
        if cmd.cmd_seq < self._cached_seq:
            return RESULT_INVALID_DATA

        if cmd.op not in (OP_UPDATE_LED, OP_OPEN_GATE):
            return RESULT_INVALID_DATA
        if not 0 <= cmd.led_mode <= LED_WAIT_SLOT:
            return RESULT_INVALID_DATA
        if cmd.available_count != UNKNOWN_AVAILABLE_COUNT and not 0 <= cmd.available_count <= 6:
            return RESULT_INVALID_DATA
        if cmd.led_mode == LED_GUIDE_SLOT:
            if self.unit_id != UNIT_ENTRANCE or cmd.slot_id not in SLOTS:
                return RESULT_INVALID_DATA
        elif cmd.slot_id != 0:
            return RESULT_INVALID_DATA

        if self.gate_state in (GATE_FAULT, GATE_UNKNOWN):
            return RESULT_DEVICE_OR_SLOT_ERROR

        if cmd.op == OP_OPEN_GATE:
            if cmd.visit_id == 0:
                return RESULT_INVALID_DATA
            if self.unit_id == UNIT_ENTRANCE and cmd.led_mode != LED_GUIDE_SLOT:
                return RESULT_INVALID_DATA
            if self.unit_id == UNIT_EXIT and cmd.led_mode != LED_EXIT_INVITE:
                return RESULT_INVALID_DATA
            # Chống mở lặp theo VISIT_ID kể cả khi có lệnh LED xen giữa, hoặc khi cổng đang bận.
            if (
                self.active_visit != 0
                or self.gate_state != GATE_CLOSED
                or cmd.visit_id == self._last_opened_visit
                or cmd.visit_id == self.last_passed_visit
            ):
                return RESULT_BUSY_OR_WRONG_VISIT
            if self.unit_id == UNIT_ENTRANCE and self.local_slot_sensors:
                slot_mask = SLOTS[cmd.slot_id].mask
                if not (self.valid_mask & slot_mask) or (self.occupied_mask & slot_mask):
                    return RESULT_DEVICE_OR_SLOT_ERROR

            self.active_visit = cmd.visit_id
            self._last_opened_visit = cmd.visit_id
            self._active_led_mode = cmd.led_mode
            self._active_slot_id = cmd.slot_id
            self._available_count = cmd.available_count
            if cmd.available_count == 0 and self.unit_id == UNIT_ENTRANCE:
                if self.valid_mask == ALL_SLOTS_MASK and self.occupied_mask == ALL_SLOTS_MASK:
                    self._idle_led_mode = LED_LOT_FULL
                else:
                    self._idle_led_mode = LED_WAIT_SLOT
            elif self.unit_id == UNIT_ENTRANCE and cmd.available_count != UNKNOWN_AVAILABLE_COUNT:
                self._idle_led_mode = LED_AVAILABLE
            self._reached_past_sensor = False
            self.gate_state = GATE_OPENING
            self.gate_inputs &= ~(IN_CLOSED_LIMIT | IN_OPEN_LIMIT)
            return RESULT_ACCEPTED

        # OP == OP_UPDATE_LED
        if self.active_visit != 0:
            # Khi đang xử lý một lượt, chỉ nhận cập nhật cho đúng VISIT_ID và khi xe còn ở trước cổng.
            if cmd.visit_id != self.active_visit:
                return RESULT_BUSY_OR_WRONG_VISIT
            still_in_front = bool(self.gate_inputs & IN_FRONT_SENSOR) and not bool(
                self.gate_inputs & (IN_BARRIER_ZONE | IN_PAST_SENSOR)
            )
            if not still_in_front or self._reached_past_sensor or self.gate_state == GATE_CLOSING:
                return RESULT_BUSY_OR_WRONG_VISIT
            if cmd.led_mode == LED_GUIDE_SLOT and self.local_slot_sensors:
                slot_mask = SLOTS[cmd.slot_id].mask
                if not (self.valid_mask & slot_mask) or (self.occupied_mask & slot_mask):
                    return RESULT_DEVICE_OR_SLOT_ERROR
            self._active_led_mode = cmd.led_mode
            self._active_slot_id = cmd.slot_id
            self._available_count = cmd.available_count
            return RESULT_ACCEPTED

        # Cổng đang rảnh: nhận thông báo nền (VISIT_ID = 0) hoặc thông báo đọc biển/kiểm tra trước mở.
        if cmd.led_mode == LED_GUIDE_SLOT and self.local_slot_sensors:
            slot_mask = SLOTS[cmd.slot_id].mask
            if not (self.valid_mask & slot_mask) or (self.occupied_mask & slot_mask):
                return RESULT_DEVICE_OR_SLOT_ERROR
        self._idle_led_mode = cmd.led_mode
        self._available_count = cmd.available_count
        return RESULT_ACCEPTED

    def handle_frame(self, frame: bytes, now: float | None = None) -> bytes:
        """Xử lý khung Modbus RTU thô và trả về khung phản hồi nhị phân (hoặc rỗng nếu im lặng)."""
        if not self.online or len(frame) < 4 or frame[0] != self.unit_id:
            return b""
        if not verify_frame_crc(frame):
            return b""

        ts = time.monotonic() if now is None else now
        self._last_bus_at = ts
        fc = frame[1]

        if fc == FC_READ_HOLDING:
            if len(frame) != 8:
                return self._exception(fc, EXC_ILLEGAL_VALUE)
            start, count = struct.unpack(">HH", frame[2:6])
            if count < 1 or count > 125:
                return self._exception(fc, EXC_ILLEGAL_VALUE)
            if start + count > HOLDING_COUNT:
                return self._exception(fc, EXC_ILLEGAL_ADDRESS)
            words = self._holding[start:start + count]
            body = struct.pack(">BBB", self.unit_id, fc, count * 2) + b"".join(
                struct.pack(">H", w) for w in words
            )
            return append_crc(body)

        if fc == FC_READ_INPUT:
            if len(frame) != 8:
                return self._exception(fc, EXC_ILLEGAL_VALUE)
            start, count = struct.unpack(">HH", frame[2:6])
            if count < 1 or count > 125:
                return self._exception(fc, EXC_ILLEGAL_VALUE)
            if start + count > INPUT_COUNT:
                return self._exception(fc, EXC_ILLEGAL_ADDRESS)
            snap_words = self.snapshot(ts).to_words()[start:start + count]
            body = struct.pack(">BBB", self.unit_id, fc, count * 2) + b"".join(
                struct.pack(">H", w) for w in snap_words
            )
            return append_crc(body)

        if fc == FC_WRITE_MULTIPLE:
            if len(frame) < 9:
                return self._exception(fc, EXC_ILLEGAL_VALUE)
            start, count, byte_count = struct.unpack(">HHB", frame[2:7])
            if byte_count != count * 2 or len(frame) != 7 + byte_count + 2:
                return self._exception(fc, EXC_ILLEGAL_VALUE)
            # Chỉ cho phép ghi nguyên khối 8 thanh ghi bắt đầu từ offset 0 để tránh kích hoạt lẻ.
            if start != 0 or count != HOLDING_COUNT:
                return self._exception(fc, EXC_ILLEGAL_ADDRESS)
            words = struct.unpack(f">{HOLDING_COUNT}H", frame[7:-2])
            seq = unpack_u32_words(words[0], words[1])
            res = self._validate_and_apply(words)
            if seq > self._cached_seq:
                self._holding = words
                self.ack_seq = seq
                self.result = res
                self._cached_seq = seq
                self._cached_words = words
                self._cached_result = res
            elif seq == self._cached_seq:
                self.ack_seq = seq
                self.result = res
            else:
                self.result = res
            return append_crc(struct.pack(">BBHH", self.unit_id, fc, start, count))

        return self._exception(fc, EXC_ILLEGAL_FUNCTION)

    def _exception(self, function_code: int, exception_code: int) -> bytes:
        return append_crc(struct.pack(">BBB", self.unit_id, function_code | 0x80, exception_code))


class SimulatedRs485Bus:
    """Đường bus RS-485 ảo nối Pi với hai thiết bị ESP32 (01 và 02) để chạy thử và kiểm thử."""

    def __init__(self, units: list[SimulatedEsp32Unit] | None = None):
        if units is None:
            units = [SimulatedEsp32Unit(UNIT_ENTRANCE), SimulatedEsp32Unit(UNIT_EXIT)]
        self.units: dict[int, SimulatedEsp32Unit] = {u.unit_id: u for u in units}
        self.frame_log: list[tuple[str, bytes]] = []

    def transceive(self, request: bytes, expected_len: int) -> bytes:
        del expected_len
        self.frame_log.append(("TX", request))
        if not request:
            return b""
        unit = self.units.get(request[0])
        if unit is None:
            return b""
        response = unit.handle_frame(request)
        if response:
            self.frame_log.append(("RX", response))
        return response

    def close(self) -> None:
        return None
