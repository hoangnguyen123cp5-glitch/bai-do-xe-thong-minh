"""Điều phối cổng bãi đỗ xe: kết nối nhận diện biển số với hai ESP32 qua Modbus RTU."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import platform
import sys
import threading
import time

from modbus_rtu import (
    ALL_SLOTS_MASK,
    ModbusRtuClient,
    SLOTS,
    SerialRtuTransport,
    SimulatedEsp32Unit,
    SimulatedRs485Bus,
    UNIT_ENTRANCE,
    UNIT_EXIT,
    format_led_text,
)
from parking_controller import ParkingController, ParkingStore


def _describe_snapshot(unit_name: str, snap, avail_count: int) -> str:
    line1, line2 = format_led_text(snap.led_shown, snap.slot_shown, avail_count)
    led_text = f"{line1} / {line2}" if line2 else line1
    return (
        f"[{unit_name}] ACK={snap.ack_seq} (RES={snap.result}) | "
        f"GATE={snap.gate_state} IN=0x{snap.gate_inputs:02X} | "
        f"ACTIVE={snap.active_visit} PASSED={snap.last_passed_visit} | "
        f"LED({snap.led_shown}, slot={snap.slot_shown}): \"{led_text}\""
    )


def run_demo(db_path: Path, image_path: Path | None) -> None:
    """Chạy kịch bản mẫu ô B2 (lượt 105, lệnh 41) và luồng xe ra trên bus RS-485 ảo."""
    plate = "30A12345"
    if image_path is not None:
        import cv2
        import numpy as np
        from nhan_dien import build_reader

        recognizer = build_reader(0.35, 0.40, 2)
        frame = cv2.imdecode(np.fromfile(image_path, dtype=np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError(f"Không đọc được ảnh {image_path}")
        _, status = recognizer.analyze(frame, single_image=True)
        print(f"Đọc ảnh {image_path.name}: {status}")
        for token in status.split("•"):
            cleaned = token.strip()
            if cleaned.isalnum() and len(cleaned) >= 7:
                plate = cleaned
                break

    # Khởi tạo A1 (bit 0), A2 (bit 1), B1 (bit 3) đang có xe -> OCCUPIED_MASK = 0x000B.
    initial_occupied = SLOTS[1].mask | SLOTS[2].mask | SLOTS[4].mask
    u1 = SimulatedEsp32Unit(UNIT_ENTRANCE, occupied_mask=initial_occupied, valid_mask=ALL_SLOTS_MASK)
    u2 = SimulatedEsp32Unit(UNIT_EXIT)
    bus = SimulatedRs485Bus([u1, u2])
    client = ModbusRtuClient(bus)
    store = ParkingStore(db_path)

    try:
        # Đặt bộ đếm để khớp đúng ví dụ trong tài liệu: lượt 105, lệnh mở số 41.
        store.set_next_visit_id_floor(105)
        store.set_next_cmd_seq_floor(UNIT_ENTRANCE, 40)
        u1.ack_seq = 39

        controller = ParkingController(client, store)
        controller.reconcile_startup()
        s1, _ = controller.poll_once()
        _, _, _, avail_mask, avail_count = controller.current_masks()
        print("\n1) Trạng thái ban đầu (A1, A2, B1 có xe):")
        print(f"   occupied=0x{u1.occupied_mask:04X}, valid=0x{u1.valid_mask:04X}, available=0x{avail_mask:04X}")
        if s1:
            print("  ", _describe_snapshot("ESP32 #01", s1, avail_count))

        # Xe dừng trước cổng vào, xác nhận biển và giữ ô B2 -> phát lệnh mở số 41.
        u1.set_vehicle_sensors(front=True, barrier=False, past=False)
        bus.frame_log.clear()
        outcome = controller.handle_entry_plate(plate)
        holding_u1 = client.read_holding_command(UNIT_ENTRANCE)
        s1 = controller.poll_unit(UNIT_ENTRANCE)
        _, _, res_mask, avail_mask, avail_count = controller.current_masks()
        print(f"\n2) Pi xác nhận biển {plate} -> giữ ô và gửi FC16 mở cổng:")
        print("  ", outcome.message)
        print(f"   FC16 holding words = {list(holding_u1.to_words())}")
        print(
            f"   occupied=0x{u1.occupied_mask:04X}, reserved=0x{res_mask:04X}, "
            f"available=0x{avail_mask:04X} (A3, B3)"
        )
        if s1:
            print("  ", _describe_snapshot("ESP32 #01 (đang nâng barie)", s1, avail_count))

        # Barie chạm hành trình mở hết -> LED chuyển sang RẼ PHẢI -> B2 / Ô THỨ 2.
        u1.finish_opening()
        s1 = controller.poll_unit(UNIT_ENTRANCE)
        print("\n3) Barie xác nhận mở hết:")
        if s1:
            print("  ", _describe_snapshot("ESP32 #01 (đã mở hết)", s1, avail_count))

        # Xe đi qua vùng chắn, chạm cảm biến sau cổng rồi thoát khỏi cổng -> ESP32 tự đóng và chốt LAST_PASSED_VISIT=105.
        u1.set_vehicle_sensors(front=False, barrier=True, past=False)
        u1.set_vehicle_sensors(front=False, barrier=True, past=True)
        u1.set_vehicle_sensors(front=False, barrier=False, past=False)
        u1.finish_closing()
        s1 = controller.poll_unit(UNIT_ENTRANCE)
        v105 = store.get_visit(outcome.visit_id)
        print("\n4) Xe đã qua cổng vào, barie đóng lại, vẫn giữ B2 khi xe đang đi vào bãi:")
        if s1:
            print("  ", _describe_snapshot("ESP32 #01 (sau khi xe qua)", s1, avail_count))
        if v105:
            print(f"   Lượt {v105.visit_id}: state={v105.state}, reserved={v105.reserved}, slot=B2")

        # Cảm biến B2 báo có xe ổn định -> cập nhật B2 có xe và xóa giữ chỗ trong cùng giao dịch.
        u1.set_slot_sensors(initial_occupied | SLOTS[5].mask, ALL_SLOTS_MASK)
        s1 = controller.poll_unit(UNIT_ENTRANCE)
        _, _, res_mask, avail_mask, avail_count = controller.current_masks()
        v105 = store.get_visit(outcome.visit_id)
        print("\n5) Cảm biến B2 báo có xe ổn định:")
        print(
            f"   occupied=0x{u1.occupied_mask:04X}, reserved=0x{res_mask:04X}, "
            f"available=0x{avail_mask:04X} (vẫn còn {avail_count} chỗ)"
        )
        if v105:
            print(f"   Lượt {v105.visit_id}: state={v105.state}, reserved={v105.reserved}")

        # Xe rời B2 ra cổng ra (thiết bị 02).
        u1.set_slot_sensors(initial_occupied, ALL_SLOTS_MASK)
        controller.poll_unit(UNIT_ENTRANCE)
        u2.set_vehicle_sensors(front=True, barrier=False, past=False)
        out_res = controller.handle_exit_plate(plate)
        u2.finish_opening()
        s2_open = controller.poll_unit(UNIT_EXIT)
        u2.set_vehicle_sensors(front=False, barrier=True, past=True)
        u2.set_vehicle_sensors(front=False, barrier=False, past=False)
        u2.finish_closing()
        s2_done = controller.poll_unit(UNIT_EXIT)
        _, _, _, _, avail_count = controller.current_masks()
        v105 = store.get_visit(outcome.visit_id)
        print("\n6) Xe rời B2 và qua cổng ra (ESP32 #02):")
        print("  ", out_res.message)
        if s2_open:
            print("  ", _describe_snapshot("ESP32 #02 (mở hết)", s2_open, avail_count))
        if s2_done:
            print("  ", _describe_snapshot("ESP32 #02 (đã đóng)", s2_done, avail_count))
        if v105:
            print(
                f"   Lượt vào {v105.visit_id} sau khi xe ra: state={v105.state}, "
                f"entry_time={'có' if v105.entry_time else 'chưa'}, "
                f"exit_time={'có' if v105.exit_time else 'chưa'}"
            )
    finally:
        store.close()
        client.close()


def _advance_simulated_hardware(u1: SimulatedEsp32Unit, u2: SimulatedEsp32Unit, store: ParkingStore) -> None:
    """Tự động mô phỏng chuyển động barie và xe đi vào ô khi chạy thử webcam với --simulate-bus."""
    for unit in (u1, u2):
        if unit.gate_state == 2:  # GATE_OPENING
            unit.finish_opening()
        elif unit.gate_state == 3 and unit.active_visit != 0:  # GATE_OPEN
            unit.set_vehicle_sensors(front=False, barrier=True, past=True)
            unit.set_vehicle_sensors(front=False, barrier=False, past=False)
        elif unit.gate_state == 4:  # GATE_CLOSING
            unit.finish_closing()

    # Nếu có lượt vừa qua cổng vào, mô phỏng xe đi vào ô đã giữ sau vài chu kỳ.
    for visit in store.list_visits(limit=10):
        if visit.direction == "IN" and visit.state == "PASSED_GATE" and visit.slot_id in SLOTS:
            u1.set_slot_sensors(u1.occupied_mask | SLOTS[visit.slot_id].mask, ALL_SLOTS_MASK)


def run_live(args: argparse.Namespace) -> None:
    """Chạy vòng quét Modbus RTU nền kết hợp đọc biển từ webcam USB."""
    from camera_ui import run_camera
    from nhan_dien import build_reader

    sim_units: tuple[SimulatedEsp32Unit, SimulatedEsp32Unit] | None = None
    if args.simulate_bus:
        u1 = SimulatedEsp32Unit(UNIT_ENTRANCE, occupied_mask=0, valid_mask=ALL_SLOTS_MASK)
        u2 = SimulatedEsp32Unit(UNIT_EXIT)
        transport = SimulatedRs485Bus([u1, u2])
        sim_units = (u1, u2)
        print("Đang dùng bus RS-485 mô phỏng (ESP32 #01 và #02 trong bộ nhớ).", flush=True)
    else:
        transport = SerialRtuTransport(args.port, baudrate=args.baud, timeout=args.serial_timeout)
        print(f"Đã mở cổng Modbus RTU {args.port} ({args.baud} baud, 8E1).", flush=True)

    client = ModbusRtuClient(transport)
    store = ParkingStore(args.db)
    resolved_slot_mode = (
        ("esp32" if args.simulate_bus else "software")
        if args.slot_mode == "auto"
        else args.slot_mode
    )
    controller = ParkingController(
        client,
        store,
        slot_mode=resolved_slot_mode,
        auth_mode=args.auth_mode,
    )
    lock = threading.RLock()
    stop_event = threading.Event()

    with lock:
        reconciled = controller.reconcile_startup()
        print(f"Kết quả đối soát khởi động: {reconciled}", flush=True)

    def poll_loop() -> None:
        while not stop_event.wait(args.poll_interval):
            with lock:
                if sim_units is not None:
                    _advance_simulated_hardware(sim_units[0], sim_units[1], store)
                controller.poll_once()

    poller = threading.Thread(target=poll_loop, name="modbus-poller", daemon=True)
    poller.start()

    recognizer = build_reader(args.conf, args.ocr_conf, args.threads)
    last_dispatched = ""

    def analyze_and_dispatch(frame):
        nonlocal last_dispatched
        annotated, cam_status = recognizer.analyze(frame)
        confirmed = recognizer.last_announced
        if not confirmed:
            last_dispatched = ""

        with lock:
            if args.lane == "in":
                reading_now = ("Đang đối chiếu" in cam_status) or ("Đã thấy biển" in cam_status)
                controller.set_reading_plate_indicator(reading_now)
            if confirmed and confirmed != last_dispatched:
                if sim_units is not None:
                    target = sim_units[0] if args.lane == "in" else sim_units[1]
                    target.set_vehicle_sensors(front=True, barrier=False, past=False)
                unit_id = UNIT_ENTRANCE if args.lane == "in" else UNIT_EXIT
                outcome = controller.handle_camera_plate(unit_id, confirmed)
                print(outcome.message, flush=True)
                last_dispatched = confirmed

            unit_id = UNIT_ENTRANCE if args.lane == "in" else UNIT_EXIT
            snap = controller.snapshots.get(unit_id)
            _, _, _, _, avail_count = controller.current_masks()
            if snap is not None:
                line1, _ = format_led_text(snap.led_shown, snap.slot_shown, avail_count)
                gate_info = f"LED: {line1}"
            else:
                gate_info = "LED: MẤT KẾT NỐI"

        return annotated, f"{cam_status}  |  {gate_info}"

    try:
        run_camera(
            args.camera,
            False,
            args.headless,
            args.interval,
            analyze_and_dispatch,
            args.width,
            args.height,
        )
    finally:
        stop_event.set()
        poller.join(timeout=1.5)
        store.close()
        client.close()


def main() -> None:
    is_arm_sbc = sys.platform.startswith("linux") and platform.machine().lower().startswith(("aarch64", "arm"))
    default_threads = 1 if is_arm_sbc else 2
    default_interval = 0.85 if is_arm_sbc else 0.35

    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="Chạy kịch bản mẫu giữ ô B2, mở cổng và xe ra")
    source.add_argument("--port", help="Cổng USB–RS-485 thật, ví dụ COM3 hoặc /dev/ttyUSB0")
    source.add_argument("--simulate-bus", action="store_true", help="Ghép webcam thật với bus ESP32 mô phỏng")

    parser.add_argument("--db", type=Path, default=Path("bai_do_xe.sqlite3"), help="Đường dẫn tệp SQLite")
    parser.add_argument("--image", type=Path, help="Ảnh biển số dùng kèm --demo (ví dụ bien_mau.png)")
    parser.add_argument("--lane", choices=("in", "out"), default="in", help="Vai trò webcam: cổng vào (in) hoặc ra (out)")
    parser.add_argument(
        "--slot-mode",
        choices=("auto", "software", "esp32"),
        default="auto",
        help="Nguồn trạng thái 6 ô: auto (mặc định software khi cắm cổng thật, esp32 khi mô phỏng)",
    )
    parser.add_argument(
        "--auth-mode",
        choices=("either", "combined"),
        default="either",
        help="either: thẻ RFID hoặc biển số đều mở; combined: bắt buộc quẹt thẻ RFID + khớp biển số",
    )
    parser.add_argument("--baud", type=int, default=19200, help="Tốc độ baud RS-485, mặc định 19200 (8E1)")
    parser.add_argument("--serial-timeout", type=float, default=0.18, help="Thời gian chờ phản hồi serial (giây)")
    parser.add_argument("--poll-interval", type=float, default=0.20, help="Chu kỳ đọc FC04 cho hai ESP32 (giây)")

    parser.add_argument("--camera", type=int, default=0, help="Chỉ số webcam USB")
    parser.add_argument("--headless", action="store_true", help="Chạy không cửa sổ (dùng qua SSH trên Pi 3B)")
    parser.add_argument("--interval", type=float, default=default_interval, help="Khoảng cách tối thiểu giữa hai lần OCR")
    parser.add_argument("--threads", type=int, default=default_threads, help="Số luồng CPU cho nhận diện biển (Pi 3B mặc định 1)")
    parser.add_argument("--conf", type=float, default=0.35, help="Ngưỡng phát hiện biển YOLOv8n")
    parser.add_argument("--ocr-conf", type=float, default=0.40, help="Ngưỡng tin cậy OCR")
    parser.add_argument("--width", type=int, default=640, help="Chiều rộng khung hình webcam")
    parser.add_argument("--height", type=int, default=480, help="Chiều cao khung hình webcam")
    args = parser.parse_args()

    if args.demo:
        demo_db = args.db if args.db != Path("bai_do_xe.sqlite3") else Path(":memory:")
        run_demo(demo_db, args.image)
        return
    run_live(args)


if __name__ == "__main__":
    if os.name == "nt":
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        sys.exit(f"Lỗi: {exc}")
