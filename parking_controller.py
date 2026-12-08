"""Bộ điều phối ô đỗ, thẻ RFID, lưu trữ SQLite và đối soát Modbus RTU trên Raspberry Pi 3B."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import sqlite3
import time

from modbus_rtu import (
    ALL_SLOTS_MASK,
    GATE_CLOSED,
    GATE_FAULT,
    GATE_UNKNOWN,
    HoldingCommand,
    IN_BARRIER_ZONE,
    IN_FRONT_SENSOR,
    IN_PAST_SENSOR,
    InputSnapshot,
    LED_AVAILABLE,
    LED_EXIT_INVITE,
    LED_GUIDE_SLOT,
    LED_LOT_FULL,
    LED_READING_PLATE,
    LED_WAIT_CHECK,
    LED_WAIT_SLOT,
    ModbusError,
    ModbusRtuClient,
    OP_OPEN_GATE,
    OP_UPDATE_LED,
    RESULT_ACCEPTED,
    RESULT_DEVICE_OR_SLOT_ERROR,
    SLOTS,
    UNIT_ENTRANCE,
    UNIT_EXIT,
    UNKNOWN_AVAILABLE_COUNT,
    choose_best_slot,
    compute_available_mask,
    normalize_rfid_uid,
)


VISIT_RESERVED = "RESERVED"
VISIT_OPENING = "OPENING"
VISIT_PASSED_GATE = "PASSED_GATE"
VISIT_PARKED = "PARKED"
VISIT_EXIT_OPENING = "EXIT_OPENING"
VISIT_EXITED = "EXITED"
VISIT_CANCELLED = "CANCELLED"
VISIT_CHECK_REQUIRED = "CHECK_REQUIRED"


@dataclass(frozen=True)
class VisitRecord:
    visit_id: int
    direction: str
    plate: str
    slot_id: int
    reserved: bool
    state: str
    created_at: float
    entry_time: float | None
    parked_at: float | None
    exit_time: float | None
    note: str
    rfid_uid: str = ""


@dataclass(frozen=True)
class DispatchOutcome:
    accepted: bool
    visit_id: int
    slot_id: int
    led_mode: int
    message: str


@dataclass(frozen=True)
class SlotStateRecord:
    slot_id: int
    occupied: bool
    valid: bool
    active_visit_id: int | None
    anomaly: bool
    updated_at: float


class ParkingStore:
    """Lưu trạng thái lượt xe, giữ chỗ và hàng đợi lệnh theo giao dịch SQLite."""

    def __init__(self, db_path: str | Path = "bai_do_xe.sqlite3"):
        self.db_path = str(db_path)
        self._conn = sqlite3.connect(self.db_path, isolation_level=None, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            PRAGMA journal_mode = WAL;
            PRAGMA foreign_keys = ON;

            CREATE TABLE IF NOT EXISTS visits (
                visit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                direction TEXT NOT NULL CHECK (direction IN ('IN', 'OUT')),
                plate TEXT NOT NULL,
                rfid_uid TEXT NOT NULL DEFAULT '',
                slot_id INTEGER NOT NULL DEFAULT 0,
                reserved INTEGER NOT NULL DEFAULT 0,
                state TEXT NOT NULL,
                created_at REAL NOT NULL,
                entry_time REAL,
                parked_at REAL,
                exit_time REAL,
                note TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS slots (
                slot_id INTEGER PRIMARY KEY,
                occupied INTEGER NOT NULL DEFAULT 0,
                valid INTEGER NOT NULL DEFAULT 0,
                active_visit_id INTEGER,
                anomaly INTEGER NOT NULL DEFAULT 0,
                updated_at REAL NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS devices (
                unit_id INTEGER PRIMARY KEY,
                next_cmd_seq INTEGER NOT NULL DEFAULT 1,
                pending_words TEXT,
                pending_sent_at REAL,
                pending_retries INTEGER NOT NULL DEFAULT 0,
                last_recorded_pass INTEGER NOT NULL DEFAULT 0,
                last_rfid_seq INTEGER NOT NULL DEFAULT 0,
                needs_check INTEGER NOT NULL DEFAULT 0,
                check_reason TEXT NOT NULL DEFAULT ''
            );
            """
        )
        visit_cols = {r["name"] for r in self._conn.execute("PRAGMA table_info(visits)").fetchall()}
        if "rfid_uid" not in visit_cols:
            self._conn.execute("ALTER TABLE visits ADD COLUMN rfid_uid TEXT NOT NULL DEFAULT ''")
        dev_cols = {r["name"] for r in self._conn.execute("PRAGMA table_info(devices)").fetchall()}
        if "last_rfid_seq" not in dev_cols:
            self._conn.execute("ALTER TABLE devices ADD COLUMN last_rfid_seq INTEGER NOT NULL DEFAULT 0")
        with self.transaction():
            for slot_id in SLOTS:
                self._conn.execute(
                    "INSERT OR IGNORE INTO slots (slot_id) VALUES (?)",
                    (slot_id,),
                )
            for unit_id in (UNIT_ENTRANCE, UNIT_EXIT):
                self._conn.execute(
                    "INSERT OR IGNORE INTO devices (unit_id) VALUES (?)",
                    (unit_id,),
                )

    class _TxContext:
        def __init__(self, conn: sqlite3.Connection):
            self._conn = conn
            self._nested = False

        def __enter__(self) -> sqlite3.Connection:
            self._nested = self._conn.in_transaction
            if not self._nested:
                self._conn.execute("BEGIN IMMEDIATE")
            return self._conn

        def __exit__(self, exc_type, exc, tb) -> bool:
            if not self._nested:
                if exc_type is None:
                    self._conn.execute("COMMIT")
                else:
                    self._conn.execute("ROLLBACK")
            return False

    def transaction(self) -> _TxContext:
        return self._TxContext(self._conn)

    def close(self) -> None:
        self._conn.close()

    @staticmethod
    def _row_to_visit(row: sqlite3.Row) -> VisitRecord:
        keys = row.keys()
        return VisitRecord(
            visit_id=int(row["visit_id"]),
            direction=str(row["direction"]),
            plate=str(row["plate"]),
            slot_id=int(row["slot_id"]),
            reserved=bool(row["reserved"]),
            state=str(row["state"]),
            created_at=float(row["created_at"]),
            entry_time=float(row["entry_time"]) if row["entry_time"] is not None else None,
            parked_at=float(row["parked_at"]) if row["parked_at"] is not None else None,
            exit_time=float(row["exit_time"]) if row["exit_time"] is not None else None,
            note=str(row["note"]),
            rfid_uid=str(row["rfid_uid"]) if "rfid_uid" in keys else "",
        )

    def get_visit(self, visit_id: int) -> VisitRecord | None:
        row = self._conn.execute("SELECT * FROM visits WHERE visit_id = ?", (visit_id,)).fetchone()
        return self._row_to_visit(row) if row else None

    def list_visits(self, limit: int = 50) -> list[VisitRecord]:
        rows = self._conn.execute(
            "SELECT * FROM visits ORDER BY visit_id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [self._row_to_visit(r) for r in rows]

    def get_reserved_mask(self) -> int:
        rows = self._conn.execute(
            "SELECT slot_id FROM visits WHERE reserved = 1 AND slot_id BETWEEN 1 AND 6"
        ).fetchall()
        mask = 0
        for row in rows:
            mask |= SLOTS[int(row["slot_id"])].mask
        return mask

    def list_slot_states(self) -> dict[int, SlotStateRecord]:
        rows = self._conn.execute("SELECT * FROM slots ORDER BY slot_id ASC").fetchall()
        result: dict[int, SlotStateRecord] = {}
        for row in rows:
            sid = int(row["slot_id"])
            result[sid] = SlotStateRecord(
                slot_id=sid,
                occupied=bool(row["occupied"]),
                valid=bool(row["valid"]),
                active_visit_id=int(row["active_visit_id"]) if row["active_visit_id"] is not None else None,
                anomaly=bool(row["anomaly"]),
                updated_at=float(row["updated_at"]),
            )
        return result

    def get_reserved_visits_by_slot(self) -> dict[int, VisitRecord]:
        rows = self._conn.execute(
            "SELECT * FROM visits WHERE reserved = 1 AND slot_id BETWEEN 1 AND 6 ORDER BY visit_id ASC"
        ).fetchall()
        return {int(r["slot_id"]): self._row_to_visit(r) for r in rows}

    def get_parked_mask(self) -> int:
        rows = self._conn.execute(
            "SELECT slot_id FROM visits WHERE direction = 'IN' AND state = ? AND slot_id BETWEEN 1 AND 6",
            (VISIT_PARKED,),
        ).fetchall()
        mask = 0
        for row in rows:
            mask |= SLOTS[int(row["slot_id"])].mask
        return mask

    def find_active_in_visit_by_rfid(self, rfid_uid: str) -> VisitRecord | None:
        cleaned = normalize_rfid_uid(rfid_uid)
        if not cleaned:
            return None
        row = self._conn.execute(
            "SELECT * FROM visits WHERE direction = 'IN' AND rfid_uid = ? AND exit_time IS NULL "
            "AND state IN (?, ?, ?, ?, ?) ORDER BY visit_id DESC LIMIT 1",
            (cleaned, VISIT_RESERVED, VISIT_OPENING, VISIT_PASSED_GATE, VISIT_PARKED, VISIT_CHECK_REQUIRED),
        ).fetchone()
        return self._row_to_visit(row) if row else None

    def get_device_row(self, unit_id: int) -> sqlite3.Row:
        row = self._conn.execute("SELECT * FROM devices WHERE unit_id = ?", (unit_id,)).fetchone()
        if row is None:
            raise KeyError(f"Không tìm thấy thiết bị {unit_id}")
        return row

    def get_pending_command(self, unit_id: int) -> tuple[HoldingCommand, float | None, int] | None:
        row = self.get_device_row(unit_id)
        if not row["pending_words"]:
            return None
        words = json.loads(str(row["pending_words"]))
        sent_at = float(row["pending_sent_at"]) if row["pending_sent_at"] is not None else None
        return HoldingCommand.from_words(words), sent_at, int(row["pending_retries"])

    def set_next_visit_id_floor(self, next_visit_id: int) -> None:
        """Đặt giá trị khởi đầu của AUTOINCREMENT (hữu ích khi chạy kịch bản mẫu/đối chiếu)."""
        if next_visit_id <= 1:
            return
        with self.transaction() as conn:
            row = conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'visits'").fetchone()
            target = next_visit_id - 1
            if row is None:
                conn.execute("INSERT INTO sqlite_sequence (name, seq) VALUES ('visits', ?)", (target,))
            elif int(row["seq"]) < target:
                conn.execute("UPDATE sqlite_sequence SET seq = ? WHERE name = 'visits'", (target,))

    def set_next_cmd_seq_floor(self, unit_id: int, next_cmd_seq: int) -> None:
        with self.transaction() as conn:
            conn.execute(
                "UPDATE devices SET next_cmd_seq = MAX(next_cmd_seq, ?) WHERE unit_id = ?",
                (max(1, next_cmd_seq), unit_id),
            )


class ParkingController:
    """Điều phối cấp ô, mở cổng, cập nhật LED, thử lại lệnh và đối soát cảm biến."""

    def __init__(
        self,
        client: ModbusRtuClient,
        store: ParkingStore,
        *,
        cmd_timeout_s: float = 0.6,
        max_cmd_retries: int = 3,
        parking_timeout_s: float = 45.0,
        sensor_stale_s: float = 2.0,
        slot_mode: str = "esp32",
        auth_mode: str = "either",
        rfid_pair_window_s: float = 15.0,
        time_fn=time.monotonic,
        wall_time_fn=time.time,
    ):
        if slot_mode not in ("esp32", "software"):
            raise ValueError(f"slot_mode không hợp lệ: {slot_mode}")
        if auth_mode not in ("either", "combined"):
            raise ValueError(f"auth_mode không hợp lệ: {auth_mode}")
        self.client = client
        self.store = store
        self.cmd_timeout_s = cmd_timeout_s
        self.max_cmd_retries = max_cmd_retries
        self.parking_timeout_s = parking_timeout_s
        self.sensor_stale_s = sensor_stale_s
        self.slot_mode = slot_mode
        self.auth_mode = auth_mode
        self.rfid_pair_window_s = rfid_pair_window_s
        self._now = time_fn
        self._wall_now = wall_time_fn

        self.snapshots: dict[int, InputSnapshot] = {}
        self.last_poll_ok_at: dict[int, float] = {}
        self.reading_plate_entrance = False
        self.events: list[str] = []

        # Khe chờ sẵn cho giai đoạn 3 (camera soi bãi 6 ô đỗ) và ghép cặp (Thẻ RFID + Biển số).
        self._vision_masks: tuple[int, int] | None = None
        self.pending_rfid: dict[int, tuple[str, float]] = {}
        self.pending_plate: dict[int, tuple[str, float]] = {}

        # Trạng thái nền gửi lần gần nhất để tránh phát FC16 dư thừa mỗi chu kỳ quét.
        self._last_idle_signature: dict[int, tuple[int, int]] = {}

    def set_vision_slot_masks(self, occupied_mask: int, valid_mask: int = ALL_SLOTS_MASK) -> None:
        """Cập nhật mặt nạ 6 ô đỗ từ camera soi bãi (giai đoạn 3)."""
        self._vision_masks = (valid_mask & ALL_SLOTS_MASK, occupied_mask & ALL_SLOTS_MASK)
        self._last_idle_signature.pop(UNIT_ENTRANCE, None)

    def _effective_slot_masks(self, snap: InputSnapshot) -> tuple[int, int]:
        if self._vision_masks is not None:
            return self._vision_masks
        if self.slot_mode == "software":
            return ALL_SLOTS_MASK, self.store.get_parked_mask()
        return snap.valid_mask & ALL_SLOTS_MASK, snap.occupied_mask & ALL_SLOTS_MASK

    def _log(self, message: str) -> None:
        self.events.append(message)
        if len(self.events) > 200:
            del self.events[: len(self.events) - 200]

    def unit_is_fresh(self, unit_id: int, now: float | None = None) -> bool:
        ts = self._now() if now is None else now
        last_ok = self.last_poll_ok_at.get(unit_id)
        return last_ok is not None and (ts - last_ok) <= self.sensor_stale_s

    def current_masks(self, now: float | None = None) -> tuple[int, int, int, int, int]:
        """Trả (valid_mask, occupied_mask, reserved_mask, available_mask, available_count)."""
        ts = self._now() if now is None else now
        reserved_mask = self.store.get_reserved_mask()
        snap = self.snapshots.get(UNIT_ENTRANCE)
        if snap is None or not self.unit_is_fresh(UNIT_ENTRANCE, ts):
            return 0, 0, reserved_mask, 0, UNKNOWN_AVAILABLE_COUNT
        valid_mask, occupied_mask = self._effective_slot_masks(snap)
        available_mask = compute_available_mask(valid_mask, occupied_mask, reserved_mask)
        if valid_mask == 0:
            return 0, occupied_mask, reserved_mask, 0, UNKNOWN_AVAILABLE_COUNT
        return valid_mask, occupied_mask, reserved_mask, available_mask, available_mask.bit_count()

    def select_idle_entrance_led(self, now: float | None = None) -> tuple[int, int]:
        """Chọn (LED_MODE, AVAILABLE_COUNT) cho cổng vào khi cổng đang rảnh."""
        ts = self._now() if now is None else now
        dev = self.store.get_device_row(UNIT_ENTRANCE)
        valid_mask, occupied_mask, _, available_mask, available_count = self.current_masks(ts)
        if int(dev["needs_check"]) or available_count == UNKNOWN_AVAILABLE_COUNT:
            return LED_WAIT_CHECK, available_count
        if available_mask != 0:
            if self.reading_plate_entrance:
                return LED_READING_PLATE, available_count
            return LED_AVAILABLE, available_count
        if valid_mask == ALL_SLOTS_MASK and occupied_mask == ALL_SLOTS_MASK:
            return LED_LOT_FULL, 0
        free_valid_mask = valid_mask & ~occupied_mask & ALL_SLOTS_MASK
        if free_valid_mask != 0:
            # Mọi ô trống hợp lệ đều đã được giữ cho các xe vừa cấp trước đó.
            return LED_WAIT_SLOT, 0
        return LED_WAIT_CHECK, 0

    def reconcile_startup(self) -> dict[int, bool]:
        """Đối chiếu số lệnh, mã lượt và trạng thái vật lý với cả hai ESP32 sau khi khởi động."""
        status: dict[int, bool] = {}
        now = self._now()
        wall_now = self._wall_now()

        for unit_id in (UNIT_ENTRANCE, UNIT_EXIT):
            try:
                holding = self.client.read_holding_command(unit_id)
                snap = self.client.read_snapshot(unit_id)
            except ModbusError as exc:
                self._mark_device_check(unit_id, f"Không đọc được thiết bị {unit_id:02d} lúc khởi động: {exc}")
                status[unit_id] = False
                continue

            self.snapshots[unit_id] = snap
            self.last_poll_ok_at[unit_id] = now

            reconcile_errors: list[str] = []
            with self.store.transaction() as conn:
                dev = conn.execute("SELECT * FROM devices WHERE unit_id = ?", (unit_id,)).fetchone()
                floor_seq = max(int(dev["next_cmd_seq"]), holding.cmd_seq + 1, snap.ack_seq + 1)
                conn.execute(
                    "UPDATE devices SET next_cmd_seq = ?, last_rfid_seq = ? WHERE unit_id = ?",
                    (floor_seq, snap.rfid_seq, unit_id),
                )

                last_rec = int(dev["last_recorded_pass"])
                if snap.last_passed_visit != 0 and snap.last_passed_visit != last_rec:
                    visit = conn.execute(
                        "SELECT * FROM visits WHERE visit_id = ?",
                        (snap.last_passed_visit,),
                    ).fetchone()
                    if visit is None:
                        reconcile_errors.append(
                            f"LAST_PASSED_VISIT={snap.last_passed_visit} trên thiết bị {unit_id:02d} chưa có trong CSDL"
                        )
                    else:
                        self._apply_passed_visit_in_tx(conn, unit_id, snap.last_passed_visit, wall_now)

                if snap.active_visit != 0:
                    visit = conn.execute(
                        "SELECT * FROM visits WHERE visit_id = ?",
                        (snap.active_visit,),
                    ).fetchone()
                    expected_dir = "IN" if unit_id == UNIT_ENTRANCE else "OUT"
                    if visit is None or str(visit["direction"]) != expected_dir:
                        reconcile_errors.append(
                            f"ACTIVE_VISIT={snap.active_visit} trên thiết bị {unit_id:02d} không khớp lượt đang lưu"
                        )

                if snap.gate_state in (GATE_UNKNOWN, GATE_FAULT):
                    reconcile_errors.append(
                        f"Trạng thái cổng {unit_id:02d} chưa sẵn sàng (GATE_STATE={snap.gate_state})"
                    )

                if unit_id == UNIT_ENTRANCE and self.slot_mode != "software" and self._vision_masks is None:
                    parked_rows = conn.execute(
                        "SELECT visit_id, slot_id FROM visits WHERE state = ?",
                        (VISIT_PARKED,),
                    ).fetchall()
                    for prow in parked_rows:
                        s_mask = SLOTS[int(prow["slot_id"])].mask
                        if not (snap.valid_mask & s_mask):
                            reconcile_errors.append(
                                f"Ô {SLOTS[int(prow['slot_id'])].name} của lượt {prow['visit_id']} mất dữ liệu cảm biến"
                            )

                if reconcile_errors:
                    reason = "; ".join(reconcile_errors)
                    conn.execute(
                        "UPDATE devices SET needs_check = 1, check_reason = ? WHERE unit_id = ?",
                        (reason, unit_id),
                    )
                    self._log(f"[Đối soát {unit_id:02d}] CHỜ KIỂM TRA: {reason}")
                    status[unit_id] = False
                else:
                    conn.execute(
                        "UPDATE devices SET needs_check = 0, check_reason = '' WHERE unit_id = ?",
                        (unit_id,),
                    )
                    status[unit_id] = True

            if not status[unit_id] and snap.active_visit == 0:
                self._queue_and_send_led(unit_id, 0, LED_WAIT_CHECK, 0)
            elif status[unit_id] and unit_id == UNIT_ENTRANCE:
                self._reconcile_slots(snap, now, wall_now)
                self._sync_idle_led_if_needed(UNIT_ENTRANCE, now)

        return status

    def clear_device_check(self, unit_id: int) -> None:
        """Xóa cờ chờ kiểm tra trên thiết bị sau khi người vận hành đã kiểm tra thực địa."""
        snap = self.snapshots.get(unit_id)
        with self.store.transaction() as conn:
            if snap is not None and snap.last_passed_visit != 0:
                conn.execute(
                    "UPDATE devices SET needs_check = 0, check_reason = '', last_recorded_pass = ? "
                    "WHERE unit_id = ?",
                    (snap.last_passed_visit, unit_id),
                )
            else:
                conn.execute(
                    "UPDATE devices SET needs_check = 0, check_reason = '' WHERE unit_id = ?",
                    (unit_id,),
                )
        self._last_idle_signature.pop(unit_id, None)
        self._log(f"Đã xóa trạng thái chờ kiểm tra cho thiết bị {unit_id:02d}.")

    def resolve_visit_check(self, visit_id: int, *, parked_slot_id: int = 0, cancel: bool = False) -> None:
        """Người vận hành xác nhận vị trí đỗ thật hoặc giải phóng lượt bị đánh dấu kiểm tra."""
        wall_now = self._wall_now()
        with self.store.transaction() as conn:
            row = conn.execute("SELECT * FROM visits WHERE visit_id = ?", (visit_id,)).fetchone()
            if row is None:
                raise KeyError(f"Không tìm thấy lượt {visit_id}")
            if cancel:
                conn.execute(
                    "UPDATE visits SET state = ?, reserved = 0, note = note || ' [Đã hủy sau kiểm tra]' "
                    "WHERE visit_id = ?",
                    (VISIT_CANCELLED, visit_id),
                )
            elif parked_slot_id in SLOTS:
                conn.execute(
                    "UPDATE visits SET slot_id = ?, state = ?, reserved = 0, parked_at = COALESCE(parked_at, ?), "
                    "note = note || ' [Đã xác nhận ô sau kiểm tra]' WHERE visit_id = ?",
                    (parked_slot_id, VISIT_PARKED, wall_now, visit_id),
                )
                conn.execute(
                    "UPDATE slots SET occupied = 1, active_visit_id = ?, anomaly = 0, updated_at = ? "
                    "WHERE slot_id = ?",
                    (visit_id, wall_now, parked_slot_id),
                )
            else:
                conn.execute(
                    "UPDATE visits SET reserved = 0, note = note || ' [Đã trả ô giữ]' WHERE visit_id = ?",
                    (visit_id,),
                )
        self._last_idle_signature.pop(UNIT_ENTRANCE, None)

    def _mark_device_check(self, unit_id: int, reason: str) -> None:
        with self.store.transaction() as conn:
            conn.execute(
                "UPDATE devices SET needs_check = 1, check_reason = ? WHERE unit_id = ?",
                (reason, unit_id),
            )
        self._log(f"[Thiết bị {unit_id:02d}] {reason}")

    def _allocate_command_in_tx(
        self,
        conn: sqlite3.Connection,
        unit_id: int,
        *,
        visit_id: int,
        op: int,
        led_mode: int,
        slot_id: int,
        available_count: int,
    ) -> HoldingCommand:
        dev = conn.execute("SELECT next_cmd_seq, pending_words FROM devices WHERE unit_id = ?", (unit_id,)).fetchone()
        if dev["pending_words"]:
            raise RuntimeError(f"Thiết bị {unit_id:02d} đang còn lệnh chờ phản hồi, chưa thể xếp lệnh mới")
        seq = int(dev["next_cmd_seq"])
        cmd = HoldingCommand(
            cmd_seq=seq,
            visit_id=visit_id,
            op=op,
            led_mode=led_mode,
            slot_id=slot_id,
            available_count=available_count,
        )
        conn.execute(
            "UPDATE devices SET next_cmd_seq = ?, pending_words = ?, pending_sent_at = NULL, pending_retries = 0 "
            "WHERE unit_id = ?",
            (seq + 1, json.dumps(list(cmd.to_words())), unit_id),
        )
        return cmd

    def _transmit_pending(self, unit_id: int, now: float | None = None) -> bool:
        pending = self.store.get_pending_command(unit_id)
        if pending is None:
            return True
        cmd, _, retries = pending
        ts = self._now() if now is None else now
        try:
            self.client.write_command(unit_id, cmd)
            with self.store.transaction() as conn:
                conn.execute(
                    "UPDATE devices SET pending_sent_at = ?, pending_retries = ? WHERE unit_id = ?",
                    (ts, retries, unit_id),
                )
            return True
        except ModbusError as exc:
            with self.store.transaction() as conn:
                conn.execute(
                    "UPDATE devices SET pending_sent_at = ?, pending_retries = ? WHERE unit_id = ?",
                    (ts, retries + 1, unit_id),
                )
            self._log(f"[FC16 {unit_id:02d}] Lỗi gửi seq={cmd.cmd_seq}: {exc}")
            return False

    def _queue_and_send_led(self, unit_id: int, visit_id: int, led_mode: int, slot_id: int) -> bool:
        if self.store.get_pending_command(unit_id) is not None:
            return False
        _, _, _, _, avail_count = self.current_masks()
        if unit_id == UNIT_EXIT:
            avail_count = 0
        with self.store.transaction() as conn:
            self._allocate_command_in_tx(
                conn,
                unit_id,
                visit_id=visit_id,
                op=OP_UPDATE_LED,
                led_mode=led_mode,
                slot_id=slot_id,
                available_count=avail_count,
            )
        return self._transmit_pending(unit_id)

    def _apply_passed_visit_in_tx(
        self,
        conn: sqlite3.Connection,
        unit_id: int,
        passed_visit_id: int,
        wall_now: float,
    ) -> None:
        conn.execute(
            "UPDATE devices SET last_recorded_pass = ? WHERE unit_id = ?",
            (passed_visit_id, unit_id),
        )
        visit = conn.execute("SELECT * FROM visits WHERE visit_id = ?", (passed_visit_id,)).fetchone()
        if visit is None:
            return
        if unit_id == UNIT_ENTRANCE and str(visit["direction"]) == "IN":
            sid = int(visit["slot_id"])
            if self.slot_mode == "software" and self._vision_masks is None and sid in SLOTS:
                # Chưa lắp cảm biến tại 6 ô: xe qua cổng vào được tính vào đỗ ở ô đã cấp.
                conn.execute(
                    "UPDATE visits SET entry_time = COALESCE(entry_time, ?), parked_at = COALESCE(parked_at, ?), "
                    "reserved = 0, state = ? WHERE visit_id = ?",
                    (wall_now, wall_now, VISIT_PARKED, passed_visit_id),
                )
                conn.execute(
                    "UPDATE slots SET occupied = 1, valid = 1, active_visit_id = ?, anomaly = 0, updated_at = ? "
                    "WHERE slot_id = ?",
                    (passed_visit_id, wall_now, sid),
                )
                self._log(
                    f"Xe {visit['plate']} (lượt {passed_visit_id}) đã qua cổng vào -> ghi nhận đỗ tại {SLOTS[sid].name}."
                )
            else:
                # Ghi giờ vào và duy trì việc giữ ô (reserved = 1) trong lúc xe đang đi tới ô đỗ.
                next_state = str(visit["state"])
                if next_state in (VISIT_RESERVED, VISIT_OPENING):
                    next_state = VISIT_PASSED_GATE
                conn.execute(
                    "UPDATE visits SET entry_time = COALESCE(entry_time, ?), state = ? WHERE visit_id = ?",
                    (wall_now, next_state, passed_visit_id),
                )
                self._log(
                    f"Xe {visit['plate']} (lượt {passed_visit_id}) đã qua cổng vào -> đi tới "
                    f"{SLOTS[sid].name if sid in SLOTS else 'chưa gán'}."
                )
        elif unit_id == UNIT_EXIT and str(visit["direction"]) == "OUT":
            conn.execute(
                "UPDATE visits SET exit_time = COALESCE(exit_time, ?), state = ? WHERE visit_id = ?",
                (wall_now, VISIT_EXITED, passed_visit_id),
            )
            # Ưu tiên khớp theo thẻ RFID nếu có, sau đó khớp theo biển số.
            v_rfid = str(visit["rfid_uid"]) if "rfid_uid" in visit.keys() else ""
            in_visit = None
            if v_rfid:
                in_visit = conn.execute(
                    "SELECT visit_id, slot_id, reserved FROM visits "
                    "WHERE direction = 'IN' AND rfid_uid = ? AND exit_time IS NULL "
                    "AND state IN (?, ?, ?) ORDER BY visit_id DESC LIMIT 1",
                    (v_rfid, VISIT_PARKED, VISIT_PASSED_GATE, VISIT_CHECK_REQUIRED),
                ).fetchone()
            if in_visit is None:
                in_visit = conn.execute(
                    "SELECT visit_id, slot_id, reserved FROM visits "
                    "WHERE direction = 'IN' AND plate = ? AND exit_time IS NULL "
                    "AND state IN (?, ?, ?) ORDER BY visit_id DESC LIMIT 1",
                    (str(visit["plate"]), VISIT_PARKED, VISIT_PASSED_GATE, VISIT_CHECK_REQUIRED),
                ).fetchone()
            if in_visit is not None:
                conn.execute(
                    "UPDATE visits SET exit_time = ?, state = ?, reserved = 0 WHERE visit_id = ?",
                    (wall_now, VISIT_EXITED, int(in_visit["visit_id"])),
                )
                in_sid = int(in_visit["slot_id"])
                if self.slot_mode == "software" and self._vision_masks is None and in_sid in SLOTS:
                    conn.execute(
                        "UPDATE slots SET occupied = 0, valid = 1, active_visit_id = NULL, anomaly = 0, updated_at = ? "
                        "WHERE slot_id = ?",
                        (wall_now, in_sid),
                    )
            self._log(f"Xe {visit['plate']} (lượt ra {passed_visit_id}) đã qua cổng ra.")

    def poll_unit(
        self,
        unit_id: int,
        *,
        sync_idle_led: bool = True,
        process_rfid: bool = True,
    ) -> InputSnapshot | None:
        """Đọc FC04 từ một ESP32, lưu sự kiện xe qua, xử lý ACK/gửi lại, RFID và đối soát cảm biến."""
        now = self._now()
        wall_now = self._wall_now()
        try:
            snap = self.client.read_snapshot(unit_id)
        except ModbusError as exc:
            self._log(f"[FC04 {unit_id:02d}] Mất liên lạc: {exc}")
            return None

        self.snapshots[unit_id] = snap
        self.last_poll_ok_at[unit_id] = now

        # 1. Lưu sự kiện LAST_PASSED_VISIT trước khi xử lý tiếp hay cấp lượt mới trên cùng cổng.
        dev = self.store.get_device_row(unit_id)
        if snap.last_passed_visit != 0 and snap.last_passed_visit != int(dev["last_recorded_pass"]):
            with self.store.transaction() as conn:
                visit = conn.execute(
                    "SELECT visit_id FROM visits WHERE visit_id = ?",
                    (snap.last_passed_visit,),
                ).fetchone()
                if visit is not None:
                    self._apply_passed_visit_in_tx(conn, unit_id, snap.last_passed_visit, wall_now)
                else:
                    conn.execute(
                        "UPDATE devices SET needs_check = 1, check_reason = ? WHERE unit_id = ?",
                        (f"Phát hiện LAST_PASSED_VISIT={snap.last_passed_visit} lạ", unit_id),
                    )

        # 2. Kiểm tra lệnh đang chờ trên thiết bị (ACK_SEQ, ACTIVE_VISIT, LAST_PASSED_VISIT).
        self._settle_or_retry_pending(unit_id, snap, now)

        # 3. Tại cổng vào, đối soát 6 cảm biến ô đỗ, đổi đích nếu cần và kiểm tra quá hạn đỗ.
        if unit_id == UNIT_ENTRANCE:
            self._reconcile_slots(snap, now, wall_now)

        # 4. Nhận sự kiện quẹt thẻ RFID RC522 mới từ ESP32 (nếu có).
        dev_after = self.store.get_device_row(unit_id)
        new_rfid_uid = ""
        if snap.rfid_seq != 0 and snap.rfid_seq != int(dev_after["last_rfid_seq"]):
            with self.store.transaction() as conn:
                conn.execute(
                    "UPDATE devices SET last_rfid_seq = ? WHERE unit_id = ?",
                    (snap.rfid_seq, unit_id),
                )
            if snap.rfid_uid:
                new_rfid_uid = snap.rfid_uid

        if process_rfid and new_rfid_uid:
            self.handle_rfid_tap(unit_id, new_rfid_uid)
            return self.snapshots.get(unit_id, snap)

        # 5. Khi cổng rảnh và không bận lệnh, đồng bộ màn hình chờ (số chỗ / bãi đầy / chờ cấp ô).
        if sync_idle_led:
            self._sync_idle_led_if_needed(unit_id, now)
        return snap

    def poll_once(self) -> tuple[InputSnapshot | None, InputSnapshot | None]:
        """Thực hiện một chu kỳ quét cả hai ESP32 (01 rồi 02)."""
        s1 = self.poll_unit(UNIT_ENTRANCE)
        s2 = self.poll_unit(UNIT_EXIT)
        return s1, s2

    def _settle_or_retry_pending(self, unit_id: int, snap: InputSnapshot, now: float) -> None:
        pending = self.store.get_pending_command(unit_id)
        if pending is None:
            return
        cmd, sent_at, retries = pending

        if snap.ack_seq == cmd.cmd_seq:
            with self.store.transaction() as conn:
                conn.execute(
                    "UPDATE devices SET pending_words = NULL, pending_sent_at = NULL, pending_retries = 0 "
                    "WHERE unit_id = ?",
                    (unit_id,),
                )
                if cmd.op == OP_OPEN_GATE and cmd.visit_id != 0:
                    vrow = conn.execute("SELECT * FROM visits WHERE visit_id = ?", (cmd.visit_id,)).fetchone()
                    if vrow is not None:
                        if snap.result == RESULT_ACCEPTED:
                            if str(vrow["state"]) == VISIT_RESERVED:
                                conn.execute(
                                    "UPDATE visits SET state = ? WHERE visit_id = ?",
                                    (VISIT_OPENING, cmd.visit_id),
                                )
                        elif snap.active_visit != cmd.visit_id and snap.last_passed_visit != cmd.visit_id:
                            # Cổng từ chối mở: nếu lỗi ô mất hiệu lực ở cổng vào, thử chọn lại ô mới ở bước sau.
                            if unit_id == UNIT_ENTRANCE and snap.result == RESULT_DEVICE_OR_SLOT_ERROR:
                                self._log(
                                    f"Lệnh mở lượt {cmd.visit_id} bị từ chối do ô không còn hợp lệ; chuẩn bị chọn lại ô."
                                )
                            else:
                                conn.execute(
                                    "UPDATE visits SET state = ?, reserved = 0, "
                                    "note = note || ? WHERE visit_id = ?",
                                    (
                                        VISIT_CHECK_REQUIRED,
                                        f" [ESP32 từ chối lệnh mở: RESULT={snap.result}]",
                                        cmd.visit_id,
                                    ),
                                )
            if (
                unit_id == UNIT_ENTRANCE
                and cmd.op == OP_OPEN_GATE
                and snap.result == RESULT_DEVICE_OR_SLOT_ERROR
                and snap.active_visit != cmd.visit_id
            ):
                self._reassign_before_open(cmd.visit_id, snap)
            return

        # Nếu lệnh mở chưa thấy ACK khớp nhưng ACTIVE_VISIT hoặc LAST_PASSED_VISIT đã ghi nhận lượt này:
        if (
            cmd.op == OP_OPEN_GATE
            and cmd.visit_id != 0
            and (snap.active_visit == cmd.visit_id or snap.last_passed_visit == cmd.visit_id)
        ):
            with self.store.transaction() as conn:
                conn.execute(
                    "UPDATE devices SET pending_words = NULL, pending_sent_at = NULL, pending_retries = 0 "
                    "WHERE unit_id = ?",
                    (unit_id,),
                )
                vrow = conn.execute("SELECT state FROM visits WHERE visit_id = ?", (cmd.visit_id,)).fetchone()
                if vrow is not None and str(vrow["state"]) == VISIT_RESERVED:
                    conn.execute(
                        "UPDATE visits SET state = ? WHERE visit_id = ?",
                        (VISIT_OPENING, cmd.visit_id),
                    )
            return

        if sent_at is None or (now - sent_at) >= self.cmd_timeout_s:
            if retries >= self.max_cmd_retries:
                with self.store.transaction() as conn:
                    conn.execute(
                        "UPDATE devices SET pending_words = NULL, pending_sent_at = NULL, pending_retries = 0, "
                        "needs_check = 1, check_reason = ? WHERE unit_id = ?",
                        (f"Quá số lần gửi lại lệnh seq={cmd.cmd_seq}", unit_id),
                    )
                    if cmd.op == OP_OPEN_GATE and cmd.visit_id != 0:
                        conn.execute(
                            "UPDATE visits SET state = ?, note = note || ' [Hết thời gian chờ ACK]' "
                            "WHERE visit_id = ?",
                            (VISIT_CHECK_REQUIRED, cmd.visit_id),
                        )
                self._log(f"[Thiết bị {unit_id:02d}] Quá hạn gửi lại seq={cmd.cmd_seq}, chuyển CHỜ KIỂM TRA.")
                return
            # Gửi lại nguyên tám thanh ghi cũ với cùng CMD_SEQ.
            with self.store.transaction() as conn:
                conn.execute(
                    "UPDATE devices SET pending_retries = ? WHERE unit_id = ?",
                    (retries + 1, unit_id),
                )
            self._transmit_pending(unit_id, now)

    def _reassign_before_open(self, visit_id: int, snap: InputSnapshot) -> None:
        """Chọn lại ô cho lượt chưa mở được cổng (trước khi barie mở), gửi lại lệnh mở nếu còn ô."""
        with self.store.transaction() as conn:
            vrow = conn.execute("SELECT * FROM visits WHERE visit_id = ?", (visit_id,)).fetchone()
            if vrow is None or str(vrow["state"]) != VISIT_RESERVED:
                return
            other_rows = conn.execute(
                "SELECT slot_id FROM visits WHERE reserved = 1 AND visit_id != ? AND slot_id BETWEEN 1 AND 6",
                (visit_id,),
            ).fetchall()
            other_reserved = 0
            for r in other_rows:
                other_reserved |= SLOTS[int(r["slot_id"])].mask
            avail_before = compute_available_mask(snap.valid_mask, snap.occupied_mask, other_reserved)
            new_slot = choose_best_slot(avail_before)
            if new_slot == 0:
                conn.execute(
                    "UPDATE visits SET slot_id = 0, reserved = 0, state = ?, "
                    "note = note || ' [Hết ô hợp lệ trước khi mở cổng]' WHERE visit_id = ?",
                    (VISIT_CANCELLED, visit_id),
                )
                self._log(f"Hủy lượt {visit_id} trước khi mở cổng vì không còn ô hợp lệ.")
                return
            new_reserved = other_reserved | SLOTS[new_slot].mask
            avail_after = compute_available_mask(snap.valid_mask, snap.occupied_mask, new_reserved)
            conn.execute(
                "UPDATE visits SET slot_id = ?, reserved = 1, note = note || ? WHERE visit_id = ?",
                (new_slot, f" [Chọn lại {SLOTS[new_slot].name} trước khi mở]", visit_id),
            )
            self._allocate_command_in_tx(
                conn,
                UNIT_ENTRANCE,
                visit_id=visit_id,
                op=OP_OPEN_GATE,
                led_mode=LED_GUIDE_SLOT,
                slot_id=new_slot,
                available_count=avail_after.bit_count(),
            )
        self._transmit_pending(UNIT_ENTRANCE)

    def _reconcile_slots(self, snap: InputSnapshot, now: float, wall_now: float) -> None:
        """Cập nhật trạng thái 6 ô, xác nhận xe vào ô, đổi đích tại cổng hoặc đánh dấu kiểm tra."""
        del now
        if self.slot_mode == "software" and self._vision_masks is None:
            with self.store.transaction() as conn:
                parked_by_slot = {
                    int(r["slot_id"]): int(r["visit_id"])
                    for r in conn.execute(
                        "SELECT visit_id, slot_id FROM visits WHERE direction = 'IN' AND state = ? "
                        "AND slot_id BETWEEN 1 AND 6",
                        (VISIT_PARKED,),
                    ).fetchall()
                }
                for slot_id in SLOTS:
                    vid = parked_by_slot.get(slot_id)
                    conn.execute(
                        "UPDATE slots SET occupied = ?, valid = 1, active_visit_id = ?, anomaly = 0, updated_at = ? "
                        "WHERE slot_id = ?",
                        (1 if vid is not None else 0, vid, wall_now, slot_id),
                    )
            return

        eff_valid, eff_occ = self._effective_slot_masks(snap)
        pending_u1 = self.store.get_pending_command(UNIT_ENTRANCE)
        reroute_cmd: tuple[int, int, int, int] | None = None

        with self.store.transaction() as conn:
            for slot_id, slot in SLOTS.items():
                is_valid = bool(eff_valid & slot.mask)
                is_occ = bool(eff_occ & slot.mask) if is_valid else False
                srow = conn.execute("SELECT * FROM slots WHERE slot_id = ?", (slot_id,)).fetchone()
                was_occ = bool(srow["occupied"])

                if is_valid and is_occ:
                    # Kiểm tra có lượt vừa qua cổng đang đi tới đúng ô này không.
                    waiting = conn.execute(
                        "SELECT * FROM visits WHERE direction = 'IN' AND slot_id = ? "
                        "AND reserved = 1 AND state = ? ORDER BY visit_id ASC LIMIT 1",
                        (slot_id, VISIT_PASSED_GATE),
                    ).fetchone()
                    if waiting is not None:
                        # Cập nhật ô có xe và xóa việc giữ ô trong cùng một giao dịch.
                        vid = int(waiting["visit_id"])
                        conn.execute(
                            "UPDATE visits SET state = ?, reserved = 0, parked_at = ? WHERE visit_id = ?",
                            (VISIT_PARKED, wall_now, vid),
                        )
                        conn.execute(
                            "UPDATE slots SET occupied = 1, valid = 1, active_visit_id = ?, "
                            "anomaly = 0, updated_at = ? WHERE slot_id = ?",
                            (vid, wall_now, slot_id),
                        )
                        self._log(f"Xe {waiting['plate']} (lượt {vid}) đã đỗ vào ô {slot.name}; xóa giữ chỗ.")
                        continue

                    # Nếu ô không có xe đỗ hợp lệ trước đó và tự nhiên báo có xe khi không có lượt PASSED_GATE khớp:
                    if not was_occ and srow["active_visit_id"] is None:
                        conn.execute(
                            "UPDATE slots SET occupied = 1, valid = 1, anomaly = 1, updated_at = ? "
                            "WHERE slot_id = ?",
                            (wall_now, slot_id),
                        )
                        self._log(f"Cảnh báo: Ô {slot.name} báo có xe khi không có lượt chờ khớp.")
                    else:
                        conn.execute(
                            "UPDATE slots SET occupied = 1, valid = 1, updated_at = ? WHERE slot_id = ?",
                            (wall_now, slot_id),
                        )

                elif is_valid and not is_occ:
                    # Khi cảm biến báo trống ổn định, giải phóng trạng thái có xe trên ô (giờ ra ghi riêng ở cổng ra).
                    if was_occ:
                        self._log(f"Ô {slot.name} đã trống ổn định.")
                    conn.execute(
                        "UPDATE slots SET occupied = 0, valid = 1, active_visit_id = NULL, "
                        "anomaly = 0, updated_at = ? WHERE slot_id = ?",
                        (wall_now, slot_id),
                    )
                else:
                    conn.execute(
                        "UPDATE slots SET valid = 0, updated_at = ? WHERE slot_id = ?",
                        (wall_now, slot_id),
                    )

            # Kiểm tra các lượt đang giữ ô nhưng ô đích vừa mất hiệu lực hoặc bị xe khác chiếm!
            # Nếu còn lệnh đang bay trên thiết bị 01, chờ đọc xong kết quả lệnh đó rồi mới quyết định.
            if pending_u1 is None:
                held_rows = conn.execute(
                    "SELECT * FROM visits WHERE direction = 'IN' AND reserved = 1 "
                    "AND state IN (?, ?, ?) ORDER BY visit_id ASC",
                    (VISIT_RESERVED, VISIT_OPENING, VISIT_PASSED_GATE),
                ).fetchall()
                for hrow in held_rows:
                    vid = int(hrow["visit_id"])
                    sid = int(hrow["slot_id"])
                    if sid not in SLOTS:
                        continue
                    smask = SLOTS[sid].mask
                    slot_ok = bool(snap.valid_mask & smask) and not bool(snap.occupied_mask & smask)
                    if slot_ok:
                        continue

                    vstate = str(hrow["state"])
                    still_at_front = (
                        snap.active_visit == vid
                        and bool(snap.gate_inputs & IN_FRONT_SENSOR)
                        and not bool(snap.gate_inputs & (IN_BARRIER_ZONE | IN_PAST_SENSOR))
                        and snap.last_passed_visit != vid
                    )
                    if vstate == VISIT_OPENING and still_at_front and reroute_cmd is None:
                        # Xe vẫn đứng trước cổng: giữ ô mới, giải phóng ô cũ và gửi OP=1 cập nhật LED cùng mã lượt.
                        other_rows = conn.execute(
                            "SELECT slot_id FROM visits WHERE reserved = 1 AND visit_id != ? "
                            "AND slot_id BETWEEN 1 AND 6",
                            (vid,),
                        ).fetchall()
                        other_res = 0
                        for r in other_rows:
                            other_res |= SLOTS[int(r["slot_id"])].mask
                        avail_before = compute_available_mask(snap.valid_mask, snap.occupied_mask, other_res)
                        new_slot = choose_best_slot(avail_before)
                        if new_slot != 0:
                            new_res = other_res | SLOTS[new_slot].mask
                            avail_after = compute_available_mask(snap.valid_mask, snap.occupied_mask, new_res)
                            conn.execute(
                                "UPDATE visits SET slot_id = ?, reserved = 1, note = note || ? WHERE visit_id = ?",
                                (
                                    new_slot,
                                    f" [Đổi đích {SLOTS[sid].name}->{SLOTS[new_slot].name} tại cổng]",
                                    vid,
                                ),
                            )
                            self._allocate_command_in_tx(
                                conn,
                                UNIT_ENTRANCE,
                                visit_id=vid,
                                op=OP_UPDATE_LED,
                                led_mode=LED_GUIDE_SLOT,
                                slot_id=new_slot,
                                available_count=avail_after.bit_count(),
                            )
                            reroute_cmd = (vid, sid, new_slot, avail_after.bit_count())
                        else:
                            conn.execute(
                                "UPDATE visits SET slot_id = 0, reserved = 0, state = ?, "
                                "note = note || ? WHERE visit_id = ?",
                                (
                                    VISIT_CHECK_REQUIRED,
                                    f" [Ô {SLOTS[sid].name} mất hiệu lực khi ở cổng, hết ô thay thế]",
                                    vid,
                                ),
                            )
                            self._allocate_command_in_tx(
                                conn,
                                UNIT_ENTRANCE,
                                visit_id=vid,
                                op=OP_UPDATE_LED,
                                led_mode=LED_WAIT_CHECK,
                                slot_id=0,
                                available_count=0,
                            )
                            reroute_cmd = (vid, sid, 0, 0)
                    elif vstate == VISIT_PASSED_GATE or (vstate == VISIT_OPENING and not still_at_front):
                        # Xe đã rời phía trước cổng / qua bảng LED: đánh dấu cần kiểm tra.
                        release_old = 0 if bool(snap.occupied_mask & smask) else 1
                        conn.execute(
                            "UPDATE visits SET state = ?, reserved = ?, note = note || ? WHERE visit_id = ?",
                            (
                                VISIT_CHECK_REQUIRED,
                                release_old,
                                f" [Ô dự kiến {SLOTS[sid].name} lệch cảm biến sau khi qua cổng]",
                                vid,
                            ),
                        )
                        self._log(
                            f"Đánh dấu kiểm tra lượt {vid}: ô {SLOTS[sid].name} thay đổi sau khi xe đã rời cổng."
                        )

            # Kiểm tra các lượt đã qua cổng nhưng ô đích vẫn trống quá thời gian dự kiến.
            overdue_rows = conn.execute(
                "SELECT * FROM visits WHERE direction = 'IN' AND state = ? AND entry_time IS NOT NULL",
                (VISIT_PASSED_GATE,),
            ).fetchall()
            for orow in overdue_rows:
                if (wall_now - float(orow["entry_time"])) >= self.parking_timeout_s:
                    vid = int(orow["visit_id"])
                    sname = SLOTS[int(orow["slot_id"])].name if int(orow["slot_id"]) in SLOTS else "?"
                    # Giữ reserved = 1 để không tự ý cấp lại ô trước khi kiểm tra.
                    conn.execute(
                        "UPDATE visits SET state = ?, note = note || ? WHERE visit_id = ?",
                        (VISIT_CHECK_REQUIRED, f" [Quá thời gian vào ô {sname}]", vid),
                    )
                    self._log(f"Lượt {vid} quá thời gian đi tới ô {sname}; đánh dấu kiểm tra trước khi cấp lại ô.")

        if reroute_cmd is not None:
            vid, old_s, new_s, _ = reroute_cmd
            if new_s:
                self._log(
                    f"Đổi đích lượt {vid} tại cổng: {SLOTS[old_s].name} -> {SLOTS[new_s].name}."
                )
            else:
                self._log(
                    f"Ô {SLOTS[old_s].name} không còn cấp được cho lượt {vid}; hiện CHỜ KIỂM TRA."
                )
            self._transmit_pending(UNIT_ENTRANCE)

    def _sync_idle_led_if_needed(self, unit_id: int, now: float) -> None:
        snap = self.snapshots.get(unit_id)
        if snap is None or snap.active_visit != 0 or snap.gate_state != GATE_CLOSED:
            return
        if self.store.get_pending_command(unit_id) is not None:
            return
        if unit_id == UNIT_ENTRANCE:
            led_mode, avail_count = self.select_idle_entrance_led(now)
            sig = (led_mode, avail_count)
            if self._last_idle_signature.get(unit_id) == sig and snap.led_shown == led_mode:
                return
            with self.store.transaction() as conn:
                self._allocate_command_in_tx(
                    conn,
                    UNIT_ENTRANCE,
                    visit_id=0,
                    op=OP_UPDATE_LED,
                    led_mode=led_mode,
                    slot_id=0,
                    available_count=avail_count,
                )
            if self._transmit_pending(UNIT_ENTRANCE, now):
                self._last_idle_signature[unit_id] = sig
        else:
            dev = self.store.get_device_row(UNIT_EXIT)
            _, _, _, _, avail_count = self.current_masks(now)
            led_mode = LED_WAIT_CHECK if int(dev["needs_check"]) else LED_AVAILABLE
            sig = (led_mode, avail_count)
            if self._last_idle_signature.get(unit_id) == sig and snap.led_shown == led_mode:
                return
            with self.store.transaction() as conn:
                self._allocate_command_in_tx(
                    conn,
                    UNIT_EXIT,
                    visit_id=0,
                    op=OP_UPDATE_LED,
                    led_mode=led_mode,
                    slot_id=0,
                    available_count=avail_count,
                )
            if self._transmit_pending(UNIT_EXIT, now):
                self._last_idle_signature[unit_id] = sig

    def set_reading_plate_indicator(self, reading: bool) -> None:
        """Báo cổng vào đang đọc biển số để LED chờ chuyển sang 'ĐANG ĐỌC BIỂN' khi cổng rảnh."""
        if self.reading_plate_entrance != reading:
            self.reading_plate_entrance = reading
            self._last_idle_signature.pop(UNIT_ENTRANCE, None)

    def cancel_visit_before_open(self, visit_id: int) -> bool:
        """Hủy lượt và trả ô đã giữ nếu xe bỏ lượt trước khi phát lệnh mở cổng."""
        with self.store.transaction() as conn:
            row = conn.execute("SELECT * FROM visits WHERE visit_id = ?", (visit_id,)).fetchone()
            if row is None or str(row["state"]) != VISIT_RESERVED:
                return False
            pending = self.store.get_pending_command(UNIT_ENTRANCE)
            if pending is not None and pending[0].visit_id == visit_id:
                return False
            conn.execute(
                "UPDATE visits SET state = ?, reserved = 0, note = note || ' [Xe bỏ lượt trước khi mở]' "
                "WHERE visit_id = ?",
                (VISIT_CANCELLED, visit_id),
            )
        self._last_idle_signature.pop(UNIT_ENTRANCE, None)
        self._log(f"Đã hủy lượt {visit_id} và trả lại ô đã giữ.")
        return True

    def _pop_fresh_pending(self, table: dict[int, tuple[str, float]], unit_id: int, now: float) -> str:
        item = table.pop(unit_id, None)
        if item is None:
            return ""
        val, ts = item
        return val if (now - ts) <= self.rfid_pair_window_s else ""

    def handle_rfid_tap(self, unit_id: int, rfid_uid: str) -> DispatchOutcome:
        """Xử lý sự kiện quẹt thẻ RFID RC522 tại cổng vào (#01) hoặc cổng ra (#02)."""
        uid = normalize_rfid_uid(rfid_uid)
        if not uid:
            raise ValueError("Mã thẻ RFID không hợp lệ")
        now = self._now()

        if unit_id == UNIT_ENTRANCE:
            existing = self.store.find_active_in_visit_by_rfid(uid)
            if existing is not None:
                sname = SLOTS[existing.slot_id].name if existing.slot_id in SLOTS else "—"
                msg = (
                    f"Từ chối thẻ {uid}: đang gắn với xe {existing.plate} "
                    f"(lượt #{existing.visit_id}, ô {sname}) chưa ra khỏi bãi."
                )
                self._log(msg)
                return DispatchOutcome(False, existing.visit_id, existing.slot_id, LED_WAIT_CHECK, msg)

            paired_plate = self._pop_fresh_pending(self.pending_plate, UNIT_ENTRANCE, now)
            if paired_plate:
                return self.handle_entry_plate(paired_plate, rfid_uid=uid)
            if self.auth_mode == "combined":
                self.pending_rfid[UNIT_ENTRANCE] = (uid, now)
                self.set_reading_plate_indicator(True)
                self._sync_idle_led_if_needed(UNIT_ENTRANCE, now)
                msg = f"Đã quẹt thẻ RFID {uid} ở cổng vào — đang chờ camera xác nhận biển số."
                self._log(msg)
                return DispatchOutcome(False, 0, 0, LED_READING_PLATE, msg)
            return self.handle_entry_plate(f"THE-{uid[-6:]}", rfid_uid=uid)

        # Cổng ra (UNIT_EXIT)
        in_visit = self.store.find_active_in_visit_by_rfid(uid)
        if in_visit is None:
            msg = f"Cảnh báo cổng ra: Thẻ RFID {uid} không có lượt xe nào đang đỗ trong bãi!"
            self._log(msg)
            self._queue_and_send_led(UNIT_EXIT, 0, LED_WAIT_CHECK, 0)
            return DispatchOutcome(False, 0, 0, LED_WAIT_CHECK, msg)

        paired_plate = self._pop_fresh_pending(self.pending_plate, UNIT_EXIT, now)
        if paired_plate:
            if not in_visit.plate.startswith("THE-") and paired_plate != in_visit.plate:
                msg = (
                    f"CẢNH BÁO AN NINH: Thẻ {uid} đăng ký biển {in_visit.plate} "
                    f"nhưng xe tại cổng ra mang biển {paired_plate}!"
                )
                self._log(msg)
                self._queue_and_send_led(UNIT_EXIT, 0, LED_WAIT_CHECK, 0)
                return DispatchOutcome(False, in_visit.visit_id, in_visit.slot_id, LED_WAIT_CHECK, msg)
            return self.handle_exit_plate(in_visit.plate, rfid_uid=uid)

        if self.auth_mode == "combined" and not in_visit.plate.startswith("THE-"):
            self.pending_rfid[UNIT_EXIT] = (uid, now)
            msg = f"Đã quẹt thẻ {uid} (xe {in_visit.plate}) ở cổng ra — đang chờ camera đối chiếu biển số."
            self._log(msg)
            return DispatchOutcome(False, in_visit.visit_id, in_visit.slot_id, LED_READING_PLATE, msg)

        return self.handle_exit_plate(in_visit.plate, rfid_uid=uid)

    def handle_camera_plate(self, unit_id: int, plate: str) -> DispatchOutcome:
        """Xử lý biển số do camera AI xác nhận, ghép với thẻ RFID nếu đang ở chế độ kết hợp."""
        plate = plate.strip().upper()
        if not plate:
            raise ValueError("Biển số không được để trống")
        now = self._now()

        paired_uid = self._pop_fresh_pending(self.pending_rfid, unit_id, now)
        if unit_id == UNIT_ENTRANCE:
            if paired_uid:
                return self.handle_entry_plate(plate, rfid_uid=paired_uid)
            if self.auth_mode == "combined":
                self.pending_plate[UNIT_ENTRANCE] = (plate, now)
                msg = f"Camera cổng vào đã đọc biển {plate} — mời quẹt thẻ RFID RC522."
                self._log(msg)
                return DispatchOutcome(False, 0, 0, LED_READING_PLATE, msg)
            return self.handle_entry_plate(plate)

        # Cổng ra (UNIT_EXIT)
        if paired_uid:
            in_visit = self.store.find_active_in_visit_by_rfid(paired_uid)
            if in_visit is None:
                msg = f"Cảnh báo cổng ra: Thẻ {paired_uid} không có lượt xe đang đỗ!"
                self._log(msg)
                self._queue_and_send_led(UNIT_EXIT, 0, LED_WAIT_CHECK, 0)
                return DispatchOutcome(False, 0, 0, LED_WAIT_CHECK, msg)
            if not in_visit.plate.startswith("THE-") and in_visit.plate != plate:
                msg = (
                    f"CẢNH BÁO AN NINH: Thẻ {paired_uid} đăng ký biển {in_visit.plate} "
                    f"nhưng camera cổng ra đọc được {plate}!"
                )
                self._log(msg)
                self._queue_and_send_led(UNIT_EXIT, 0, LED_WAIT_CHECK, 0)
                return DispatchOutcome(False, in_visit.visit_id, in_visit.slot_id, LED_WAIT_CHECK, msg)
            return self.handle_exit_plate(plate, rfid_uid=paired_uid)

        if self.auth_mode == "combined":
            self.pending_plate[UNIT_EXIT] = (plate, now)
            msg = f"Camera cổng ra đã đọc biển {plate} — mời quẹt thẻ RFID RC522 để đối chiếu."
            self._log(msg)
            return DispatchOutcome(False, 0, 0, LED_READING_PLATE, msg)
        return self.handle_exit_plate(plate)

    def handle_entry_plate(
        self,
        plate: str,
        *,
        rfid_uid: str = "",
        send_open: bool = True,
    ) -> DispatchOutcome:
        """Xác nhận biển tại cổng vào: chọn + giữ ô trong một giao dịch SQLite rồi gửi FC16 mở cổng."""
        plate = plate.strip().upper()
        if not plate:
            raise ValueError("Biển số không được để trống")
        uid = normalize_rfid_uid(rfid_uid) if rfid_uid else ""

        # Đọc bản chụp mới nhất từ thiết bị 01 trước khi quyết định cấp ô.
        snap = self.poll_unit(UNIT_ENTRANCE, sync_idle_led=False, process_rfid=False)
        now = self._now()
        wall_now = self._wall_now()
        dev = self.store.get_device_row(UNIT_ENTRANCE)

        if not uid:
            uid = self._pop_fresh_pending(self.pending_rfid, UNIT_ENTRANCE, now)
        self.pending_plate.pop(UNIT_ENTRANCE, None)

        if snap is None or not self.unit_is_fresh(UNIT_ENTRANCE, now):
            return DispatchOutcome(
                False, 0, 0, LED_WAIT_CHECK, "Mất liên lạc với thiết bị 01; chưa có dữ liệu cảm biến mới."
            )
        if int(dev["needs_check"]):
            self._sync_idle_led_if_needed(UNIT_ENTRANCE, now)
            return DispatchOutcome(
                False, 0, 0, LED_WAIT_CHECK, f"Cổng vào đang chờ kiểm tra: {dev['check_reason']}"
            )
        if snap.active_visit != 0 or snap.gate_state != GATE_CLOSED:
            return DispatchOutcome(
                False, 0, 0, snap.led_shown, f"Cổng vào đang bận xử lý lượt {snap.active_visit}."
            )
        if self.store.get_pending_command(UNIT_ENTRANCE) is not None:
            return DispatchOutcome(
                False, 0, 0, snap.led_shown, "Đang chờ xác nhận lệnh trước đó trên thiết bị 01."
            )

        self.reading_plate_entrance = False
        self._last_idle_signature.pop(UNIT_ENTRANCE, None)

        # Thao tác chọn rồi giữ ô hoàn tất trong cùng một giao dịch trước khi gửi lệnh mở.
        with self.store.transaction() as conn:
            active_same_plate = conn.execute(
                "SELECT visit_id, slot_id, state FROM visits "
                "WHERE direction = 'IN' AND plate = ? AND exit_time IS NULL "
                "AND state IN (?, ?, ?, ?, ?)",
                (plate, VISIT_RESERVED, VISIT_OPENING, VISIT_PASSED_GATE, VISIT_PARKED, VISIT_CHECK_REQUIRED),
            ).fetchone()
            if active_same_plate is not None:
                vid = int(active_same_plate["visit_id"])
                sid = int(active_same_plate["slot_id"])
                return DispatchOutcome(
                    False,
                    vid,
                    sid,
                    LED_GUIDE_SLOT if sid else LED_WAIT_CHECK,
                    f"Xe biển {plate} đang ở trong bãi (lượt #{vid}) chưa ra.",
                )

            if uid:
                active_same_rfid = conn.execute(
                    "SELECT visit_id, plate, slot_id FROM visits "
                    "WHERE direction = 'IN' AND rfid_uid = ? AND exit_time IS NULL "
                    "AND state IN (?, ?, ?, ?, ?)",
                    (uid, VISIT_RESERVED, VISIT_OPENING, VISIT_PASSED_GATE, VISIT_PARKED, VISIT_CHECK_REQUIRED),
                ).fetchone()
                if active_same_rfid is not None:
                    vid = int(active_same_rfid["visit_id"])
                    sid = int(active_same_rfid["slot_id"])
                    return DispatchOutcome(
                        False,
                        vid,
                        sid,
                        LED_WAIT_CHECK,
                        f"Thẻ RFID {uid} đang gắn với xe {active_same_rfid['plate']} (lượt #{vid}) trong bãi.",
                    )

            res_rows = conn.execute(
                "SELECT slot_id FROM visits WHERE reserved = 1 AND slot_id BETWEEN 1 AND 6"
            ).fetchall()
            reserved_mask = 0
            for r in res_rows:
                reserved_mask |= SLOTS[int(r["slot_id"])].mask

            valid_mask, occupied_mask = self._effective_slot_masks(snap)
            avail_before = compute_available_mask(valid_mask, occupied_mask, reserved_mask)
            chosen_slot = choose_best_slot(avail_before)

            if chosen_slot == 0:
                if valid_mask == ALL_SLOTS_MASK and occupied_mask == ALL_SLOTS_MASK:
                    mode, msg = LED_LOT_FULL, "Bãi đã đầy cả 6 ô."
                elif (valid_mask & ~occupied_mask & ALL_SLOTS_MASK) != 0:
                    mode, msg = LED_WAIT_SLOT, "Các ô trống đều đang được giữ cho lượt trước; chờ cấp ô."
                else:
                    mode, msg = LED_WAIT_CHECK, "Thiếu dữ liệu cảm biến hợp lệ để cấp ô."
                self._allocate_command_in_tx(
                    conn,
                    UNIT_ENTRANCE,
                    visit_id=0,
                    op=OP_UPDATE_LED,
                    led_mode=mode,
                    slot_id=0,
                    available_count=0 if valid_mask else UNKNOWN_AVAILABLE_COUNT,
                )
                need_led_tx = True
                visit_id = 0
            else:
                need_led_tx = False
                note = f"RFID:{uid}" if uid else ""
                cur = conn.execute(
                    "INSERT INTO visits (direction, plate, rfid_uid, slot_id, reserved, state, created_at, note) "
                    "VALUES ('IN', ?, ?, ?, 1, ?, ?, ?)",
                    (plate, uid, chosen_slot, VISIT_RESERVED, wall_now, note),
                )
                visit_id = int(cur.lastrowid)
                new_reserved_mask = reserved_mask | SLOTS[chosen_slot].mask
                avail_after = compute_available_mask(valid_mask, occupied_mask, new_reserved_mask)
                if send_open:
                    self._allocate_command_in_tx(
                        conn,
                        UNIT_ENTRANCE,
                        visit_id=visit_id,
                        op=OP_OPEN_GATE,
                        led_mode=LED_GUIDE_SLOT,
                        slot_id=chosen_slot,
                        available_count=avail_after.bit_count(),
                    )
                mode = LED_GUIDE_SLOT
                rfid_info = f", thẻ {uid}" if uid else ""
                msg = (
                    f"Đã giữ ô {SLOTS[chosen_slot].name} cho biển {plate}{rfid_info} (lượt {visit_id}), "
                    f"còn {avail_after.bit_count()} chỗ có thể cấp."
                )

        if need_led_tx:
            self._transmit_pending(UNIT_ENTRANCE, now)
            return DispatchOutcome(False, 0, 0, mode, msg)

        self._log(msg)
        if send_open:
            self._transmit_pending(UNIT_ENTRANCE, now)
        return DispatchOutcome(True, visit_id, chosen_slot, LED_GUIDE_SLOT, msg)

    def send_open_for_reserved_visit(self, visit_id: int) -> bool:
        """Phát lệnh mở cổng cho một lượt đã giữ ô trước đó (khi dùng send_open=False)."""
        snap = self.poll_unit(UNIT_ENTRANCE, sync_idle_led=False, process_rfid=False)
        now = self._now()
        if snap is None or not self.unit_is_fresh(UNIT_ENTRANCE, now):
            return False
        if self.store.get_pending_command(UNIT_ENTRANCE) is not None:
            return False

        with self.store.transaction() as conn:
            vrow = conn.execute("SELECT * FROM visits WHERE visit_id = ?", (visit_id,)).fetchone()
            if vrow is None or str(vrow["state"]) != VISIT_RESERVED or not bool(vrow["reserved"]):
                return False
            sid = int(vrow["slot_id"])
            smask = SLOTS[sid].mask
            if not (snap.valid_mask & smask) or (snap.occupied_mask & smask):
                # Ô dự kiến đổi trạng thái trước khi phát lệnh mở -> chọn lại ô ngay.
                other_rows = conn.execute(
                    "SELECT slot_id FROM visits WHERE reserved = 1 AND visit_id != ? AND slot_id BETWEEN 1 AND 6",
                    (visit_id,),
                ).fetchall()
                other_res = 0
                for r in other_rows:
                    other_res |= SLOTS[int(r["slot_id"])].mask
                avail_before = compute_available_mask(snap.valid_mask, snap.occupied_mask, other_res)
                sid = choose_best_slot(avail_before)
                if sid == 0:
                    conn.execute(
                        "UPDATE visits SET slot_id = 0, reserved = 0, state = ?, "
                        "note = note || ' [Hết ô khi chuẩn bị mở]' WHERE visit_id = ?",
                        (VISIT_CANCELLED, visit_id),
                    )
                    return False
                conn.execute(
                    "UPDATE visits SET slot_id = ?, note = note || ? WHERE visit_id = ?",
                    (sid, f" [Đổi sang {SLOTS[sid].name} trước lệnh mở]", visit_id),
                )

            res_rows = conn.execute(
                "SELECT slot_id FROM visits WHERE reserved = 1 AND slot_id BETWEEN 1 AND 6"
            ).fetchall()
            reserved_mask = 0
            for r in res_rows:
                reserved_mask |= SLOTS[int(r["slot_id"])].mask
            avail_after = compute_available_mask(snap.valid_mask, snap.occupied_mask, reserved_mask)
            self._allocate_command_in_tx(
                conn,
                UNIT_ENTRANCE,
                visit_id=visit_id,
                op=OP_OPEN_GATE,
                led_mode=LED_GUIDE_SLOT,
                slot_id=sid,
                available_count=avail_after.bit_count(),
            )
        return self._transmit_pending(UNIT_ENTRANCE, now)

    def handle_exit_plate(self, plate: str, *, rfid_uid: str = "") -> DispatchOutcome:
        """Xác nhận biển tại cổng ra: tạo lượt ra và gửi FC16 mở cổng tới thiết bị 02."""
        plate = plate.strip().upper()
        if not plate:
            raise ValueError("Biển số không được để trống")
        uid = normalize_rfid_uid(rfid_uid) if rfid_uid else ""

        snap = self.poll_unit(UNIT_EXIT, sync_idle_led=False, process_rfid=False)
        now = self._now()
        wall_now = self._wall_now()
        dev = self.store.get_device_row(UNIT_EXIT)

        if not uid:
            uid = self._pop_fresh_pending(self.pending_rfid, UNIT_EXIT, now)
        self.pending_plate.pop(UNIT_EXIT, None)

        if snap is None or not self.unit_is_fresh(UNIT_EXIT, now):
            return DispatchOutcome(
                False, 0, 0, LED_WAIT_CHECK, "Mất liên lạc với thiết bị 02 (cổng ra)."
            )
        if int(dev["needs_check"]):
            self._sync_idle_led_if_needed(UNIT_EXIT, now)
            return DispatchOutcome(
                False, 0, 0, LED_WAIT_CHECK, f"Cổng ra đang chờ kiểm tra: {dev['check_reason']}"
            )
        if snap.active_visit != 0 or snap.gate_state != GATE_CLOSED:
            return DispatchOutcome(
                False, 0, 0, snap.led_shown, f"Cổng ra đang bận xử lý lượt {snap.active_visit}."
            )
        if self.store.get_pending_command(UNIT_EXIT) is not None:
            return DispatchOutcome(
                False, 0, 0, snap.led_shown, "Đang chờ xác nhận lệnh trước đó trên thiết bị 02."
            )

        with self.store.transaction() as conn:
            in_visit = None
            if uid:
                in_visit = conn.execute(
                    "SELECT visit_id, plate, slot_id, state FROM visits "
                    "WHERE direction = 'IN' AND rfid_uid = ? AND exit_time IS NULL "
                    "AND state IN (?, ?, ?) ORDER BY visit_id DESC LIMIT 1",
                    (uid, VISIT_PARKED, VISIT_PASSED_GATE, VISIT_CHECK_REQUIRED),
                ).fetchone()
            if in_visit is None:
                in_visit = conn.execute(
                    "SELECT visit_id, plate, slot_id, state FROM visits "
                    "WHERE direction = 'IN' AND plate = ? AND exit_time IS NULL "
                    "AND state IN (?, ?, ?) ORDER BY visit_id DESC LIMIT 1",
                    (plate, VISIT_PARKED, VISIT_PASSED_GATE, VISIT_CHECK_REQUIRED),
                ).fetchone()
            rfid_tag = f", RFID:{uid}" if uid else ""
            note = (
                f"Khớp lượt vào {in_visit['visit_id']}{rfid_tag}"
                if in_visit is not None
                else f"Không tìm thấy lượt vào đang mở{rfid_tag}; cho ra và lưu nhật ký"
            )
            cur = conn.execute(
                "INSERT INTO visits (direction, plate, rfid_uid, slot_id, reserved, state, created_at, note) "
                "VALUES ('OUT', ?, ?, 0, 0, ?, ?, ?)",
                (plate, uid, VISIT_EXIT_OPENING, wall_now, note),
            )
            visit_id = int(cur.lastrowid)
            self._allocate_command_in_tx(
                conn,
                UNIT_EXIT,
                visit_id=visit_id,
                op=OP_OPEN_GATE,
                led_mode=LED_EXIT_INVITE,
                slot_id=0,
                available_count=0,
            )

        self._transmit_pending(UNIT_EXIT, now)
        msg = f"Mở cổng ra cho biển {plate}{f' (thẻ {uid})' if uid else ''} (lượt {visit_id}, {note})."
        self._log(msg)
        return DispatchOutcome(True, visit_id, 0, LED_EXIT_INVITE, msg)
