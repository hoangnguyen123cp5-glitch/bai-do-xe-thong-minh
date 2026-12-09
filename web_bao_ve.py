"""Máy chủ Web điều hành bãi đỗ xe 6 ô (Modbus RTU + RFID RC522 + Camera OCR)."""

from __future__ import annotations

import argparse
import base64
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import platform
import re
import socket
import sys
import threading
import time
from urllib.parse import parse_qs, urlparse

import cv2
import numpy as np

from camera_ui import _open_camera
from modbus_rtu import (
    ALL_SLOTS_MASK,
    GATE_CLOSED,
    GATE_CLOSING,
    GATE_FAULT,
    GATE_OPEN,
    GATE_OPENING,
    IN_FRONT_SENSOR,
    ModbusRtuClient,
    RESULT_ACCEPTED,
    RESULT_BUSY_OR_WRONG_VISIT,
    RESULT_DEVICE_OR_SLOT_ERROR,
    RESULT_INVALID_DATA,
    RESULT_NONE,
    SLOTS,
    SLOT_BY_NAME,
    SerialRtuTransport,
    SimulatedEsp32Unit,
    SimulatedRs485Bus,
    UNIT_ENTRANCE,
    UNIT_EXIT,
    UNKNOWN_AVAILABLE_COUNT,
    format_led_text,
)
from bang_gia import (
    KIND_MONTHLY_EXPIRED,
    KIND_MONTHLY_VALID,
    KIND_UNKNOWN,
    KIND_VISITOR,
    format_duration,
)
from parking_controller import (
    ParkingController,
    ParkingStore,
    VISIT_EXIT_HOLD,
    VISIT_PASSED_GATE,
    VISIT_RESERVED,
    VisitRecord,
)


PROJECT_DIR = Path(__file__).resolve().parent
WEB_DIR = PROJECT_DIR / "web_ui"
REACT_DIST_DIR = PROJECT_DIR / "parkhub-web" / "dist"
SAMPLE_IMAGE = PROJECT_DIR / "bien_mau.png"
DEFAULT_SNAPSHOT_DIR = PROJECT_DIR / "snapshots"
TARIFF_LABELS = {
    "base_fee": "phí block đầu (đ)",
    "base_minutes": "độ dài block đầu (phút)",
    "per_hour_fee": "phí mỗi giờ (đ)",
    "grace_minutes": "miễn phí trong (phút)",
    "lost_ticket_fee": "phạt mất thẻ (đ)",
    "hold_for_payment": "chờ thu phí (0/1)",
}
_HOLD_CODE_RE = re.compile(r"^\[([A-Z_]+)\]\s*")

GATE_STATE_NAMES = {
    0: "Chưa rõ",
    GATE_CLOSED: "Đóng kín",
    GATE_OPENING: "Đang nâng",
    GATE_OPEN: "Đã mở hết",
    GATE_CLOSING: "Đang hạ",
    GATE_FAULT: "LỖI BARIE",
}

RESULT_NAMES = {
    RESULT_NONE: "Chưa có",
    RESULT_ACCEPTED: "OK (1)",
    RESULT_BUSY_OR_WRONG_VISIT: "Bận/Sai lượt (2)",
    RESULT_INVALID_DATA: "Dữ liệu sai (3)",
    RESULT_DEVICE_OR_SLOT_ERROR: "Lỗi/Ô mất HL (4)",
}


def _fmt_time(ts: float | None) -> str:
    if ts is None:
        return "—"
    return datetime.fromtimestamp(ts).strftime("%H:%M:%S")


def _extract_plate_from_status(status: str) -> str:
    parts = [p.strip() for p in status.split("•")]
    if len(parts) >= 2:
        candidate = re.sub(r"[^A-Z0-9]", "", parts[1].upper())
        if 7 <= len(candidate) <= 9:
            return candidate
    return ""


def _local_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"


