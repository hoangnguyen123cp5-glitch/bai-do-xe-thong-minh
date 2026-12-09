"""Kiểm thử giao thức Modbus RTU, mô phỏng ESP32 và bộ điều phối ô đỗ trên Pi."""

from __future__ import annotations

import importlib.util
import time
from pathlib import Path
import unittest

from modbus_rtu import (
    ALL_SLOTS_MASK,
    EXC_ILLEGAL_ADDRESS,
    GATE_CLOSED,
    GATE_OPEN,
    GATE_OPENING,
    HoldingCommand,
    LED_AVAILABLE,
    LED_EXIT_INVITE,
    LED_GATE_OPENING,
    LED_GUIDE_SLOT,
    LED_LOT_FULL,
    LED_WAIT_CHECK,
    LED_WAIT_SLOT,
    ModbusExceptionError,
    ModbusRtuClient,
    OP_OPEN_GATE,
    OP_UPDATE_LED,
    RESULT_ACCEPTED,
    RESULT_BUSY_OR_WRONG_VISIT,
    SLOTS,
    SLOT_PRIORITY,
    SimulatedEsp32Unit,
    SimulatedRs485Bus,
    UNIT_ENTRANCE,
    UNIT_EXIT,
    UNKNOWN_AVAILABLE_COUNT,
    build_fc16_request,
    choose_best_slot,
    compute_available_mask,
    format_led_text,
    parse_fc16_response,
)
from parking_controller import (
    ParkingController,
    ParkingStore,
    VISIT_CANCELLED,
    VISIT_CHECK_REQUIRED,
    VISIT_EXITED,
    VISIT_OPENING,
    VISIT_PARKED,
    VISIT_PASSED_GATE,
)


class Clock:
    def __init__(self, mono: float = 100.0, wall: float = 1_700_000_000.0):
        self.mono = mono
        self.wall = wall

    def advance(self, seconds: float) -> None:
        self.mono += seconds
        self.wall += seconds


class ModbusParkingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = Clock()
        self.store = ParkingStore(":memory:")

    def tearDown(self) -> None:
        self.store.close()

    def _make_system(self, occupied_mask: int = 0, valid_mask: int = ALL_SLOTS_MASK):
        u1 = SimulatedEsp32Unit(UNIT_ENTRANCE, occupied_mask=occupied_mask, valid_mask=valid_mask)
        u2 = SimulatedEsp32Unit(UNIT_EXIT)
        bus = SimulatedRs485Bus([u1, u2])
        client = ModbusRtuClient(bus)
        ctrl = ParkingController(
            client,
            self.store,
            time_fn=lambda: self.clock.mono,
            wall_time_fn=lambda: self.clock.wall,
        )
        return u1, u2, bus, client, ctrl

    def test_slot_priority_order(self) -> None:
        # Thứ tự ưu tiên chuẩn: A1 (1), B1 (4), A2 (2), B2 (5), A3 (3), B3 (6).
        self.assertEqual(SLOT_PRIORITY, (1, 4, 2, 5, 3, 6))
        remaining = ALL_SLOTS_MASK
        picked = []
        while remaining:
            slot_id = choose_best_slot(remaining)
            picked.append(slot_id)
            remaining &= ~SLOTS[slot_id].mask
        self.assertEqual([SLOTS[s].name for s in picked], ["A1", "B1", "A2", "B2", "A3", "B3"])

    def test_spec_example_b2_visit_105_seq_41(self) -> None:
        # A1 (bit 0), A2 (bit 1), B1 (bit 3) đang có xe -> OCCUPIED_MASK = 0x000B.
        occ_initial = SLOTS[1].mask | SLOTS[2].mask | SLOTS[4].mask
        self.assertEqual(occ_initial, 0x000B)
        u1, u2, _, client, ctrl = self._make_system(occupied_mask=occ_initial)

        self.store.set_next_visit_id_floor(105)
        self.store.set_next_cmd_seq_floor(UNIT_ENTRANCE, 40)
        u1.ack_seq = 39
        self.assertEqual(ctrl.reconcile_startup(), {1: True, 2: True})

        # Ban đầu còn 3 chỗ (B2, A3, B3), LED hiện "CÒN 3 CHỖ" (seq 40 là lệnh đồng bộ LED nền).
        s1 = ctrl.poll_unit(UNIT_ENTRANCE)
        assert s1 is not None
        self.assertEqual(s1.led_shown, LED_AVAILABLE)
        self.assertEqual(format_led_text(s1.led_shown, s1.slot_shown, 3)[0], "CÒN 3 CHỖ")

        # Lượt 105 tới cổng vào -> giữ B2 (mã 5), gửi lệnh mở số 41: [0, 41, 0, 105, 2, 2, 5, 2].
        u1.set_vehicle_sensors(front=True, barrier=False, past=False)
        res = ctrl.handle_entry_plate("30A12345")
        self.assertTrue(res.accepted)
        self.assertEqual((res.visit_id, res.slot_id), (105, 5))

        holding = client.read_holding_command(UNIT_ENTRANCE)
        self.assertEqual(list(holding.to_words()), [0, 41, 0, 105, 2, 2, 5, 2])

        # Khi barie đang nâng: ACK_SEQ=41, RESULT=1, GATE_STATE=2, LED hiện "ĐANG MỞ CỔNG" (mã 7, slot=0).
        s1 = ctrl.poll_unit(UNIT_ENTRANCE)
        assert s1 is not None
        self.assertEqual((s1.ack_seq, s1.result, s1.gate_state), (41, RESULT_ACCEPTED, GATE_OPENING))
        self.assertEqual((s1.led_shown, s1.slot_shown), (LED_GATE_OPENING, 0))

        # Khi mở hết: GATE_STATE=3, LED_SHOWN=2, SLOT_SHOWN=5 ("RẼ PHẢI → B2" / "Ô THỨ 2").
        u1.finish_opening()
        s1 = ctrl.poll_unit(UNIT_ENTRANCE)
        assert s1 is not None
        self.assertEqual((s1.gate_state, s1.led_shown, s1.slot_shown), (GATE_OPEN, LED_GUIDE_SLOT, 5))
        self.assertEqual(format_led_text(s1.led_shown, s1.slot_shown, 2), ("RẼ PHẢI → B2", "Ô THỨ 2"))

        # Xe đi qua cổng -> LAST_PASSED_VISIT=105, Pi giữ B2 (0x0010), available_mask=0x0024 (A3, B3).
        u1.set_vehicle_sensors(front=False, barrier=True, past=True)
        u1.set_vehicle_sensors(front=False, barrier=False, past=False)
        u1.finish_closing()
        s1 = ctrl.poll_unit(UNIT_ENTRANCE)
        assert s1 is not None
        self.assertEqual(s1.last_passed_visit, 105)
        _, occ_m, res_m, avail_m, avail_cnt = ctrl.current_masks()
        self.assertEqual((occ_m, res_m, avail_m, avail_cnt), (0x000B, 0x0010, 0x0024, 2))
        v105 = self.store.get_visit(105)
        assert v105 is not None
        self.assertEqual((v105.state, v105.reserved), (VISIT_PASSED_GATE, True))
        self.assertIsNotNone(v105.entry_time)

        # B2 có xe (0x001B) -> cập nhật có xe và xóa giữ B2 trong cùng giao dịch, available vẫn 0x0024.
        self.clock.advance(5.0)
        u1.set_slot_sensors(0x001B, ALL_SLOTS_MASK)
        ctrl.poll_unit(UNIT_ENTRANCE)
        _, occ_m, res_m, avail_m, avail_cnt = ctrl.current_masks()
        self.assertEqual((occ_m, res_m, avail_m, avail_cnt), (0x001B, 0x0000, 0x0024, 2))
        v105 = self.store.get_visit(105)
        assert v105 is not None
        self.assertEqual((v105.state, v105.reserved), (VISIT_PARKED, False))

        # Xe rời B2 -> B2 quay lại danh sách có thể cấp ngay, nhưng exit_time chưa ghi cho đến khi qua cổng ra.
        self.clock.advance(60.0)
        u1.set_slot_sensors(0x000B, ALL_SLOTS_MASK)
        ctrl.poll_unit(UNIT_ENTRANCE)
        _, _, _, avail_m, avail_cnt = ctrl.current_masks()
        self.assertEqual((avail_m, avail_cnt), (0x0034, 3))
        v105 = self.store.get_visit(105)
        assert v105 is not None
        self.assertIsNone(v105.exit_time)

        # Xe qua cổng ra (thiết bị 02) -> ghi exit_time và đóng lượt.
        u2.set_vehicle_sensors(front=True, barrier=False, past=False)
        out = ctrl.handle_exit_plate("30A12345")
        self.assertTrue(out.accepted)
        u2.finish_opening()
        s2 = ctrl.poll_unit(UNIT_EXIT)
        assert s2 is not None
        self.assertEqual((s2.occupied_mask, s2.valid_mask, s2.led_shown), (0, 0, LED_EXIT_INVITE))
        u2.set_vehicle_sensors(front=False, barrier=True, past=True)
        u2.set_vehicle_sensors(front=False, barrier=False, past=False)
        u2.finish_closing()
        ctrl.poll_unit(UNIT_EXIT)
        v105 = self.store.get_visit(105)
        assert v105 is not None
        self.assertEqual(v105.state, VISIT_EXITED)
        self.assertIsNotNone(v105.exit_time)

    def test_crc_and_partial_fc16_rejected(self) -> None:
        u1, _, bus, _, _ = self._make_system()
        # Khung hỏng CRC phải bị bỏ qua (im lặng trên đường RS-485).
        bad_frame = bytearray(build_fc16_request(UNIT_ENTRANCE, 0, [0, 1, 0, 1, 1, 0, 0, 6]))
        bad_frame[-1] ^= 0xFF
        self.assertEqual(bus.transceive(bytes(bad_frame), 8), b"")

        # Ghi thiếu thanh ghi (4 thay vì 8) phải báo ngoại lệ 0x02 và không kích hoạt cổng.
        partial = build_fc16_request(UNIT_ENTRANCE, 0, [0, 1, 0, 1])
        resp = bus.transceive(partial, 8)
        with self.assertRaises(ModbusExceptionError) as ctx:
            parse_fc16_response(UNIT_ENTRANCE, 0, 4, resp)
        self.assertEqual(ctx.exception.exception_code, EXC_ILLEGAL_ADDRESS)
        self.assertEqual(u1.gate_state, GATE_CLOSED)

    def test_cmd_seq_retry_idempotent_and_anti_duplicate_open(self) -> None:
        u1, _, _, client, _ = self._make_system()
        u1.set_vehicle_sensors(front=True, barrier=False, past=False)

        open_cmd = HoldingCommand(1, 50, OP_OPEN_GATE, LED_GUIDE_SLOT, 1, 5)
        client.write_command(UNIT_ENTRANCE, open_cmd)
        self.assertEqual(client.read_snapshot(UNIT_ENTRANCE).result, RESULT_ACCEPTED)

        # Gửi lại nguyên 8 word cùng CMD_SEQ=1 khi đang mở vẫn trả RESULT_ACCEPTED từ bộ đệm.
        client.write_command(UNIT_ENTRANCE, open_cmd)
        self.assertEqual(client.read_snapshot(UNIT_ENTRANCE).result, RESULT_ACCEPTED)

        # Cho xe qua và đóng cổng hoàn tất, gửi xen một lệnh LED (seq=2), rồi thử mở lại cùng VISIT_ID=50 (seq=3).
        u1.finish_opening()
        u1.set_vehicle_sensors(front=False, barrier=True, past=True)
        u1.set_vehicle_sensors(front=False, barrier=False, past=False)
        u1.finish_closing()
        client.write_command(UNIT_ENTRANCE, HoldingCommand(2, 0, OP_UPDATE_LED, LED_AVAILABLE, 0, 5))
        self.assertEqual(client.read_snapshot(UNIT_ENTRANCE).result, RESULT_ACCEPTED)

        client.write_command(UNIT_ENTRANCE, HoldingCommand(3, 50, OP_OPEN_GATE, LED_GUIDE_SLOT, 4, 5))
        snap = client.read_snapshot(UNIT_ENTRANCE)
        self.assertEqual(snap.ack_seq, 3)
        self.assertEqual(snap.result, RESULT_BUSY_OR_WRONG_VISIT)
        self.assertEqual(snap.gate_state, GATE_CLOSED)

    def test_reroute_while_vehicle_still_in_front_of_gate(self) -> None:
        # A1, A2, B1 đã có xe -> xe mới được cấp B2 (slot 5).
        occ = SLOTS[1].mask | SLOTS[2].mask | SLOTS[4].mask
        u1, _, _, _, ctrl = self._make_system(occupied_mask=occ)
        ctrl.reconcile_startup()

        u1.set_vehicle_sensors(front=True, barrier=False, past=False)
        res = ctrl.handle_entry_plate("59A12345")
        self.assertEqual(res.slot_id, 5)  # B2
        u1.finish_opening()
        ctrl.poll_unit(UNIT_ENTRANCE)

        # Khi xe vẫn đứng trước cổng, B2 bất ngờ bị xe khác chiếm -> Pi đổi sang A3 (slot 3) cùng mã lượt!
        u1.set_slot_sensors(occ | SLOTS[5].mask, ALL_SLOTS_MASK)
        ctrl.poll_unit(UNIT_ENTRANCE)  # Phát lệnh OP=1 cập nhật tuyến sang A3
        s1 = ctrl.poll_unit(UNIT_ENTRANCE)  # Xác nhận ACK của lệnh đổi đích
        assert s1 is not None
        self.assertEqual((s1.led_shown, s1.slot_shown), (LED_GUIDE_SLOT, 3))
        visit = self.store.get_visit(res.visit_id)
        assert visit is not None
        self.assertEqual((visit.slot_id, visit.state, visit.reserved), (3, VISIT_OPENING, True))

    def test_parking_timeout_marks_check_before_reallocating_slot(self) -> None:
        u1, _, _, _, ctrl = self._make_system(occupied_mask=0)
        ctrl.reconcile_startup()

        u1.set_vehicle_sensors(front=True, barrier=False, past=False)
        res = ctrl.handle_entry_plate("50LD04411")
        self.assertEqual(res.slot_id, 1)  # A1
        u1.finish_opening()
        u1.set_vehicle_sensors(front=False, barrier=True, past=True)
        u1.set_vehicle_sensors(front=False, barrier=False, past=False)
        u1.finish_closing()
        ctrl.poll_unit(UNIT_ENTRANCE)

        # Xe đã qua cổng nhưng sau 50 giây A1 vẫn trống -> đánh dấu CHECK_REQUIRED và giữ A1 đến khi kiểm tra.
        self.clock.advance(50.0)
        ctrl.poll_unit(UNIT_ENTRANCE)
        visit = self.store.get_visit(res.visit_id)
        assert visit is not None
        self.assertEqual((visit.state, visit.reserved), (VISIT_CHECK_REQUIRED, True))
        _, _, res_mask, _, _ = ctrl.current_masks()
        self.assertEqual(res_mask, SLOTS[1].mask)

        # Sau khi nhân viên kiểm tra và hủy giữ chỗ, A1 mới được cấp lại.
        ctrl.resolve_visit_check(res.visit_id, cancel=True)
        visit_after = self.store.get_visit(res.visit_id)
        assert visit_after is not None
        self.assertEqual((visit_after.state, visit_after.reserved), (VISIT_CANCELLED, False))
        self.assertEqual(self.store.get_reserved_mask(), 0)

    def test_idle_led_modes_full_wait_slot_and_comm_loss(self) -> None:
        # 1) Cả 6 cảm biến hợp lệ và đều có xe -> LED_LOT_FULL (3).
        u1, _, _, _, ctrl = self._make_system(occupied_mask=ALL_SLOTS_MASK, valid_mask=ALL_SLOTS_MASK)
        ctrl.reconcile_startup()
        self.assertEqual(ctrl.select_idle_entrance_led(), (LED_LOT_FULL, 0))

        # 2) 5 ô có xe + 1 ô còn lại đang được giữ -> LED_WAIT_SLOT (6, "CHỜ CẤP Ô").
        five_occ = ALL_SLOTS_MASK & ~SLOTS[6].mask  # Chỉ B3 còn trống vật lý
        u1.set_slot_sensors(five_occ, ALL_SLOTS_MASK)
        ctrl.poll_unit(UNIT_ENTRANCE)
        u1.set_vehicle_sensors(front=True, barrier=False, past=False)
        res = ctrl.handle_entry_plate("30A99999")
        self.assertEqual(res.slot_id, 6)  # Giữ nốt B3
        u1.finish_opening()
        u1.set_vehicle_sensors(front=False, barrier=True, past=True)
        u1.set_vehicle_sensors(front=False, barrier=False, past=False)
        u1.finish_closing()
        ctrl.poll_unit(UNIT_ENTRANCE)
        self.assertEqual(ctrl.select_idle_entrance_led(), (LED_WAIT_SLOT, 0))

        # 3) Mất liên lạc với thiết bị 01 -> dữ liệu 6 ô hết hiệu lực, AVAILABLE_COUNT = 0xFFFF.
        u1.online = False
        self.clock.advance(5.0)
        self.assertIsNone(ctrl.poll_unit(UNIT_ENTRANCE))
        self.assertEqual(ctrl.select_idle_entrance_led(), (LED_WAIT_CHECK, UNKNOWN_AVAILABLE_COUNT))

    def test_timeout_retries_exact_eight_words(self) -> None:
        u1, _, bus, _, ctrl = self._make_system(occupied_mask=0)
        ctrl.reconcile_startup()
        ctrl.poll_unit(UNIT_ENTRANCE)  # Xác nhận xong lệnh đồng bộ LED nền khởi động
        u1.set_vehicle_sensors(front=True, barrier=False, past=False)

        # Mô phỏng nhiễu RS-485 làm rơi đúng khung FC16 mở cổng đầu tiên (FC04 vẫn đọc được).
        orig_transceive = bus.transceive
        dropped_fc16: list[bytes] = []

        def drop_next_fc16(request: bytes, expected_len: int) -> bytes:
            if len(request) >= 2 and request[1] == 0x10 and not dropped_fc16:
                dropped_fc16.append(request)
                return b""
            return orig_transceive(request, expected_len)

        bus.transceive = drop_next_fc16  # type: ignore[method-assign]
        res = ctrl.handle_entry_plate("30A55555")
        bus.transceive = orig_transceive  # type: ignore[method-assign]

        self.assertTrue(res.accepted)
        self.assertEqual(len(dropped_fc16), 1)
        self.assertEqual(u1.active_visit, 0)  # ESP32 chưa nhận được lệnh mở lần đầu

        # Sau khi hết thời gian chờ (cmd_timeout_s), poll_unit tự gửi lại đúng khung FC16 8 thanh ghi cũ.
        self.clock.advance(1.0)
        bus.frame_log.clear()
        ctrl.poll_unit(UNIT_ENTRANCE)  # Gửi lại FC16
        tx_fc16 = [pkt for direction, pkt in bus.frame_log if direction == "TX" and pkt[1] == 0x10]
        self.assertEqual(tx_fc16, [dropped_fc16[0]])

        s1 = ctrl.poll_unit(UNIT_ENTRANCE)  # Đọc FC04 xác nhận ACK
        assert s1 is not None
        self.assertEqual((s1.result, s1.active_visit), (RESULT_ACCEPTED, res.visit_id))

    def test_startup_reconcile_holds_wait_check_on_unknown_visit(self) -> None:
        u1, _, _, _, ctrl = self._make_system(occupied_mask=0)
        u1.last_passed_visit = 999  # Lượt không tồn tại trong SQLite trên Pi
        status = ctrl.reconcile_startup()
        self.assertEqual(status[UNIT_ENTRANCE], False)
        s1 = ctrl.poll_unit(UNIT_ENTRANCE)
        assert s1 is not None
        self.assertEqual(s1.led_shown, LED_WAIT_CHECK)

        # Chặn cấp lượt mới cho đến khi nhân viên đối chiếu xong.
        blocked = ctrl.handle_entry_plate("30A11111")
        self.assertFalse(blocked.accepted)
        ctrl.clear_device_check(UNIT_ENTRANCE)
        u1.set_vehicle_sensors(front=True, barrier=False, past=False)
        ok = ctrl.handle_entry_plate("30A11111")
        self.assertTrue(ok.accepted)

    def test_pre_open_cancel_and_pre_open_slot_reassignment(self) -> None:
        occ = SLOTS[1].mask | SLOTS[2].mask | SLOTS[4].mask  # B2 là ưu tiên kế tiếp
        u1, _, _, _, ctrl = self._make_system(occupied_mask=occ)
        ctrl.reconcile_startup()

        # Giữ chỗ trước nhưng chưa phát lệnh mở (send_open=False), sau đó xe bỏ lượt -> trả ô.
        r1 = ctrl.handle_entry_plate("29A11111", send_open=False)
        self.assertEqual(r1.slot_id, 5)  # B2
        self.assertTrue(ctrl.cancel_visit_before_open(r1.visit_id))
        self.assertEqual(self.store.get_reserved_mask(), 0)

        # Lượt tiếp theo giữ B2 nhưng B2 bị chiếm trước khi gọi send_open -> tự chuyển sang A3 (slot 3).
        r2 = ctrl.handle_entry_plate("29A22222", send_open=False)
        self.assertEqual(r2.slot_id, 5)
        u1.set_slot_sensors(occ | SLOTS[5].mask, ALL_SLOTS_MASK)
        u1.set_vehicle_sensors(front=True, barrier=False, past=False)
        self.assertTrue(ctrl.send_open_for_reserved_visit(r2.visit_id))
        s1 = ctrl.poll_unit(UNIT_ENTRANCE)
        assert s1 is not None
        v2 = self.store.get_visit(r2.visit_id)
        assert v2 is not None
        self.assertEqual(v2.slot_id, 3)  # A3

    @unittest.skipUnless(importlib.util.find_spec("tkinter") is not None, "Máy không có tkinter (Pi chạy headless)")
    def test_guard_ui_helpers_and_slot_queries(self) -> None:
        from giao_dien_bao_ve import _extract_plate_from_status

        self.assertEqual(_extract_plate_from_status("Kết quả ảnh • 30A12345 • OCR 0.74  |  240 ms"), "30A12345")
        self.assertEqual(_extract_plate_from_status("Chưa thấy biển  |  12 ms"), "")

        occ = SLOTS[1].mask | SLOTS[4].mask  # A1, B1 có xe -> cấp kế tiếp A2 (slot 2)
        u1, _, _, _, ctrl = self._make_system(occupied_mask=occ)
        ctrl.reconcile_startup()
        u1.set_vehicle_sensors(front=True, barrier=False, past=False)
        res = ctrl.handle_entry_plate("30A67890")
        self.assertEqual(res.slot_id, 2)

        states = self.store.list_slot_states()
        holds = self.store.get_reserved_visits_by_slot()
        self.assertTrue(states[1].occupied and states[4].occupied)
        self.assertFalse(states[2].occupied)
        self.assertIn(2, holds)
        self.assertEqual(holds[2].plate, "30A67890")

    def test_rfid_combined_pairing_and_exit_mismatch_security_alert(self) -> None:
        # Chế độ phần cứng thật hiện tại: ESP32 #1 không gắn cảm biến 6 ô (local_slot_sensors=False),
        # Pi 3B quản lý 6 ô bằng phần mềm (slot_mode="software") và bắt buộc RFID + Biển số (auth_mode="combined").
        u1 = SimulatedEsp32Unit(UNIT_ENTRANCE, local_slot_sensors=False)
        u2 = SimulatedEsp32Unit(UNIT_EXIT)
        bus = SimulatedRs485Bus([u1, u2])
        client = ModbusRtuClient(bus)
        ctrl = ParkingController(
            client,
            self.store,
            slot_mode="software",
            auth_mode="combined",
            time_fn=lambda: self.clock.mono,
            wall_time_fn=lambda: self.clock.wall,
        )
        self.assertEqual(ctrl.reconcile_startup(), {1: True, 2: True})
        ctrl.poll_once()

        # 1) Khách quẹt thẻ RC522 tại cổng vào trước -> cổng chưa mở ngay, chuyển sang chờ camera đọc biển.
        u1.set_vehicle_sensors(front=True, barrier=False, past=False)
        u1.tap_rfid("A3:B1:4C:09")
        s1 = ctrl.poll_unit(UNIT_ENTRANCE)
        assert s1 is not None
        self.assertEqual((s1.rfid_seq, s1.rfid_uid, s1.active_visit), (1, "A3B14C09", 0))

        # 2) Camera cổng vào đọc được biển 30A12345 -> ghép với thẻ A3B14C09, cấp ô A1 và mở barie!
        in_out = ctrl.handle_camera_plate(UNIT_ENTRANCE, "30A12345")
        self.assertTrue(in_out.accepted)
        self.assertEqual(in_out.slot_id, 1)  # A1
        u1.finish_opening()
        u1.set_vehicle_sensors(front=False, barrier=True, past=True)
        u1.set_vehicle_sensors(front=False, barrier=False, past=False)
        u1.finish_closing()
        ctrl.poll_unit(UNIT_ENTRANCE)

        v_in = self.store.get_visit(in_out.visit_id)
        assert v_in is not None
        self.assertEqual((v_in.rfid_uid, v_in.state, v_in.reserved), ("A3B14C09", VISIT_PARKED, False))
        # Chặn cùng biển số hoặc cùng thẻ RFID vào lần 2 khi chưa ra khỏi bãi.
        self.assertFalse(ctrl.handle_entry_plate("30A12345").accepted)
        self.assertFalse(ctrl.handle_rfid_tap(UNIT_ENTRANCE, "A3B14C09").accepted)

        # 3) Tại cổng ra: quẹt đúng thẻ A3B14C09 nhưng xe ra mang biển KHÁC (29A99999) -> CHẶN & BÁO KIỂM TRA!
        u2.set_vehicle_sensors(front=True, barrier=False, past=False)
        u2.tap_rfid("A3B14C09")
        ctrl.poll_unit(UNIT_EXIT)
        mismatch = ctrl.handle_camera_plate(UNIT_EXIT, "29A99999")
        self.assertFalse(mismatch.accepted)
        self.assertEqual(mismatch.led_mode, LED_WAIT_CHECK)
        self.assertEqual(u2.active_visit, 0)
        # Chế độ LAI: xe lệch biển được giữ lại thành 1 lượt chờ bảo vệ xử lý.
        holds = self.store.list_exit_holds()
        self.assertEqual(len(holds), 1)
        self.assertTrue(holds[0].note.startswith("[LECH_BIEN]"))
        self.assertEqual(holds[0].link_visit_id, in_out.visit_id)

        # 4) Quẹt lại thẻ A3B14C09 + đúng biển 30A12345 -> mở cổng ra và trả lại ô A1 trống (6 chỗ)!
        u2.tap_rfid("A3B14C09")
        ctrl.poll_unit(UNIT_EXIT)
        ok_out = ctrl.handle_camera_plate(UNIT_EXIT, "30A12345")
        self.assertTrue(ok_out.accepted)
        u2.finish_opening()
        u2.set_vehicle_sensors(front=False, barrier=True, past=True)
        u2.set_vehicle_sensors(front=False, barrier=False, past=False)
        u2.finish_closing()
        ctrl.poll_unit(UNIT_EXIT)

        v_done = self.store.get_visit(in_out.visit_id)
        assert v_done is not None
        self.assertEqual(v_done.state, VISIT_EXITED)
        # Lượt chờ lệch biển cũ tự hủy khi lần đọc sau hợp lệ.
        self.assertEqual(len(self.store.list_exit_holds()), 0)
        _, occ_m, _, avail_m, avail_cnt = ctrl.current_masks()
        self.assertEqual((occ_m, avail_m, avail_cnt), (0, ALL_SLOTS_MASK, 6))

    def _software_system(self):
        u1 = SimulatedEsp32Unit(UNIT_ENTRANCE, local_slot_sensors=False)
        u2 = SimulatedEsp32Unit(UNIT_EXIT)
        ctrl = ParkingController(
            ModbusRtuClient(SimulatedRs485Bus([u1, u2])),
            self.store,
            slot_mode="software",
            time_fn=lambda: self.clock.mono,
            wall_time_fn=lambda: self.clock.wall,
        )
        self.assertEqual(ctrl.reconcile_startup(), {1: True, 2: True})
        ctrl.poll_once()
        return u1, u2, ctrl

    @staticmethod
    def _pass_gate(ctrl, unit, unit_id) -> None:
        unit.finish_opening()
        ctrl.poll_unit(unit_id)
        unit.set_vehicle_sensors(front=False, barrier=True, past=True)
        unit.set_vehicle_sensors(front=False, barrier=False, past=False)
        unit.finish_closing()
        ctrl.poll_unit(unit_id)

    def _park(self, ctrl, u1, plate: str) -> int:
        u1.set_vehicle_sensors(front=True, barrier=False, past=False)
        out = ctrl.handle_entry_plate(plate)
        self.assertTrue(out.accepted, out.message)
        self._pass_gate(ctrl, u1, UNIT_ENTRANCE)
        return out.visit_id

    def test_exit_hybrid_hold_fee_monthly_pass_and_shift(self) -> None:
        from parking_controller import (
            EV_EXIT_APPROVED,
            EV_LOST_TICKET,
            EV_MANUAL_OPEN,
            EV_PLATE_EDIT,
            EV_REJECT_EXIT,
            VISIT_CANCELLED,
        )

        u1, u2, ctrl = self._software_system()
        shift_id = self.store.open_shift("bv1", self.clock.wall)
        self.assertEqual(self.store.open_shift("bv1", self.clock.wall), shift_id)  # không mở trùng ca

        # 1) Khách lượt khớp lượt vào -> tự mở, tính phí 3 giờ = 5.000 + 1 giờ × 3.000 = 8.000 đ
        in_a = self._park(ctrl, u1, "30A12345")
        self.clock.advance(3 * 3600)
        u2.set_vehicle_sensors(front=True, barrier=False, past=False)
        out_a = ctrl.handle_exit_plate("30A12345")
        self.assertTrue(out_a.accepted, out_a.message)
        va = self.store.get_visit(out_a.visit_id)
        assert va is not None
        self.assertEqual((va.fee, va.customer_kind, va.link_visit_id), (8000, "VISITOR", in_a))
        self._pass_gate(ctrl, u2, UNIT_EXIT)
        self.assertEqual(self.store.get_visit(in_a).state, VISIT_EXITED)

        # 2) Biển lạ không có lượt vào -> GIỮ barie, không tạo trùng khi camera đọc lặp
        u2.set_vehicle_sensors(front=True, barrier=False, past=False)
        hold = ctrl.handle_exit_plate("51K00001")
        self.assertFalse(hold.accepted)
        self.assertEqual(u2.active_visit, 0)
        again = ctrl.handle_exit_plate("51K00001")
        self.assertEqual(again.visit_id, hold.visit_id)
        self.assertEqual(len(self.store.list_exit_holds()), 1)
        ctrl.poll_unit(UNIT_EXIT)
        self.assertEqual(ctrl.snapshots[UNIT_EXIT].led_shown, LED_WAIT_CHECK)
        with self.assertRaises(ValueError):
            ctrl.correct_hold_plate(hold.visit_id, "51K00002", actor="bv1", reason="")  # bắt buộc lý do
        fixed = ctrl.correct_hold_plate(hold.visit_id, "51K00002", actor="bv1", reason="OCR đọc nhầm số cuối")
        self.assertTrue(fixed.note.startswith("[KHONG_CO_LUOT_VAO]"))
        ctrl.reject_exit_hold(hold.visit_id, actor="bv1", reason="Không có giấy tờ")
        self.assertEqual(self.store.get_visit(hold.visit_id).state, VISIT_CANCELLED)
        self.assertEqual(self.store.list_exit_holds(), [])
        ctrl.poll_unit(UNIT_EXIT)
        ctrl.poll_unit(UNIT_EXIT)

        # 3) Vé tháng hết hạn -> giữ barie; bảo vệ thu phí lượt rồi duyệt cho qua
        in_b = self._park(ctrl, u1, "29A11111")
        self.store.add_monthly_pass("29A11111", "", "Nguyễn Văn B", self.clock.wall - 60)
        self.clock.advance(30 * 60)
        u2.set_vehicle_sensors(front=True, barrier=False, past=False)
        hold_b = ctrl.handle_exit_plate("29A11111")
        self.assertFalse(hold_b.accepted)
        hb = self.store.get_visit(hold_b.visit_id)
        assert hb is not None
        self.assertEqual((hb.customer_kind, hb.fee), ("MONTHLY_EXPIRED", 5000))
        ctrl.poll_unit(UNIT_EXIT)
        ok_b = ctrl.approve_exit_hold(hold_b.visit_id, actor="bv1", reason="Đã thu tiền lượt")
        self.assertTrue(ok_b.accepted, ok_b.message)
        self._pass_gate(ctrl, u2, UNIT_EXIT)
        self.assertEqual(self.store.get_visit(in_b).state, VISIT_EXITED)

        # 4) Vé tháng còn hạn -> tự mở, phí 0 đ
        in_c = self._park(ctrl, u1, "30G55555")
        self.store.add_monthly_pass("30G55555", "", "Trần C", self.clock.wall + 30 * 86400)
        self.clock.advance(5 * 3600)
        u2.set_vehicle_sensors(front=True, barrier=False, past=False)
        out_c = ctrl.handle_exit_plate("30G55555")
        self.assertTrue(out_c.accepted)
        self.assertEqual(self.store.get_visit(out_c.visit_id).fee, 0)
        self._pass_gate(ctrl, u2, UNIT_EXIT)

        # 5) Mất thẻ: phí gửi 1 giờ (5.000) + phạt 50.000 = 55.000 đ
        in_d = self._park(ctrl, u1, "30H77777")
        self.clock.advance(3600)
        with self.assertRaises(ValueError):
            ctrl.lost_ticket_exit(in_d, actor="bv1", identity_note=" ")
        lost = ctrl.lost_ticket_exit(in_d, actor="bv1", identity_note="CCCD 0010xxxx + đăng ký xe")
        self.assertTrue(lost.accepted, lost.message)
        self.assertEqual(self.store.get_visit(lost.visit_id).fee, 55000)
        self._pass_gate(ctrl, u2, UNIT_EXIT)
        self.assertEqual(self.store.get_visit(in_d).state, VISIT_EXITED)

        # 6) Mở thủ công khi không có xe chờ: bắt buộc lý do, không thu tiền
        with self.assertRaises(ValueError):
            ctrl.manual_open_exit(actor="bv1", reason="")
        manual = ctrl.manual_open_exit(actor="bv1", reason="Xe ưu tiên")
        self.assertTrue(manual.accepted, manual.message)
        self._pass_gate(ctrl, u2, UNIT_EXIT)

        kinds = [e["kind"] for e in self.store.list_events(limit=50)]
        for k in (EV_REJECT_EXIT, EV_PLATE_EDIT, EV_EXIT_APPROVED, EV_LOST_TICKET, EV_MANUAL_OPEN):
            self.assertIn(k, kinds)

        # 7) Kết ca: 5 lượt ra đã qua cổng; tiền hệ thống = 8.000 + 5.000 + 0 + 55.000 + 0
        closed = self.store.close_shift(shift_id, 60000, "Thiếu 8.000 đ", self.clock.wall)
        self.assertEqual((closed["vehicle_count"], closed["system_cash"], closed["discrepancy"]), (5, 68000, -8000))
        with self.assertRaises(ValueError):
            self.store.close_shift(shift_id, 0, "", self.clock.wall)

    def test_web_dashboard_server_and_api(self) -> None:
        from http.server import ThreadingHTTPServer
        import json
        import threading
        from types import SimpleNamespace
        from urllib.request import Request, urlopen
        from web_bao_ve import ParkingWebApp, make_handler

        args = SimpleNamespace(
            port=None,
            db=":memory:",
            slot_mode="auto",
            auth_mode="either",
            baud=19200,
            serial_timeout=0.18,
            poll_interval=0.10,
            parking_timeout=45.0,
            camera=0,
            interval=0.40,
            threads=1,
            conf=0.35,
            ocr_conf=0.40,
            width=640,
            height=480,
            classic_ui=True,  # Kiểm tra giao diện SCADA web_ui; bản React được kiểm tra ở test riêng
            snapshot_dir=None,
        )
        app = ParkingWebApp(args)
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app))
        port = server.server_address[1]
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            base = f"http://127.0.0.1:{port}"
            with urlopen(f"{base}/") as resp:
                self.assertEqual(resp.status, 200)
                html = resp.read()
                self.assertTrue(b"ParkHub" in html or b"Smart Parking OS" in html)
            with urlopen(f"{base}/style.css") as resp:
                self.assertEqual(resp.status, 200)
            with urlopen(f"{base}/app.js") as resp:
                self.assertEqual(resp.status, 200)

            def post(path: str, payload: dict) -> dict:
                req = Request(
                    f"{base}{path}",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(req) as r:
                    return json.loads(r.read().decode("utf-8"))

            self.assertTrue(post("/api/sim/preset", {"preset": "b2"})["ok"])
            entry = post("/api/entry", {"plate": "30A12345"})
            self.assertTrue(entry["ok"])
            self.assertEqual(entry["slot_id"], 5)  # B2

            with urlopen(f"{base}/api/state") as resp:
                state = json.loads(resp.read().decode("utf-8"))
            self.assertEqual(state["guided_slot"], 5)
            self.assertEqual(state["available_count"], 2)
            self.assertEqual(len(state["slots"]), 6)

            self.assertTrue(post("/api/auth-mode", {"auth_mode": "combined"})["ok"])
            self.assertTrue(post("/api/sim/rfid", {"unit_id": 1, "uid": "A3B14C09"})["ok"])
        finally:
            server.shutdown()
            server.server_close()
            app.close()

    def _start_web(self, classic_ui: bool, admin_password: str = ""):
        from http.server import ThreadingHTTPServer
        import tempfile
        import threading
        from types import SimpleNamespace
        from web_bao_ve import ParkingWebApp, make_handler

        tmp = tempfile.mkdtemp(prefix="parkhub_test_")
        args = SimpleNamespace(
            port=None, db=":memory:", slot_mode="auto", auth_mode="either", baud=19200,
            serial_timeout=0.18, poll_interval=0.05, parking_timeout=45.0, camera=0, interval=0.40,
            threads=1, conf=0.35, ocr_conf=0.40, width=640, height=480,
            classic_ui=classic_ui, snapshot_dir=tmp, admin_password=admin_password,
        )
        app = ParkingWebApp(args)
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app))
        threading.Thread(target=server.serve_forever, daemon=True).start()

        def stop() -> None:
            server.shutdown()
            server.server_close()
            app.close()

        return app, f"http://127.0.0.1:{server.server_address[1]}", stop

    @staticmethod
    def _http(base: str, path: str, payload: dict | None = None, headers: dict | None = None) -> tuple[int, dict]:
        import json
        from urllib.error import HTTPError
        from urllib.request import Request, urlopen

        req = Request(
            f"{base}{path}",
            data=json.dumps(payload).encode("utf-8") if payload is not None else None,
            headers={"Content-Type": "application/json", **(headers or {})},
            method="POST" if payload is not None else "GET",
        )
        try:
            with urlopen(req) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except HTTPError as exc:
            body = exc.read().decode("utf-8")
            return exc.code, (json.loads(body) if body.startswith("{") else {})

    def _wait_exit_idle(self, base: str) -> None:
        for _ in range(200):
            _, st = self._http(base, "/api/guard")
            if st["exit_gate"]["online"] and not st["exit_gate"]["busy"]:
                return
            time.sleep(0.05)
        self.fail("Cổng ra mô phỏng không trở về trạng thái rảnh")

    def test_guard_api_hold_reject_manual_open_and_shift(self) -> None:
        app, base, stop = self._start_web(classic_ui=True)
        try:
            # Mở ca, xe lạ ra -> bị giữ, /api/guard trả lượt chờ
            code, opened = self._http(base, "/api/shift/open", {"actor": "Bảo vệ A"})
            self.assertEqual(code, 200)
            shift_id = opened["shift_id"]
            code, out = self._http(base, "/api/exit", {"plate": "51K00001"})
            self.assertEqual(code, 200)
            self.assertFalse(out["ok"])
            _, st = self._http(base, "/api/guard?actor=B%E1%BA%A3o%20v%E1%BB%87%20A")
            self.assertEqual(len(st["holds"]), 1)
            hold = st["holds"][0]
            self.assertEqual((hold["hold_code"], hold["plate"], hold["customer_kind"]), ("KHONG_CO_LUOT_VAO", "51K00001", "UNKNOWN"))
            self.assertEqual(st["current"]["visit_id"], hold["visit_id"])
            self.assertEqual(st["shift"]["shift_id"], shift_id)

            # Thiếu tên bảo vệ -> 400; từ chối hợp lệ -> hết lượt chờ, có nhật ký
            code, _ = self._http(base, "/api/guard/reject", {"visit_id": hold["visit_id"], "actor": ""})
            self.assertEqual(code, 400)
            code, rej = self._http(base, "/api/guard/reject", {"visit_id": hold["visit_id"], "actor": "Bảo vệ A", "reason": "Không giấy tờ"})
            self.assertEqual((code, rej["ok"]), (200, True))
            _, st = self._http(base, "/api/guard")
            self.assertEqual(st["holds"], [])

            # Xe vào rồi ra hợp lệ -> tự mở (chế độ LAI)
            code, ent = self._http(base, "/api/entry", {"plate": "30A12345"})
            self.assertTrue(ent["ok"], ent)
            for _ in range(200):
                _, st = self._http(base, "/api/guard")
                if any(p["plate"] == "30A12345" for p in st["parked"]):
                    break
                time.sleep(0.05)
            self.assertTrue(any(p["plate"] == "30A12345" for p in st["parked"]))
            self._wait_exit_idle(base)
            code, out = self._http(base, "/api/exit", {"plate": "30A12345"})
            self.assertTrue(out["ok"], out)
            self._wait_exit_idle(base)

            # Mở thủ công bắt buộc lý do
            code, _ = self._http(base, "/api/guard/manual-open", {"actor": "Bảo vệ A", "reason": ""})
            self.assertEqual(code, 400)
            code, man = self._http(base, "/api/guard/manual-open", {"actor": "Bảo vệ A", "reason": "Xe ưu tiên"})
            self.assertTrue(man["ok"], man)
            self._wait_exit_idle(base)

            _, ev = self._http(base, "/api/events?limit=50")
            kinds = {e["kind"] for e in ev["events"]}
            self.assertTrue({"SHIFT_OPEN", "EXIT_HOLD", "REJECT_EXIT", "MANUAL_OPEN"} <= kinds, kinds)

            # Bảng giá: ghi nhật ký khi đổi; giá trị âm bị từ chối
            code, tar = self._http(base, "/api/tariff", {"tariff": {"base_fee": 6000}, "actor": "Quản lý"})
            self.assertEqual((code, tar["tariff"]["base_fee"]), (200, 6000))
            code, _ = self._http(base, "/api/tariff", {"tariff": {"base_fee": -1}})
            self.assertEqual(code, 400)

            # Kết ca: 2 xe đã ra (khách lượt + mở thủ công)
            code, closed = self._http(base, "/api/shift/close", {"shift_id": shift_id, "counted_cash": 5000, "note": ""})
            self.assertEqual(code, 200)
            self.assertEqual(closed["shift"]["vehicle_count"], 2)
            _, shifts = self._http(base, "/api/shifts")
            self.assertEqual(shifts["shifts"][0]["shift_id"], shift_id)

            # Ảnh lượt chưa có -> 404
            from urllib.error import HTTPError
            from urllib.request import urlopen
            with self.assertRaises(HTTPError) as ctx:
                urlopen(f"{base}/api/snapshot/999.jpg")
            self.assertEqual(ctx.exception.code, 404)
        finally:
            stop()

    def test_admin_summary_visit_search_and_password(self) -> None:
        app, base, stop = self._start_web(classic_ui=True, admin_password="ql123")
        try:
            code, ent = self._http(base, "/api/entry", {"plate": "30A12345"})
            self.assertTrue(ent["ok"], ent)
            for _ in range(200):
                _, st = self._http(base, "/api/guard")
                if any(p["plate"] == "30A12345" for p in st["parked"]):
                    break
                time.sleep(0.05)
            self._wait_exit_idle(base)
            _, out = self._http(base, "/api/exit", {"plate": "30A12345"})
            self.assertTrue(out["ok"], out)
            self._wait_exit_idle(base)
            for _ in range(100):
                _, summ = self._http(base, "/api/admin/summary")
                if summ["exits_today"] >= 1:
                    break
                time.sleep(0.05)
            self.assertEqual((summ["entries_today"], summ["exits_today"]), (1, 1))
            self.assertEqual(sum(h["entries"] for h in summ["hourly"]), 1)
            self.assertEqual(len(summ["slots"]), 6)
            self.assertTrue(summ["admin_protected"])

            _, found = self._http(base, "/api/visits?q=30A&direction=IN")
            self.assertEqual([v["plate"] for v in found["visits"]], ["30A12345"])
            _, none = self._http(base, "/api/visits?date=2001-01-01")
            self.assertEqual(none["visits"], [])

            # Thao tác ghi của quản lý cần mật khẩu khi máy chủ được cấu hình --admin-password
            code, _ = self._http(base, "/api/tariff", {"tariff": {"base_fee": 7000}})
            self.assertEqual(code, 403)
            code, tar = self._http(base, "/api/tariff", {"tariff": {"base_fee": 7000}}, {"X-Admin-Password": "ql123"})
            self.assertEqual((code, tar["tariff"]["base_fee"]), (200, 7000))
            code, mp = self._http(
                base, "/api/monthly-pass", {"plate": "30G-555.55", "owner": "Trần C", "valid_days": 30}, {"X-Admin-Password": "ql123"}
            )
            self.assertEqual(code, 200)
            code, _ = self._http(base, "/api/monthly-pass/revoke", {"pass_id": mp["pass_id"]}, {"X-Admin-Password": "ql123"})
            self.assertEqual(code, 200)
            _, passes = self._http(base, "/api/monthly-passes")
            self.assertEqual(passes["passes"][0]["plate"], "30G55555")
            self.assertLessEqual(passes["passes"][0]["valid_until"], time.time())
        finally:
            stop()

    @unittest.skipUnless(
        (Path(__file__).resolve().parent.parent / "parkhub-web" / "dist" / "index.html").is_file(),
        "Chưa build parkhub-web/dist",
    )
    def test_react_dist_is_served(self) -> None:
        from urllib.request import urlopen

        app, base, stop = self._start_web(classic_ui=False)
        try:
            with urlopen(f"{base}/") as resp:
                html = resp.read()
            self.assertIn(b'<div id="root">', html)
            with urlopen(f"{base}/guard") as resp:  # route của SPA trả về index.html
                self.assertIn(b'<div id="root">', resp.read())
        finally:
            stop()


if __name__ == "__main__":
    unittest.main()