class ParkingWebApp:
    """Trạng thái dùng chung giữa nền quét Modbus, luồng camera OCR và các request HTTP."""

    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.lock = threading.RLock()
        self.stop_event = threading.Event()

        self.sim_u1: SimulatedEsp32Unit | None = None
        self.sim_u2: SimulatedEsp32Unit | None = None
        if args.port:
            transport = SerialRtuTransport(args.port, baudrate=args.baud, timeout=args.serial_timeout)
            self.bus_label = f"RS-485 thật: {args.port} ({args.baud} 8E1)"
            self.is_simulated = False
        else:
            self.sim_u1 = SimulatedEsp32Unit(UNIT_ENTRANCE, occupied_mask=0, valid_mask=ALL_SLOTS_MASK)
            self.sim_u2 = SimulatedEsp32Unit(UNIT_EXIT)
            transport = SimulatedRs485Bus([self.sim_u1, self.sim_u2])
            self.bus_label = "Chế độ TEST: Bus RS-485 & 2×ESP32 mô phỏng"
            self.is_simulated = True

        self.client = ModbusRtuClient(transport)
        self.store = ParkingStore(args.db)
        resolved_slot_mode = (
            ("software" if args.port else "esp32")
            if args.slot_mode == "auto"
            else args.slot_mode
        )
        self.controller = ParkingController(
            self.client,
            self.store,
            parking_timeout_s=args.parking_timeout,
            slot_mode=resolved_slot_mode,
            auth_mode=args.auth_mode,
        )

        # Bộ mô phỏng tự động theo nhịp thời gian thực
        self.auto_gate_sim = True
        self.auto_park_sim = True
        self._sim_gate_stage_key: dict[int, tuple[int, int]] = {}
        self._sim_gate_stage_since: dict[int, float] = {}
        self._sim_park_due: dict[int, float] = {}

        # Nhật ký sự kiện gắn timestamp
        self.ui_logs: list[dict[str, str]] = []
        self._seen_ctrl_events = 0

        # Luồng camera & OCR không chặn HTTP
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="web-ocr")
        self.recognizer = None
        self.ocr_future: Future | None = None
        self._ocr_single_mode = False
        self._ocr_single_lane = "in"
        self._ocr_single_auto = True

        self.camera_running = False
        self.camera_index = args.camera
        self.camera_lane = "in"
        self.auto_dispatch_ocr = True
        self.ocr_status = "Sẵn sàng — bấm 'Thử biển mẫu', tải ảnh lên hoặc bật Webcam"
        self.last_plate_detected = ""
        self._last_live_dispatched = ""
        self._capture = None
        self._next_ocr_at = 0.0
        self._latest_jpeg: bytes | None = None
        self._frame_seq = 0
        snap_dir = getattr(args, "snapshot_dir", None)
        self.snapshot_dir = Path(snap_dir) if snap_dir else DEFAULT_SNAPSHOT_DIR
        # Mật khẩu cho các thao tác ghi của trang Quản lý (bảng giá, vé tháng). Bỏ trống = không khóa.
        self.admin_password = str(getattr(args, "admin_password", "") or "")

        reconciled = self.controller.reconcile_startup()
        self.controller.poll_once()
        self._flush_ctrl_events()
        self._add_log(
            "info",
            f"Hệ thống khởi động ({self.bus_label}). Đối soát: "
            f"#01={'OK' if reconciled.get(1) else 'CHỜ KT'}, "
            f"#02={'OK' if reconciled.get(2) else 'CHỜ KT'}.",
        )

        self._poll_thread = threading.Thread(target=self._poll_loop, name="web-modbus-poll", daemon=True)
        self._cam_thread = threading.Thread(target=self._camera_loop, name="web-camera-loop", daemon=True)
        self._poll_thread.start()
        self._cam_thread.start()

    def _add_log(self, level: str, text: str) -> None:
        self.ui_logs.append({
            "time": datetime.now().strftime("%H:%M:%S"),
            "level": level,
            "text": text,
        })
        if len(self.ui_logs) > 120:
            del self.ui_logs[: len(self.ui_logs) - 120]

    def _flush_ctrl_events(self) -> None:
        events = self.controller.events
        if len(events) < self._seen_ctrl_events:
            self._seen_ctrl_events = 0
        while self._seen_ctrl_events < len(events):
            msg = events[self._seen_ctrl_events]
            level = "warn" if ("CẢNH BÁO" in msg or "Cảnh báo" in msg or "CHỜ KIỂM TRA" in msg or "Lỗi" in msg) else "info"
            self._add_log(level, msg)
            self._seen_ctrl_events += 1

    def _encode_jpeg(self, bgr: np.ndarray) -> None:
        ok, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
        if ok:
            self._latest_jpeg = buf.tobytes()
            self._frame_seq += 1

    def _step_timed_simulation(self, now: float) -> None:
        if self.sim_u1 is None or self.sim_u2 is None:
            return
        if self.auto_gate_sim:
            for uid, unit in ((UNIT_ENTRANCE, self.sim_u1), (UNIT_EXIT, self.sim_u2)):
                key = (unit.gate_state, unit.active_visit)
                if self._sim_gate_stage_key.get(uid) != key:
                    self._sim_gate_stage_key[uid] = key
                    self._sim_gate_stage_since[uid] = now
                    continue
                elapsed = now - self._sim_gate_stage_since.get(uid, now)
                if unit.gate_state == GATE_OPENING and elapsed >= 1.3:
                    unit.finish_opening()
                elif unit.gate_state == GATE_OPEN and unit.active_visit != 0 and elapsed >= 1.8:
                    unit.set_vehicle_sensors(front=False, barrier=True, past=True)
                    unit.set_vehicle_sensors(front=False, barrier=False, past=False)
                elif unit.gate_state == GATE_CLOSING and elapsed >= 1.0:
                    unit.finish_closing()

        if self.auto_park_sim:
            passing_ids = set()
            for v in self.store.list_visits(limit=15):
                if v.direction == "IN" and v.state == VISIT_PASSED_GATE and v.slot_id in SLOTS:
                    passing_ids.add(v.visit_id)
                    due = self._sim_park_due.setdefault(v.visit_id, now + 2.0)
                    if now >= due:
                        smask = SLOTS[v.slot_id].mask
                        if (self.sim_u1.valid_mask & smask) and not (self.sim_u1.occupied_mask & smask):
                            self.sim_u1.set_slot_sensors(
                                self.sim_u1.occupied_mask | smask, self.sim_u1.valid_mask
                            )
                        self._sim_park_due.pop(v.visit_id, None)
            for stale_id in list(self._sim_park_due):
                if stale_id not in passing_ids:
                    self._sim_park_due.pop(stale_id, None)
            # Xe của lượt đã ra khỏi bãi thì rời ô: nhả cảm biến ô mô phỏng (không đụng ô bật tay "xe lạ").
            for sid, st in self.store.list_slot_states().items():
                smask = SLOTS[sid].mask
                if st.active_visit_id is None or not (self.sim_u1.occupied_mask & smask):
                    continue
                gone = self.store.get_visit(st.active_visit_id)
                if gone is not None and gone.exit_time is not None:
                    self.sim_u1.set_slot_sensors(self.sim_u1.occupied_mask & ~smask, self.sim_u1.valid_mask)

    def _poll_loop(self) -> None:
        while not self.stop_event.wait(self.args.poll_interval):
            with self.lock:
                self._step_timed_simulation(time.monotonic())
                self.controller.poll_once()
                self._flush_ctrl_events()

    def _run_ocr_job(self, img: np.ndarray, single_image: bool):
        if self.recognizer is None:
            from nhan_dien import build_reader

            self.recognizer = build_reader(self.args.conf, self.args.ocr_conf, self.args.threads)
        return self.recognizer.analyze(img, single_image=single_image)

    def _camera_loop(self) -> None:
        while not self.stop_event.wait(0.05):
            # 1. Thu kết quả OCR nếu tác vụ nền đã hoàn thành
            done_future = None
            with self.lock:
                if self.ocr_future is not None and self.ocr_future.done():
                    done_future = self.ocr_future
                    self.ocr_future = None
                    was_single = self._ocr_single_mode
                    single_lane = self._ocr_single_lane
                    single_auto = self._ocr_single_auto

            if done_future is not None:
                exc = done_future.exception()
                with self.lock:
                    if exc is not None:
                        self.ocr_status = f"OCR lỗi: {exc}"
                        self._add_log("warn", self.ocr_status)
                    else:
                        annotated, status = done_future.result()
                        self._encode_jpeg(annotated)
                        self.ocr_status = status
                        if was_single:
                            plate = _extract_plate_from_status(status)
                            if plate:
                                self.last_plate_detected = plate
                                self._add_log("success", f"Ảnh đọc được biển số: {plate}")
                                if single_auto:
                                    uid = UNIT_ENTRANCE if single_lane == "in" else UNIT_EXIT
                                    self._dispatch_camera_plate_locked(uid, plate)
                            else:
                                self._add_log("warn", f"Chưa nhận diện đủ ký tự biển ({status}).")
                        elif self.recognizer is not None:
                            is_ent = self.camera_lane == "in"
                            if is_ent:
                                reading = ("Đang đối chiếu" in status) or ("Đã thấy biển" in status)
                                self.controller.set_reading_plate_indicator(reading)
                            confirmed = self.recognizer.last_announced
                            if not confirmed:
                                self._last_live_dispatched = ""
                            elif confirmed != self._last_live_dispatched:
                                self.last_plate_detected = confirmed
                                if self.auto_dispatch_ocr:
                                    uid = UNIT_ENTRANCE if is_ent else UNIT_EXIT
                                    self._dispatch_camera_plate_locked(uid, confirmed)
                                    self._last_live_dispatched = confirmed

            # 2. Đọc khung hình trực tiếp nếu webcam đang bật
            cap = None
            with self.lock:
                if self.camera_running and self._capture is not None:
                    cap = self._capture
            if cap is None:
                continue
            ok, frame = cap.read()
            if not ok or frame is None or not frame.size:
                continue
            now = time.monotonic()
            with self.lock:
                if self.ocr_future is None:
                    self._encode_jpeg(frame)
                    if now >= self._next_ocr_at:
                        self._ocr_single_mode = False
                        self.ocr_future = self.executor.submit(self._run_ocr_job, frame.copy(), False)
                        self._next_ocr_at = now + self.args.interval

    def _dispatch_camera_plate_locked(self, unit_id: int, plate: str) -> dict:
        target = self.sim_u1 if unit_id == UNIT_ENTRANCE else self.sim_u2
        if target is not None:
            target.set_vehicle_sensors(front=True, barrier=False, past=False)
        out = self.controller.handle_camera_plate(unit_id, plate)
        if out.visit_id and self._latest_jpeg is not None:
            self._save_snapshot(out.visit_id, self._latest_jpeg)
        self.controller.poll_once()
        self._flush_ctrl_events()
        return {"ok": out.accepted, "message": out.message, "visit_id": out.visit_id, "slot_id": out.slot_id}

    def _save_snapshot(self, visit_id: int, jpeg: bytes) -> None:
        """Lưu ảnh khung hình gắn với lượt xe (không ghi đè ảnh đã có)."""
        try:
            self.snapshot_dir.mkdir(parents=True, exist_ok=True)
            target = self.snapshot_dir / f"visit_{int(visit_id)}.jpg"
            if not target.exists():
                target.write_bytes(jpeg)
        except OSError as exc:
            self._add_log("warn", f"Không lưu được ảnh lượt #{visit_id}: {exc}")

    def get_snapshot(self, visit_id: int) -> bytes | None:
        target = self.snapshot_dir / f"visit_{int(visit_id)}.jpg"
        try:
            return target.read_bytes() if target.is_file() else None
        except OSError:
            return None

    # ===================== HÀM XỬ LÝ API =====================
    def get_state(self) -> dict:
        with self.lock:
            valid_m, occ_m, res_m, avail_m, avail_cnt = self.controller.current_masks()
            slot_states = self.store.list_slot_states()
            reserved_by_slot = self.store.get_reserved_visits_by_slot()
            u1_fresh = self.controller.unit_is_fresh(UNIT_ENTRANCE)

            slots_out = []
            for sid in (1, 2, 3, 4, 5, 6):
                sinfo = SLOTS[sid]
                st = slot_states.get(sid)
                hold = reserved_by_slot.get(sid)
                valid = bool(st and st.valid and u1_fresh)
                if self.controller.slot_mode == "software" and u1_fresh:
                    valid = True
                occupied = bool(st and st.occupied and valid)
                anomaly = bool(st and st.anomaly)
                parked_visit = (
                    self.store.get_visit(st.active_visit_id)
                    if (st and st.active_visit_id is not None)
                    else None
                )
                status = "free"
                label = "Trống"
                plate = ""
                rfid = ""
                visit_id = 0
                if not valid:
                    status, label = "invalid", "Mất cảm biến"
                elif hold is not None and hold.state == "CHECK_REQUIRED":
                    status, label = "check", "Cần kiểm tra"
                    plate, rfid, visit_id = hold.plate, hold.rfid_uid, hold.visit_id
                elif occupied:
                    if anomaly:
                        status, label = "anomaly", "Có xe lạ"
                    else:
                        status, label = "occupied", "Đang đỗ"
                        if parked_visit is not None:
                            plate, rfid, visit_id = parked_visit.plate, parked_visit.rfid_uid, parked_visit.visit_id
                elif hold is not None:
                    status, label = "reserved", "Đang giữ"
                    plate, rfid, visit_id = hold.plate, hold.rfid_uid, hold.visit_id

                slots_out.append({
                    "slot_id": sid,
                    "name": sinfo.name,
                    "side": "A" if sid <= 3 else "B",
                    "row": sinfo.row_number,
                    "status": status,
                    "label": label,
                    "plate": plate,
                    "rfid": rfid,
                    "visit_id": visit_id,
                    "valid": valid,
                    "occupied": occupied,
                })

            gates_out = {}
            guided_slot = 0
            guided_opening = False
            for uid in (UNIT_ENTRANCE, UNIT_EXIT):
                snap = self.controller.snapshots.get(uid)
                fresh = self.controller.unit_is_fresh(uid)
                dev = self.store.get_device_row(uid)
                if snap is None or not fresh:
                    gates_out[str(uid)] = {
                        "online": False,
                        "gate_state": 0,
                        "gate_state_name": "MẤT KẾT NỐI",
                        "led_shown": 9,
                        "slot_shown": 0,
                        "led_line1": "MAT KET NOI RS-485",
                        "led_line2": "Kiểm tra nguồn ESP32 & cáp",
                        "gate_inputs": 0,
                        "ack_seq": 0,
                        "result": 0,
                        "result_name": "—",
                        "active_visit": 0,
                        "last_passed_visit": 0,
                        "rfid_seq": 0,
                        "rfid_uid": "",
                        "needs_check": bool(dev["needs_check"]),
                        "check_reason": str(dev["check_reason"]),
                    }
                    continue

                line1, line2 = format_led_text(snap.led_shown, snap.slot_shown, avail_cnt)
                if uid == UNIT_ENTRANCE:
                    if snap.slot_shown in SLOTS:
                        guided_slot = snap.slot_shown
                    elif snap.active_visit != 0:
                        av = self.store.get_visit(snap.active_visit)
                        if av is not None and av.slot_id in SLOTS:
                            guided_slot = av.slot_id
                            guided_opening = True
                gates_out[str(uid)] = {
                    "online": True,
                    "gate_state": snap.gate_state,
                    "gate_state_name": GATE_STATE_NAMES.get(snap.gate_state, str(snap.gate_state)),
                    "led_shown": snap.led_shown,
                    "slot_shown": snap.slot_shown,
                    "led_line1": line1,
                    "led_line2": line2,
                    "gate_inputs": snap.gate_inputs,
                    "ack_seq": snap.ack_seq,
                    "result": snap.result,
                    "result_name": RESULT_NAMES.get(snap.result, str(snap.result)),
                    "active_visit": snap.active_visit,
                    "last_passed_visit": snap.last_passed_visit,
                    "rfid_seq": snap.rfid_seq,
                    "rfid_uid": snap.rfid_uid,
                    "needs_check": bool(dev["needs_check"]),
                    "check_reason": str(dev["check_reason"]),
                }

            visits_out = []
            for v in self.store.list_visits(limit=40):
                visits_out.append({
                    "visit_id": v.visit_id,
                    "direction": v.direction,
                    "plate": v.plate,
                    "rfid_uid": v.rfid_uid,
                    "slot_id": v.slot_id,
                    "slot_name": SLOTS[v.slot_id].name if v.slot_id in SLOTS else "—",
                    "reserved": v.reserved,
                    "state": v.state,
                    "entry_time": _fmt_time(v.entry_time),
                    "parked_at": _fmt_time(v.parked_at),
                    "exit_time": _fmt_time(v.exit_time),
                    "note": v.note,
                })

            occupied_count = sum(1 for s in slots_out if s["occupied"])
            reserved_count = sum(1 for s in slots_out if s["status"] == "reserved")
            return {
                "bus_label": self.bus_label,
                "is_simulated": self.is_simulated,
                "slot_mode": self.controller.slot_mode,
                "auth_mode": self.controller.auth_mode,
                "available_count": avail_cnt,
                "occupied_count": occupied_count,
                "reserved_count": reserved_count,
                "masks": {
                    "valid": valid_m,
                    "occupied": occ_m,
                    "reserved": res_m,
                    "available": avail_m,
                },
                "guided_slot": guided_slot,
                "guided_opening": guided_opening,
                "slots": slots_out,
                "gates": gates_out,
                "visits": visits_out,
                "logs": self.ui_logs[-45:],
                "camera": {
                    "running": self.camera_running,
                    "index": self.camera_index,
                    "lane": self.camera_lane,
                    "auto_dispatch": self.auto_dispatch_ocr,
                    "ocr_status": self.ocr_status,
                    "last_plate": self.last_plate_detected,
                    "frame_seq": self._frame_seq,
                    "has_frame": self._latest_jpeg is not None,
                },
                "sim": {
                    "auto_gate": self.auto_gate_sim,
                    "auto_park": self.auto_park_sim,
                    "u1_online": bool(self.sim_u1 and self.sim_u1.online),
                },
            }

    def get_latest_jpeg(self) -> bytes | None:
        with self.lock:
            return self._latest_jpeg

    def api_entry(self, plate: str) -> dict:
        cleaned = re.sub(r"[^A-Z0-9]", "", plate.upper())
        if not cleaned:
            return {"ok": False, "message": "Vui lòng nhập biển số hợp lệ."}
        with self.lock:
            if self.sim_u1 is not None:
                self.sim_u1.set_vehicle_sensors(front=True, barrier=False, past=False)
            out = self.controller.handle_entry_plate(cleaned)
            self.controller.poll_once()
            self._flush_ctrl_events()
            self._add_log("success" if out.accepted else "warn", f"[Cổng vào] {out.message}")
            return {"ok": out.accepted, "message": out.message, "visit_id": out.visit_id, "slot_id": out.slot_id}

    def api_exit(self, plate: str) -> dict:
        cleaned = re.sub(r"[^A-Z0-9]", "", plate.upper())
        if not cleaned:
            return {"ok": False, "message": "Vui lòng nhập biển số xe ra."}
        with self.lock:
            if self.sim_u2 is not None:
                self.sim_u2.set_vehicle_sensors(front=True, barrier=False, past=False)
            out = self.controller.handle_exit_plate(cleaned)
            self.controller.poll_once()
            self._flush_ctrl_events()
            self._add_log("success" if out.accepted else "warn", f"[Cổng ra] {out.message}")
            return {"ok": out.accepted, "message": out.message, "visit_id": out.visit_id}

    def api_auth_mode(self, mode: str) -> dict:
        if mode not in ("either", "combined"):
            return {"ok": False, "message": "Chế độ xác thực không hợp lệ."}
        with self.lock:
            self.controller.auth_mode = mode
            self.controller.pending_rfid.clear()
            self.controller.pending_plate.clear()
            label = "Bắt buộc Thẻ RFID + Biển số" if mode == "combined" else "Linh hoạt (RFID hoặc Biển số)"
            self._add_log("info", f"Đã chuyển chế độ mở cổng sang: {label}.")
            return {"ok": True, "auth_mode": mode}

    def api_confirm_slot(self, visit_id: int, slot_name: str) -> dict:
        sinfo = SLOT_BY_NAME.get(slot_name.upper())
        if sinfo is None:
            return {"ok": False, "message": f"Tên ô không hợp lệ: {slot_name}"}
        with self.lock:
            if self.sim_u1 is not None:
                self.sim_u1.set_slot_sensors(self.sim_u1.occupied_mask | sinfo.mask, self.sim_u1.valid_mask)
            self.controller.resolve_visit_check(visit_id, parked_slot_id=sinfo.slot_id)
            self.controller.poll_once()
            self._add_log("info", f"[Bảo vệ] Đã xác nhận lượt #{visit_id} đỗ tại ô {sinfo.name}.")
            return {"ok": True}

    def api_cancel_visit(self, visit_id: int) -> dict:
        with self.lock:
            visit = self.store.get_visit(visit_id)
            if visit is None:
                return {"ok": False, "message": f"Không tìm thấy lượt #{visit_id}"}
            if visit.state == VISIT_RESERVED:
                if not self.controller.cancel_visit_before_open(visit_id):
                    self.controller.resolve_visit_check(visit_id, cancel=True)
            else:
                self.controller.resolve_visit_check(visit_id, cancel=True)
            self.controller.poll_once()
            self._add_log("warn", f"[Bảo vệ] Đã hủy lượt #{visit_id} ({visit.plate}) và trả lại ô giữ.")
            return {"ok": True}

    def api_clear_checks(self) -> dict:
        with self.lock:
            self.controller.clear_device_check(UNIT_ENTRANCE)
            self.controller.clear_device_check(UNIT_EXIT)
            self.controller.poll_once()
            self._add_log("info", "[Bảo vệ] Đã xóa cờ CHỜ KIỂM TRA trên cổng #01 và #02.")
            return {"ok": True}

    def api_camera_toggle(self, enable: bool, index: int, lane: str, auto_dispatch: bool) -> dict:
        with self.lock:
            self.camera_index = index
            self.camera_lane = "out" if lane == "out" else "in"
            self.auto_dispatch_ocr = bool(auto_dispatch)
            if not enable:
                self.camera_running = False
                if self._capture is not None:
                    self._capture.release()
                    self._capture = None
                self.controller.set_reading_plate_indicator(False)
                self.ocr_status = "Đã tắt camera."
                self._add_log("info", "Đã tắt webcam.")
                return {"ok": True, "running": False}

            if self._capture is not None:
                self._capture.release()
                self._capture = None
            try:
                cap, frame = _open_camera(index, self.args.width, self.args.height)
            except RuntimeError as exc:
                self.camera_running = False
                self.ocr_status = str(exc)
                self._add_log("warn", str(exc))
                return {"ok": False, "message": str(exc)}
            self._capture = cap
            self.camera_running = True
            self._last_live_dispatched = ""
            self._encode_jpeg(frame)
            self.ocr_status = f"Đang bật webcam {index} ({'Cổng vào' if self.camera_lane == 'in' else 'Cổng ra'})..."
            self._add_log("success", f"Đã bật webcam USB {index} cho {'cổng vào' if self.camera_lane == 'in' else 'cổng ra'}.")
            return {"ok": True, "running": True}

    def api_read_image_bytes(self, raw_bytes: bytes, label: str, lane: str, auto_dispatch: bool) -> dict:
        arr = np.frombuffer(raw_bytes, dtype=np.uint8)
        frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frame is None:
            return {"ok": False, "message": f"Không giải mã được ảnh {label}."}
        with self.lock:
            if self.ocr_future is not None and not self.ocr_future.done():
                return {"ok": False, "message": "Bộ OCR đang bận xử lý khung trước, thử lại sau 1 giây."}
            if self.camera_running:
                self.camera_running = False
                if self._capture is not None:
                    self._capture.release()
                    self._capture = None
            self._encode_jpeg(frame)
            self._ocr_single_mode = True
            self._ocr_single_lane = "out" if lane == "out" else "in"
            self._ocr_single_auto = bool(auto_dispatch)
            self.ocr_status = f"Đang nhận diện biển từ {label}..."
            self.ocr_future = self.executor.submit(self._run_ocr_job, frame, True)
            self._add_log("info", f"Đang đọc biển số từ ảnh {label}...")
            return {"ok": True, "message": self.ocr_status}

    def api_sim_slot_toggle(self, slot_id: int, kind: str) -> dict:
        with self.lock:
            if self.sim_u1 is None or slot_id not in SLOTS:
                return {"ok": False, "message": "Chỉ dùng khi chạy chế độ TEST mô phỏng."}
            mask = SLOTS[slot_id].mask
            if kind == "valid":
                new_val = self.sim_u1.valid_mask ^ mask
                self.sim_u1.set_slot_sensors(self.sim_u1.occupied_mask, new_val)
                self._add_log("info", f"[Test] Cảm biến ô {SLOTS[slot_id].name} -> {'HỢP LỆ' if new_val & mask else 'MẤT CẢM BIẾN'}.")
            else:
                new_occ = self.sim_u1.occupied_mask ^ mask
                self.sim_u1.set_slot_sensors(new_occ, self.sim_u1.valid_mask)
                self._add_log("info", f"[Test] Ô {SLOTS[slot_id].name} -> {'CÓ XE' if new_occ & mask else 'TRỐNG'}.")
            self.controller.poll_unit(UNIT_ENTRANCE)
            self._flush_ctrl_events()
            return {"ok": True}

    def api_sim_preset(self, preset: str) -> dict:
        with self.lock:
            if self.sim_u1 is None:
                return {"ok": False, "message": "Không ở chế độ mô phỏng."}
            if preset == "b2":
                occ = SLOTS[1].mask | SLOTS[2].mask | SLOTS[4].mask
                self.sim_u1.set_slot_sensors(occ, ALL_SLOTS_MASK)
                self._add_log("info", "[Test] Đã nạp mặt bằng mẫu B2: A1, A2, B1 có xe (ưu tiên kế tiếp: B2).")
            elif preset == "clear":
                self.sim_u1.set_slot_sensors(0, ALL_SLOTS_MASK)
                self._add_log("info", "[Test] Đã đặt cả 6 ô về TRỐNG & HỢP LỆ.")
            elif preset == "toggle_u1":
                self.sim_u1.online = not self.sim_u1.online
                self._add_log(
                    "warn" if not self.sim_u1.online else "success",
                    "[Test] Đã ngắt đường truyền RS-485 #01." if not self.sim_u1.online else "[Test] Đã nối lại RS-485 #01.",
                )
            self.controller.poll_once()
            self._flush_ctrl_events()
            return {"ok": True}

    def api_sim_step(self, unit_id: int, action: str) -> dict:
        with self.lock:
            unit = self.sim_u1 if unit_id == UNIT_ENTRANCE else self.sim_u2
            if unit is None:
                return {"ok": False, "message": "Không ở chế độ mô phỏng."}
            if action == "front":
                unit.set_vehicle_sensors(front=True, barrier=False, past=False)
            elif action == "open":
                unit.finish_opening()
            elif action == "pass":
                unit.set_vehicle_sensors(front=False, barrier=True, past=True)
                unit.set_vehicle_sensors(front=False, barrier=False, past=False)
            elif action == "close":
                unit.finish_closing()
            elif action == "obstruct":
                unit.set_vehicle_sensors(front=False, barrier=True, past=False)
            self.controller.poll_once()
            self._flush_ctrl_events()
            self._add_log("info", f"[Test #{unit_id:02d}] Thực hiện bước: {action}.")
            return {"ok": True}

    def api_sim_rfid(self, unit_id: int, uid_hex: str) -> dict:
        with self.lock:
            unit = self.sim_u1 if unit_id == UNIT_ENTRANCE else self.sim_u2
            if unit is None:
                return {"ok": False, "message": "Không ở chế độ mô phỏng."}
            try:
                if not (unit.gate_inputs & IN_FRONT_SENSOR):
                    unit.set_vehicle_sensors(front=True, barrier=False, past=False)
                uid = unit.tap_rfid(uid_hex)
            except ValueError as exc:
                return {"ok": False, "message": str(exc)}
            self._add_log("info", f"[Test RC522 #{unit_id:02d}] Quẹt thẻ UID={uid}.")
            self.controller.poll_once()
            self._flush_ctrl_events()
            return {"ok": True, "uid": uid}

    def api_sim_config(self, auto_gate: bool | None, auto_park: bool | None) -> dict:
        with self.lock:
            if auto_gate is not None:
                self.auto_gate_sim = bool(auto_gate)
            if auto_park is not None:
                self.auto_park_sim = bool(auto_park)
            return {"ok": True, "auto_gate": self.auto_gate_sim, "auto_park": self.auto_park_sim}

    # ===================== API MÀN HÌNH BẢO VỆ (/guard) =====================
    def _badge_text(self, kind: str, plate: str, uid: str, wall_now: float) -> str:
        if kind == KIND_MONTHLY_VALID:
            row = self.store.find_monthly_pass(plate, uid)
            if row is not None:
                days = max(0, int((float(row["valid_until"]) - wall_now) // 86400))
                return f"VÉ THÁNG – còn {days} ngày"
            return "VÉ THÁNG"
        if kind == KIND_MONTHLY_EXPIRED:
            return "VÉ THÁNG HẾT HẠN"
        if kind == KIND_VISITOR:
            return "KHÁCH LƯỢT"
        return "KHÔNG CÓ LƯỢT VÀO"

    def _exit_view(self, v: VisitRecord, wall_now: float) -> dict:
        match = _HOLD_CODE_RE.match(v.note or "")
        code = match.group(1) if match else ""
        reason = _HOLD_CODE_RE.sub("", v.note or "", count=1)
        in_v = self.store.get_visit(v.link_visit_id) if v.link_visit_id else None
        start = (in_v.entry_time or in_v.created_at) if in_v is not None else None
        end = v.exit_time if v.exit_time is not None else wall_now
        return {
            "visit_id": v.visit_id,
            "state": v.state,
            "hold_code": code if v.state == VISIT_EXIT_HOLD else "",
            "reason": reason,
            "plate": v.plate,
            "rfid_uid": v.rfid_uid,
            "link_visit_id": v.link_visit_id,
            "entry_plate": in_v.plate if in_v is not None else "",
            "entry_rfid": in_v.rfid_uid if in_v is not None else "",
            "slot_name": SLOTS[in_v.slot_id].name if (in_v is not None and in_v.slot_id in SLOTS) else "",
            "entry_time": _fmt_time(start),
            "duration_text": format_duration(end - start) if start is not None else "",
            "fee": v.fee,
            "customer_kind": v.customer_kind or KIND_UNKNOWN,
            "badge_text": self._badge_text(v.customer_kind, in_v.plate if in_v else v.plate, v.rfid_uid, wall_now),
            "created_at": _fmt_time(v.created_at),
            "exit_time": _fmt_time(v.exit_time),
            "has_exit_snapshot": (self.snapshot_dir / f"visit_{v.visit_id}.jpg").is_file(),
            "has_entry_snapshot": bool(in_v) and (self.snapshot_dir / f"visit_{in_v.visit_id}.jpg").is_file(),
        }

    def get_guard_state(self, actor: str = "") -> dict:
        with self.lock:
            wall_now = time.time()
            snap = self.controller.snapshots.get(UNIT_EXIT)
            fresh = self.controller.unit_is_fresh(UNIT_EXIT)
            holds = [self._exit_view(v, wall_now) for v in self.store.list_exit_holds()]
            recent = [self._exit_view(v, wall_now) for v in self.store.list_recent_exits(limit=8)]
            recent = [r for r in recent if r["state"] != VISIT_EXIT_HOLD][:5]
            current = holds[0] if holds else None
            if current is None and recent and recent[0]["state"] != "CANCELLED":
                # Hiện lại xe vừa được mở cổng trong 20 giây để bảo vệ thu đúng số tiền.
                last = self.store.get_visit(recent[0]["visit_id"])
                ref_ts = (last.exit_time or last.created_at) if last else 0
                if last is not None and wall_now - ref_ts <= 20:
                    current = recent[0]
            parked = []
            for v in self.store.list_open_in_visits():
                kind, fee = self.controller.classify_exit(v, v.plate, v.rfid_uid, wall_now)
                start = v.entry_time or v.created_at
                parked.append({
                    "visit_id": v.visit_id,
                    "plate": v.plate,
                    "rfid_uid": v.rfid_uid,
                    "slot_name": SLOTS[v.slot_id].name if v.slot_id in SLOTS else "",
                    "entry_time": _fmt_time(start),
                    "duration_text": format_duration(wall_now - start),
                    "parking_fee": fee,
                    "customer_kind": kind,
                })
            shift = None
            if actor:
                row = self.store.get_open_shift(actor)
                if row is not None:
                    count, cash = self.store.shift_totals(float(row["opened_at"]), wall_now)
                    shift = {
                        "shift_id": int(row["shift_id"]),
                        "actor": actor,
                        "opened_at": _fmt_time(float(row["opened_at"])),
                        "vehicle_count": count,
                        "system_cash": cash,
                    }
            return {
                "ok": True,
                "is_simulated": self.is_simulated,
                "bus_label": self.bus_label,
                "exit_gate": {
                    "online": bool(snap is not None and fresh),
                    "gate_state_name": GATE_STATE_NAMES.get(snap.gate_state, "—") if (snap and fresh) else "MẤT KẾT NỐI",
                    "busy": bool(snap and fresh and (snap.active_visit != 0 or snap.gate_state != GATE_CLOSED)),
                    "active_visit": snap.active_visit if (snap and fresh) else 0,
                },
                "camera_running": self.camera_running,
                "holds": holds,
                "current": current,
                "recent_exits": recent,
                "parked": parked,
                "tariff": self.store.get_tariff(),
                "shift": shift,
                "events": self.store.list_events(limit=15),
            }

    # ===================== API TRANG QUẢN LÝ (/admin) =====================
    def check_admin(self, supplied: str) -> None:
        if self.admin_password and supplied != self.admin_password:
            raise PermissionError("Sai hoặc thiếu mật khẩu quản lý")

    @staticmethod
    def _day_bounds(date_str: str) -> tuple[datetime, float, float]:
        day = datetime.strptime(date_str, "%Y-%m-%d") if date_str else datetime.now()
        start = day.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)
        return start, start.timestamp(), end.timestamp()

    def get_admin_summary(self, date_str: str = "") -> dict:
        day, t0, t1 = self._day_bounds(date_str)
        state = self.get_state()
        with self.lock:
            entries = self.store.entry_times_between(t0, t1)
            exits = self.store.exits_between(t0, t1)
            hourly = [{"hour": h, "entries": 0, "exits": 0} for h in range(24)]
            for ts in entries:
                hourly[datetime.fromtimestamp(ts).hour]["entries"] += 1
            for ts, _ in exits:
                hourly[datetime.fromtimestamp(ts).hour]["exits"] += 1
            wall_now = time.time()
            holds = [self._exit_view(v, wall_now) for v in self.store.list_exit_holds()]
            open_shifts = []
            for row in self.store.list_open_shifts():
                count, cash = self.store.shift_totals(float(row["opened_at"]), wall_now)
                open_shifts.append({**row, "vehicle_count": count, "system_cash": cash})
            recent_shifts = self.store.list_shifts(limit=30)
            return {
                "ok": True,
                "date": day.strftime("%Y-%m-%d"),
                "is_simulated": state["is_simulated"],
                "bus_label": state["bus_label"],
                "admin_protected": bool(self.admin_password),
                "available_count": state["available_count"],
                "occupied_count": state["occupied_count"],
                "reserved_count": state["reserved_count"],
                "slots": state["slots"],
                "gates": state["gates"],
                "entries_today": len(entries),
                "exits_today": len(exits),
                "revenue_today": sum(fee for _, fee in exits),
                "hourly": hourly,
                "event_counts": self.store.event_counts_between(t0, t1),
                "holds": holds,
                "open_shifts": open_shifts,
                "shifts_with_discrepancy": sum(
                    1 for s in recent_shifts if s["discrepancy"] not in (None, 0)
                ),
                "recent_events": self.store.list_events(limit=10),
                "tariff": self.store.get_tariff(),
            }

    def search_visits(self, query: dict) -> dict:
        ts_from = ts_to = None
        if query.get("date"):
            _, ts_from, ts_to = self._day_bounds(query["date"])
        q = re.sub(r"[^A-Z0-9-]", "", str(query.get("q", "")).upper())
        with self.lock:
            rows = self.store.search_visits(
                query=q,
                direction=str(query.get("direction", "")).upper(),
                state=str(query.get("state", "")).upper(),
                ts_from=ts_from,
                ts_to=ts_to,
                limit=min(500, int(query.get("limit", "200") or 200)),
            )
            out = []
            for v in rows:
                out.append({
                    "visit_id": v.visit_id,
                    "direction": v.direction,
                    "plate": v.plate,
                    "rfid_uid": v.rfid_uid,
                    "slot_name": SLOTS[v.slot_id].name if v.slot_id in SLOTS else "",
                    "state": v.state,
                    "created_at": v.created_at,
                    "entry_time": v.entry_time,
                    "exit_time": v.exit_time,
                    "fee": v.fee,
                    "customer_kind": v.customer_kind,
                    "link_visit_id": v.link_visit_id,
                    "note": v.note,
                })
            return {"ok": True, "visits": out}

    def api_revoke_monthly_pass(self, pass_id: int, actor: str) -> dict:
        with self.lock:
            now = time.time()
            self.store.revoke_monthly_pass(pass_id, now)
            from parking_controller import EV_TARIFF_CHANGE

            self.store.add_event(EV_TARIFF_CHANGE, ts=now, actor=actor, reason=f"Thu hồi vé tháng #{pass_id}")
            return {"ok": True, "message": f"Đã thu hồi vé tháng #{pass_id}."}

    def _after_guard_action(self, text: str, level: str = "info") -> None:
        self.controller.poll_once()
        self._flush_ctrl_events()
        self._add_log(level, text)

    def api_guard_approve(self, visit_id: int, actor: str, reason: str, fee: int | None) -> dict:
        with self.lock:
            out = self.controller.approve_exit_hold(visit_id, actor=actor, reason=reason, fee=fee)
            self._after_guard_action(f"[Bảo vệ {actor}] {out.message}", "success" if out.accepted else "warn")
            return {"ok": out.accepted, "message": out.message, "visit_id": out.visit_id}

    def api_guard_reject(self, visit_id: int, actor: str, reason: str) -> dict:
        with self.lock:
            self.controller.reject_exit_hold(visit_id, actor=actor, reason=reason)
            self._after_guard_action(f"[Bảo vệ {actor}] Từ chối lượt chờ #{visit_id}: {reason or '—'}", "warn")
            return {"ok": True, "message": f"Đã từ chối lượt chờ #{visit_id} và giữ barie đóng."}

    def api_guard_correct_plate(self, visit_id: int, plate: str, actor: str, reason: str) -> dict:
        with self.lock:
            updated = self.controller.correct_hold_plate(visit_id, plate, actor=actor, reason=reason)
            self._after_guard_action(f"[Bảo vệ {actor}] Sửa biển lượt chờ #{visit_id} thành {updated.plate}.")
            return {"ok": True, "message": f"Đã sửa biển thành {updated.plate}.", "hold": self._exit_view(updated, time.time())}

    def api_guard_manual_open(self, actor: str, reason: str, plate: str) -> dict:
        with self.lock:
            if self.sim_u2 is not None:
                self.sim_u2.set_vehicle_sensors(front=True, barrier=False, past=False)
            out = self.controller.manual_open_exit(actor=actor, reason=reason, plate=plate)
            self._after_guard_action(f"[Bảo vệ {actor}] {out.message}", "warn")
            return {"ok": out.accepted, "message": out.message, "visit_id": out.visit_id}

    def api_guard_lost_ticket(self, in_visit_id: int, actor: str, identity_note: str) -> dict:
        with self.lock:
            if self.sim_u2 is not None:
                self.sim_u2.set_vehicle_sensors(front=True, barrier=False, past=False)
            out = self.controller.lost_ticket_exit(in_visit_id, actor=actor, identity_note=identity_note)
            fee = 0
            if out.accepted:
                v = self.store.get_visit(out.visit_id)
                fee = v.fee if v else 0
            self._after_guard_action(f"[Bảo vệ {actor}] Mất thẻ lượt vào #{in_visit_id}: {out.message}", "warn")
            return {"ok": out.accepted, "message": out.message, "visit_id": out.visit_id, "fee": fee}

    def api_shift_open(self, actor: str) -> dict:
        with self.lock:
            shift_id = self.store.open_shift(actor, time.time())
            return {"ok": True, "shift_id": shift_id}

    def api_shift_close(self, shift_id: int, counted_cash: int, note: str) -> dict:
        with self.lock:
            closed = self.store.close_shift(shift_id, counted_cash, note, time.time())
            self._add_log(
                "warn" if closed["discrepancy"] else "info",
                f"Kết ca #{shift_id} ({closed['actor']}): {closed['vehicle_count']} xe, "
                f"hệ thống {closed['system_cash']} đ, thực đếm {closed['counted_cash']} đ, lệch {closed['discrepancy']} đ.",
            )
            return {"ok": True, "shift": closed}

    def api_set_tariff(self, values: dict, actor: str) -> dict:
        with self.lock:
            before = self.store.get_tariff()
            after = self.store.set_tariff({k: int(v) for k, v in values.items()})
            changed = {k: (before[k], after[k]) for k in after if before[k] != after[k]}
            if changed:
                from parking_controller import EV_TARIFF_CHANGE

                self.store.add_event(
                    EV_TARIFF_CHANGE,
                    ts=time.time(),
                    actor=actor,
                    reason="Đổi bảng giá: " + "; ".join(f"{TARIFF_LABELS.get(k, k)} {a} → {b}" for k, (a, b) in changed.items()),
                )
            return {"ok": True, "tariff": after}

    def api_add_monthly_pass(self, plate: str, rfid_uid: str, owner: str, valid_days: int, actor: str = "") -> dict:
        cleaned = re.sub(r"[^A-Z0-9]", "", plate.upper())
        if valid_days <= 0:
            raise ValueError("Số ngày hiệu lực phải lớn hơn 0")
        with self.lock:
            pass_id = self.store.add_monthly_pass(cleaned, rfid_uid, owner, time.time() + valid_days * 86400)
            from parking_controller import EV_TARIFF_CHANGE

            self.store.add_event(
                EV_TARIFF_CHANGE,
                ts=time.time(),
                actor=actor,
                plate=cleaned,
                reason=f"Thêm vé tháng #{pass_id} ({owner or 'không tên'}, {valid_days} ngày)",
            )
            return {"ok": True, "pass_id": pass_id}

    def close(self) -> None:
        self.stop_event.set()
        self._poll_thread.join(timeout=1.0)
        self._cam_thread.join(timeout=1.0)
        with self.lock:
            if self._capture is not None:
                self._capture.release()
                self._capture = None
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.store.close()
        self.client.close()


def make_handler(app: ParkingWebApp):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:  # noqa: A002
            del format, args

        def _send_json(self, payload: dict, status: int = HTTPStatus.OK) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                return {}
            if length > 12 * 1024 * 1024:
                raise ValueError("Kích thước yêu cầu quá lớn (> 12 MB)")
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def _send_jpeg(self, jpeg: bytes | None) -> None:
            if jpeg is None:
                self.send_response(HTTPStatus.NOT_FOUND)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(jpeg)))
            self.end_headers()
            self.wfile.write(jpeg)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path
            query = {k: v[-1] for k, v in parse_qs(parsed.query).items()}
            if path == "/api/state":
                self._send_json(app.get_state())
                return
            if path == "/api/guard":
                self._send_json(app.get_guard_state(query.get("actor", "")))
                return
            if path == "/api/admin/summary":
                self._send_json(app.get_admin_summary(query.get("date", "")))
                return
            if path == "/api/visits":
                self._send_json(app.search_visits(query))
                return
            if path == "/api/events":
                with app.lock:
                    rows = app.store.list_events(
                        limit=min(500, int(query.get("limit", "100") or 100)),
                        kind=query.get("kind", ""),
                        actor=query.get("actor", ""),
                    )
                self._send_json({"ok": True, "events": rows})
                return
            if path == "/api/shifts":
                with app.lock:
                    rows = app.store.list_shifts(limit=min(200, int(query.get("limit", "50") or 50)))
                self._send_json({"ok": True, "shifts": rows})
                return
            if path == "/api/tariff":
                with app.lock:
                    self._send_json({"ok": True, "tariff": app.store.get_tariff()})
                return
            if path == "/api/monthly-passes":
                with app.lock:
                    self._send_json({"ok": True, "passes": app.store.list_monthly_passes()})
                return
            snap_match = re.fullmatch(r"/api/snapshot/(\d+)\.jpg", path)
            if snap_match:
                self._send_jpeg(app.get_snapshot(int(snap_match.group(1))))
                return
            if path == "/api/camera/frame":
                jpeg = app.get_latest_jpeg()
                if jpeg is None:
                    self.send_response(HTTPStatus.NO_CONTENT)
                    self.end_headers()
                    return
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(jpeg)))
                self.end_headers()
                self.wfile.write(jpeg)
                return

            use_react = (
                not getattr(app.args, "classic_ui", False)
                and (REACT_DIST_DIR / "index.html").is_file()
            )
            static_root = REACT_DIST_DIR if use_react else WEB_DIR
            rel = "index.html" if path in ("/", "") else path.lstrip("/")
            target = (static_root / rel).resolve()
            if not str(target).startswith(str(static_root.resolve())):
                self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
                return
            if not target.is_file():
                if use_react and "." not in Path(rel).name:
                    target = (static_root / "index.html").resolve()
                else:
                    self.send_error(HTTPStatus.NOT_FOUND, "Not Found")
                    return
            ctype, _ = mimetypes.guess_type(str(target))
            data = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8" if (ctype or "").startswith("text/") or ctype == "application/javascript" else (ctype or "application/octet-stream"))
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            try:
                body = self._read_json()
                if path == "/api/entry":
                    self._send_json(app.api_entry(str(body.get("plate", ""))))
                elif path == "/api/exit":
                    self._send_json(app.api_exit(str(body.get("plate", ""))))
                elif path == "/api/auth-mode":
                    self._send_json(app.api_auth_mode(str(body.get("auth_mode", ""))))
                elif path == "/api/visit/confirm-slot":
                    self._send_json(app.api_confirm_slot(int(body["visit_id"]), str(body["slot_name"])))
                elif path == "/api/visit/cancel":
                    self._send_json(app.api_cancel_visit(int(body["visit_id"])))
                elif path == "/api/device/clear-check":
                    self._send_json(app.api_clear_checks())
                elif path == "/api/camera/toggle":
                    self._send_json(
                        app.api_camera_toggle(
                            bool(body.get("enable", False)),
                            int(body.get("camera", 0)),
                            str(body.get("lane", "in")),
                            bool(body.get("auto_dispatch", True)),
                        )
                    )
                elif path == "/api/camera/sample":
                    if not SAMPLE_IMAGE.is_file():
                        self._send_json({"ok": False, "message": "Không tìm thấy bien_mau.png"}, HTTPStatus.NOT_FOUND)
                        return
                    self._send_json(
                        app.api_read_image_bytes(
                            SAMPLE_IMAGE.read_bytes(),
                            SAMPLE_IMAGE.name,
                            str(body.get("lane", "in")),
                            bool(body.get("auto_dispatch", True)),
                        )
                    )
                elif path == "/api/camera/upload":
                    data_url = str(body.get("data_url", ""))
                    if "," in data_url:
                        data_url = data_url.split(",", 1)[1]
                    raw_img = base64.b64decode(data_url)
                    self._send_json(
                        app.api_read_image_bytes(
                            raw_img,
                            str(body.get("filename", "anh_tai_len.jpg")),
                            str(body.get("lane", "in")),
                            bool(body.get("auto_dispatch", True)),
                        )
                    )
                elif path == "/api/sim/slot-toggle":
                    self._send_json(app.api_sim_slot_toggle(int(body["slot_id"]), str(body.get("kind", "occupied"))))
                elif path == "/api/sim/preset":
                    self._send_json(app.api_sim_preset(str(body.get("preset", ""))))
                elif path == "/api/sim/step":
                    self._send_json(app.api_sim_step(int(body["unit_id"]), str(body.get("action", ""))))
                elif path == "/api/sim/rfid":
                    self._send_json(app.api_sim_rfid(int(body["unit_id"]), str(body.get("uid", ""))))
                elif path == "/api/sim/config":
                    self._send_json(app.api_sim_config(body.get("auto_gate"), body.get("auto_park")))
                elif path == "/api/guard/approve":
                    fee = body.get("fee")
                    self._send_json(
                        app.api_guard_approve(
                            int(body["visit_id"]),
                            str(body.get("actor", "")),
                            str(body.get("reason", "")),
                            int(fee) if fee is not None else None,
                        )
                    )
                elif path == "/api/guard/reject":
                    self._send_json(
                        app.api_guard_reject(int(body["visit_id"]), str(body.get("actor", "")), str(body.get("reason", "")))
                    )
                elif path == "/api/guard/correct-plate":
                    self._send_json(
                        app.api_guard_correct_plate(
                            int(body["visit_id"]),
                            str(body.get("plate", "")),
                            str(body.get("actor", "")),
                            str(body.get("reason", "")),
                        )
                    )
                elif path == "/api/guard/manual-open":
                    self._send_json(
                        app.api_guard_manual_open(
                            str(body.get("actor", "")), str(body.get("reason", "")), str(body.get("plate", ""))
                        )
                    )
                elif path == "/api/guard/lost-ticket":
                    self._send_json(
                        app.api_guard_lost_ticket(
                            int(body["in_visit_id"]), str(body.get("actor", "")), str(body.get("identity_note", ""))
                        )
                    )
                elif path == "/api/shift/open":
                    self._send_json(app.api_shift_open(str(body.get("actor", ""))))
                elif path == "/api/shift/close":
                    self._send_json(
                        app.api_shift_close(
                            int(body["shift_id"]), int(body.get("counted_cash", 0)), str(body.get("note", ""))
                        )
                    )
                elif path == "/api/tariff":
                    app.check_admin(self.headers.get("X-Admin-Password", ""))
                    self._send_json(app.api_set_tariff(dict(body.get("tariff", {})), str(body.get("actor", ""))))
                elif path == "/api/monthly-pass/revoke":
                    app.check_admin(self.headers.get("X-Admin-Password", ""))
                    self._send_json(app.api_revoke_monthly_pass(int(body["pass_id"]), str(body.get("actor", ""))))
                elif path == "/api/monthly-pass":
                    app.check_admin(self.headers.get("X-Admin-Password", ""))
                    self._send_json(
                        app.api_add_monthly_pass(
                            str(body.get("plate", "")),
                            str(body.get("rfid_uid", "")),
                            str(body.get("owner", "")),
                            int(body.get("valid_days", 30)),
                            str(body.get("actor", "")),
                        )
                    )
                else:
                    self._send_json({"ok": False, "message": f"Không hỗ trợ endpoint {path}"}, HTTPStatus.NOT_FOUND)
            except PermissionError as exc:
                self._send_json({"ok": False, "message": str(exc)}, HTTPStatus.FORBIDDEN)
            except (KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:
                self._send_json({"ok": False, "message": f"Yêu cầu không hợp lệ: {exc}"}, HTTPStatus.BAD_REQUEST)
            except RuntimeError as exc:
                self._send_json({"ok": False, "message": str(exc)}, HTTPStatus.CONFLICT)

    return Handler


def main() -> None:
    is_arm_sbc = sys.platform.startswith("linux") and platform.machine().lower().startswith(("aarch64", "arm"))
    default_threads = 1 if is_arm_sbc else 2
    default_interval = 0.85 if is_arm_sbc else 0.40

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="0.0.0.0", help="Địa chỉ lắng nghe (mặc định 0.0.0.0 để mở từ điện thoại cùng Wi-Fi)")
    parser.add_argument("--http-port", type=int, default=8080, help="Cổng web HTTP (mặc định 8080)")
    parser.add_argument("--classic-ui", action="store_true", help="Luôn dùng giao diện SCADA web_ui thay vì bản build ParkHub React")
    parser.add_argument("--port", help="Cổng USB–RS-485 thật (ví dụ COM4 hoặc /dev/ttyUSB0). Bỏ trống để chạy TEST mô phỏng.")
    parser.add_argument("--db", type=Path, default=Path("bai_do_xe.sqlite3"), help="Tệp CSDL SQLite")
    parser.add_argument("--snapshot-dir", type=Path, default=DEFAULT_SNAPSHOT_DIR, help="Thư mục lưu ảnh lượt xe vào/ra")
    parser.add_argument(
        "--admin-password",
        default=os.environ.get("PARKHUB_ADMIN_PASSWORD", ""),
        help="Mật khẩu cho thao tác ghi của trang Quản lý (bảng giá, vé tháng). Bỏ trống = không khóa.",
    )
    parser.add_argument("--slot-mode", choices=("auto", "software", "esp32"), default="auto")
    parser.add_argument("--auth-mode", choices=("either", "combined"), default="either")
    parser.add_argument("--baud", type=int, default=19200)
    parser.add_argument("--serial-timeout", type=float, default=0.18)
    parser.add_argument("--poll-interval", type=float, default=0.20)
    parser.add_argument("--parking-timeout", type=float, default=45.0)
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--interval", type=float, default=default_interval)
    parser.add_argument("--threads", type=int, default=default_threads)
    parser.add_argument("--conf", type=float, default=0.35)
    parser.add_argument("--ocr-conf", type=float, default=0.40)
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=480)
    args = parser.parse_args()

    app = ParkingWebApp(args)
    server = ThreadingHTTPServer((args.host, args.http_port), make_handler(app))
    lan_ip = _local_lan_ip()
    print(f"Bàn điều hành Web đang chạy tại:", flush=True)
    print(f"  - Trên máy này       : http://127.0.0.1:{args.http_port}", flush=True)
    print(f"  - Trên điện thoại/LAN: http://{lan_ip}:{args.http_port}", flush=True)
    print("Nhấn Ctrl+C để dừng máy chủ.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        app.close()


if __name__ == "__main__":
    if os.name == "nt":
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    try:
        main()
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        sys.exit(f"Lỗi: {exc}")
