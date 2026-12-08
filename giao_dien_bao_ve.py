"""Bàn điều hành Tkinter dành cho bảo vệ bãi đỗ xe 6 ô (Modbus RTU + Camera OCR)."""

from __future__ import annotations

import argparse
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import datetime
import os
from pathlib import Path
import platform
import re
import sys
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import cv2
import numpy as np
from PIL import Image, ImageTk

from camera_ui import _open_camera
from modbus_rtu import (
    ALL_SLOTS_MASK,
    GATE_CLOSED,
    GATE_CLOSING,
    GATE_FAULT,
    GATE_OPEN,
    GATE_OPENING,
    IN_BARRIER_ZONE,
    IN_CLOSED_LIMIT,
    IN_FRONT_SENSOR,
    IN_OPEN_LIMIT,
    IN_PAST_SENSOR,
    InputSnapshot,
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
from parking_controller import (
    ParkingController,
    ParkingStore,
    VISIT_CHECK_REQUIRED,
    VISIT_PARKED,
    VISIT_PASSED_GATE,
    VISIT_RESERVED,
    VisitRecord,
)


PROJECT_DIR = Path(__file__).resolve().parent
SAMPLE_IMAGE = PROJECT_DIR / "bien_mau.png"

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

VISIT_STATE_LABELS = {
    "RESERVED": "Đã giữ ô",
    "OPENING": "Đang mở vào",
    "PASSED_GATE": "Đang vào ô",
    "PARKED": "Đang đỗ",
    "EXIT_OPENING": "Đang mở ra",
    "EXITED": "Đã ra",
    "CANCELLED": "Đã hủy",
    "CHECK_REQUIRED": "CẦN KIỂM TRA",
}


def _fmt_time(ts: float | None) -> str:
    if ts is None:
        return "—"
    return datetime.fromtimestamp(ts).strftime("%H:%M:%S")


def _extract_plate_from_status(status: str) -> str:
    """Tách chuỗi biển số hợp lệ từ dòng trạng thái của PlateReader.analyze()."""
    parts = [p.strip() for p in status.split("•")]
    if len(parts) >= 2:
        candidate = re.sub(r"[^A-Z0-9]", "", parts[1].upper())
        if 7 <= len(candidate) <= 9:
            return candidate
    return ""


class GuardConsoleApp:
    """Giao diện trực quan giám sát 6 ô đỗ, 2 cổng Modbus RTU và thao tác bảo vệ."""

    # Tọa độ 6 ô trên sơ đồ Canvas (400 x 350), nhìn từ cổng vào phía dưới lên.
    SLOT_RECTS: dict[int, tuple[int, int, int, int]] = {
        3: (20, 44, 152, 118),   # A3: trái, hàng 3
        2: (20, 134, 152, 208),  # A2: trái, hàng 2
        1: (20, 224, 152, 298),  # A1: trái, hàng 1 (gần cổng nhất)
        6: (248, 44, 380, 118),  # B3: phải, hàng 3
        5: (248, 134, 380, 208), # B2: phải, hàng 2
        4: (248, 224, 380, 298), # B1: phải, hàng 1 (gần cổng nhất)
    }

    def __init__(self, root: tk.Tk, args: argparse.Namespace):
        self.root = root
        self.args = args
        self.root.title("Bàn Điều Hành Bảo Vệ — Bãi Đỗ Xe 6 Ô (Modbus RTU)")
        self.root.geometry("1340x830")
        self.root.minsize(1160, 730)
        self.root.configure(bg="#f1f5f9")

        # Khởi tạo kết nối Modbus RTU (mô phỏng mặc định để test hoặc cổng thật).
        self.sim_u1: SimulatedEsp32Unit | None = None
        self.sim_u2: SimulatedEsp32Unit | None = None
        if args.port:
            transport = SerialRtuTransport(args.port, baudrate=args.baud, timeout=args.serial_timeout)
            self.bus_label_text = f"RS-485 thật: {args.port} ({args.baud} 8E1)"
        else:
            self.sim_u1 = SimulatedEsp32Unit(UNIT_ENTRANCE, occupied_mask=0, valid_mask=ALL_SLOTS_MASK)
            self.sim_u2 = SimulatedEsp32Unit(UNIT_EXIT)
            transport = SimulatedRs485Bus([self.sim_u1, self.sim_u2])
            self.bus_label_text = "Chế độ TEST: Bus RS-485 & 2×ESP32 mô phỏng"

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

        # Luồng nền nạp YOLOv8n + EasyOCR và xử lý ảnh để giao diện không bị đơ.
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="ocr-worker")
        self.recognizer = None
        self.recognizer_future: Future | None = None
        self.ocr_future: Future | None = None
        self._pending_single_image = False

        # Trạng thái webcam trực tiếp
        self.capture = None
        self.camera_running = False
        self.last_live_dispatched = ""
        self.next_ocr_at = 0.0
        self.preview_photo = None

        # Bộ hẹn giờ chuyển bước tự động khi mô phỏng phần cứng
        self._sim_gate_stage_Key: dict[int, tuple[int, int]] = {}
        self._sim_gate_stage_since: dict[int, float] = {}
        self._sim_park_due: dict[int, float] = {}
        self._seen_event_count = 0
        self.selected_visit_id: int | None = None
        self._closed = False
        self._poll_after_id: str | None = None
        self._cam_after_id: str | None = None

        self._configure_styles()
        self._build_layout()
        self._render_placeholder_image("Chưa bật camera\nBấm 'Thử biển mẫu', 'Chọn ảnh...' hoặc 'Bật Camera'")

        reconciled = self.controller.reconcile_startup()
        self._append_ui_log(
            f"Khởi động hoàn tất ({self.bus_label_text}). Đối soát ESP32: "
            f"#01={'OK' if reconciled.get(1) else 'CHỜ KT'}, #02={'OK' if reconciled.get(2) else 'CHỜ KT'}."
        )
        self.controller.poll_once()
        self._refresh_all_views()

        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(300, lambda: self.root.attributes("-topmost", False))
        self._schedule_poll()
        self._schedule_camera_tick()

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Treeview", rowheight=25, font=("Segoe UI", 9))
        style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))

    def _build_layout(self) -> None:
        # 1. Thanh tiêu đề trên cùng
        header = tk.Frame(self.root, bg="#0f172a", padx=14, pady=9)
        header.pack(fill=tk.X)

        tk.Label(
            header,
            text="BÀN ĐIỀU HÀNH BẢO VỆ — BÃI ĐỖ XE 6 Ô (A1–A3, B1–B3)",
            fg="white",
            bg="#0f172a",
            font=("Segoe UI", 13, "bold"),
        ).pack(side=tk.LEFT)

        self.lbl_avail_badge = tk.Label(
            header,
            text="Còn cấp được: -- / 6",
            fg="#ecfdf5",
            bg="#059669",
            font=("Segoe UI", 11, "bold"),
            padx=12,
            pady=3,
        )
        self.lbl_avail_badge.pack(side=tk.RIGHT, padx=(10, 0))

        tk.Label(
            header,
            text=self.bus_label_text,
            fg="#cbd5e1",
            bg="#1e293b",
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=4,
        ).pack(side=tk.RIGHT)

        # 2. Vùng chính 3 cột
        upper = tk.Frame(self.root, bg="#f1f5f9", padx=10, pady=8)
        upper.pack(fill=tk.BOTH, expand=False)
        upper.grid_columnconfigure(0, weight=11)
        upper.grid_columnconfigure(1, weight=12)
        upper.grid_columnconfigure(2, weight=13)

        self._build_left_column(upper)
        self._build_center_map(upper)
        self._build_right_column(upper)

        # 3. Vùng dưới: Bảng danh sách lượt xe & Nhật ký sự kiện
        lower = tk.Frame(self.root, bg="#f1f5f9")
        lower.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))
        lower.grid_columnconfigure(0, weight=3)
        lower.grid_columnconfigure(1, weight=2)
        lower.grid_rowconfigure(0, weight=1)

        self._build_visits_table(lower)
        self._build_event_log(lower)

    def _build_left_column(self, parent: tk.Frame) -> None:
        col = tk.Frame(parent, bg="#f1f5f9")
        col.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        # Khung Camera & Ảnh thử
        cam_box = tk.LabelFrame(
            col, text=" 1. Camera & Nhận diện biển số ", bg="white", fg="#0f172a",
            font=("Segoe UI", 10, "bold"), padx=8, pady=6,
        )
        cam_box.pack(fill=tk.X)

        bar1 = tk.Frame(cam_box, bg="white")
        bar1.pack(fill=tk.X, pady=(0, 5))

        tk.Label(bar1, text="Cam:", bg="white", font=("Segoe UI", 9)).pack(side=tk.LEFT)
        self.var_cam_idx = tk.IntVar(value=self.args.camera)
        ttk.Combobox(
            bar1, textvariable=self.var_cam_idx, values=(0, 1, 2), width=3, state="readonly"
        ).pack(side=tk.LEFT, padx=(3, 8))

        tk.Label(bar1, text="Gắn tại:", bg="white", font=("Segoe UI", 9)).pack(side=tk.LEFT)
        self.var_cam_lane = tk.StringVar(value="Cổng vào")
        ttk.Combobox(
            bar1, textvariable=self.var_cam_lane, values=("Cổng vào", "Cổng ra"), width=9, state="readonly"
        ).pack(side=tk.LEFT, padx=(3, 8))

        self.btn_cam_toggle = tk.Button(
            bar1, text="Bật Camera", command=self.toggle_camera,
            bg="#2563eb", fg="white", relief=tk.FLAT, font=("Segoe UI", 9, "bold"), padx=8, pady=2,
        )
        self.btn_cam_toggle.pack(side=tk.LEFT, padx=(0, 5))

        bar2 = tk.Frame(cam_box, bg="white")
        bar2.pack(fill=tk.X, pady=(0, 5))

        tk.Button(
            bar2, text="Thử biển mẫu (30A)", command=self.test_sample_image,
            bg="#e2e8f0", fg="#0f172a", relief=tk.FLAT, font=("Segoe UI", 9), padx=7, pady=2,
        ).pack(side=tk.LEFT, padx=(0, 5))

        tk.Button(
            bar2, text="Chọn ảnh xe...", command=self.pick_and_read_image,
            bg="#e2e8f0", fg="#0f172a", relief=tk.FLAT, font=("Segoe UI", 9), padx=7, pady=2,
        ).pack(side=tk.LEFT, padx=(0, 8))

        self.var_auto_dispatch_ocr = tk.BooleanVar(value=True)
        tk.Checkbutton(
            bar2, text="Tự mở cổng khi đọc ra biển", variable=self.var_auto_dispatch_ocr,
            bg="white", font=("Segoe UI", 9),
        ).pack(side=tk.LEFT)

        self.lbl_preview = tk.Label(cam_box, bg="#1e293b", width=360, height=205)
        self.lbl_preview.pack(pady=2)

        self.lbl_ocr_status = tk.Label(
            cam_box, text="OCR: Sẵn sàng (mô hình sẽ tự nạp khi đọc ảnh/camera)",
            bg="white", fg="#334155", font=("Segoe UI", 9), anchor="w",
        )
        self.lbl_ocr_status.pack(fill=tk.X, pady=(3, 0))

        # Khung Điều khiển thủ công cho bảo vệ
        op_box = tk.LabelFrame(
            col, text=" 2. Thao tác Bảo vệ (Nhập tay / Xử lý ngoại lệ) ", bg="white", fg="#0f172a",
            font=("Segoe UI", 10, "bold"), padx=8, pady=6,
        )
        op_box.pack(fill=tk.X, pady=(8, 0))

        entry_row = tk.Frame(op_box, bg="white")
        entry_row.pack(fill=tk.X, pady=(0, 6))
        tk.Label(entry_row, text="Biển số:", bg="white", font=("Segoe UI", 10, "bold")).pack(side=tk.LEFT)
        self.var_plate_input = tk.StringVar(value="30A12345")
        self.ent_plate = tk.Entry(
            entry_row, textvariable=self.var_plate_input, font=("Consolas", 13, "bold"),
            width=13, bg="#f8fafc", fg="#0f172a",
        )
        self.ent_plate.pack(side=tk.LEFT, padx=6)

        tk.Button(
            entry_row, text="Cấp ô & Mở Cổng Vào", command=self.manual_entry_dispatch,
            bg="#1d4ed8", fg="white", relief=tk.FLAT, font=("Segoe UI", 9, "bold"), padx=9, pady=4,
        ).pack(side=tk.LEFT, padx=(0, 5))

        tk.Button(
            entry_row, text="Mở Cổng Ra", command=self.manual_exit_dispatch,
            bg="#0f766e", fg="white", relief=tk.FLAT, font=("Segoe UI", 9, "bold"), padx=9, pady=4,
        ).pack(side=tk.LEFT)

        auth_row = tk.Frame(op_box, bg="white")
        auth_row.pack(fill=tk.X, pady=(0, 4))
        tk.Label(auth_row, text="Chế độ mở cổng:", bg="white", font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT)
        self.var_auth_label = tk.StringVar(
            value="Bắt buộc Thẻ RFID + Biển số" if self.args.auth_mode == "combined" else "Linh hoạt (RFID hoặc Biển số)"
        )
        auth_cb = ttk.Combobox(
            auth_row,
            textvariable=self.var_auth_label,
            values=("Linh hoạt (RFID hoặc Biển số)", "Bắt buộc Thẻ RFID + Biển số"),
            width=28,
            state="readonly",
        )
        auth_cb.pack(side=tk.LEFT, padx=(5, 0))
        auth_cb.bind("<<ComboboxSelected>>", self._on_auth_mode_changed)

        # Khu vực xử lý lượt cần kiểm tra
        chk_sep = ttk.Separator(op_box, orient=tk.HORIZONTAL)
        chk_sep.pack(fill=tk.X, pady=5)

        self.lbl_selected_visit = tk.Label(
            op_box,
            text="Đang chọn: (Bấm chọn 1 lượt trong bảng dưới nếu cần xác nhận đỗ lệch / hủy giữ ô)",
            bg="white", fg="#475569", font=("Segoe UI", 8), anchor="w",
        )
        self.lbl_selected_visit.pack(fill=tk.X, pady=(0, 4))

        fix_row = tk.Frame(op_box, bg="white")
        fix_row.pack(fill=tk.X)
        tk.Label(fix_row, text="Ô thực tế:", bg="white", font=("Segoe UI", 9)).pack(side=tk.LEFT)
        self.var_fix_slot = tk.StringVar(value="B2")
        ttk.Combobox(
            fix_row, textvariable=self.var_fix_slot, values=("A1", "A2", "A3", "B1", "B2", "B3"),
            width=4, state="readonly",
        ).pack(side=tk.LEFT, padx=(4, 6))

        tk.Button(
            fix_row, text="Xác nhận đỗ ô này", command=self.operator_confirm_slot,
            bg="#d97706", fg="white", relief=tk.FLAT, font=("Segoe UI", 8, "bold"), padx=7, pady=3,
        ).pack(side=tk.LEFT, padx=(0, 5))

        tk.Button(
            fix_row, text="Hủy lượt / Trả ô giữ", command=self.operator_cancel_visit,
            bg="#dc2626", fg="white", relief=tk.FLAT, font=("Segoe UI", 8, "bold"), padx=7, pady=3,
        ).pack(side=tk.LEFT, padx=(0, 5))

        tk.Button(
            fix_row, text="Xóa Chờ KT #01/#02", command=self.operator_clear_device_checks,
            bg="#475569", fg="white", relief=tk.FLAT, font=("Segoe UI", 8, "bold"), padx=7, pady=3,
        ).pack(side=tk.LEFT)

    def _build_center_map(self, parent: tk.Frame) -> None:
        box = tk.LabelFrame(
            parent, text=" 3. Sơ đồ Mặt bằng 6 Ô Đỗ & Lộ trình Chỉ dẫn ", bg="white", fg="#0f172a",
            font=("Segoe UI", 10, "bold"), padx=8, pady=6,
        )
        box.grid(row=0, column=1, sticky="nsew", padx=6)

        self.map_canvas = tk.Canvas(box, width=400, height=350, bg="white", highlightthickness=0)
        self.map_canvas.pack()

        if self.sim_u1 is not None:
            self.map_canvas.bind("<Button-1>", self._on_map_left_click)
            self.map_canvas.bind("<Button-3>", self._on_map_right_click)
            hint = "Mẹo TEST: Click chuột trái vào ô để bật/tắt 'Có xe', chuột phải để giả lập 'Lỗi cảm biến'."
        else:
            hint = "Màu xanh lá: Trống | Xanh dương: Đang giữ cho xe | Xám: Đã có xe | Vàng: Cần kiểm tra."

        tk.Label(box, text=hint, bg="white", fg="#475569", font=("Segoe UI", 8), wraplength=390).pack(
            pady=(4, 0)
        )

    def _build_right_column(self, parent: tk.Frame) -> None:
        col = tk.Frame(parent, bg="#f1f5f9")
        col.grid(row=0, column=2, sticky="nsew", padx=(6, 0))

        # Cụm hiển thị LED & trạng thái Cổng Vào (#01) và Cổng Ra (#02)
        gates_box = tk.LabelFrame(
            col, text=" 4. Bảng LED & Trạng thái 2 Cổng Modbus RTU ", bg="white", fg="#0f172a",
            font=("Segoe UI", 10, "bold"), padx=8, pady=6,
        )
        gates_box.pack(fill=tk.X)

        self.gate_widgets: dict[int, dict[str, tk.Widget]] = {}
        for idx, (uid, title) in enumerate(((UNIT_ENTRANCE, "CỔNG VÀO — ESP32 #01"), (UNIT_EXIT, "CỔNG RA — ESP32 #02"))):
            if idx > 0:
                ttk.Separator(gates_box, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=6)
            gframe = tk.Frame(gates_box, bg="white")
            gframe.pack(fill=tk.X)

            top_line = tk.Frame(gframe, bg="white")
            top_line.pack(fill=tk.X)
            tk.Label(top_line, text=title, bg="white", fg="#0f172a", font=("Segoe UI", 9, "bold")).pack(
                side=tk.LEFT
            )
            lbl_barie = tk.Label(
                top_line, text="Barie: --", bg="#e2e8f0", fg="#0f172a",
                font=("Segoe UI", 8, "bold"), padx=7, pady=1,
            )
            lbl_barie.pack(side=tk.RIGHT)

            # Hộp mô phỏng bảng LED thực địa
            led_panel = tk.Frame(gframe, bg="#1b2d3e", padx=10, pady=5)
            led_panel.pack(fill=tk.X, pady=4)
            lbl_led1 = tk.Label(
                led_panel, text="ĐANG KẾT NỐI...", bg="#1b2d3e", fg="#f8fafc",
                font=("Segoe UI", 12, "bold"), anchor="w",
            )
            lbl_led1.pack(fill=tk.X)
            lbl_led2 = tk.Label(
                led_panel, text="", bg="#1b2d3e", fg="#93c5fd",
                font=("Segoe UI", 9, "bold"), anchor="w",
            )
            lbl_led2.pack(fill=tk.X)

            lbl_regs = tk.Label(
                gframe, text="ACK=0 | ACTIVE=0 | PASSED=0", bg="white", fg="#475569",
                font=("Consolas", 8), anchor="w",
            )
            lbl_regs.pack(fill=tk.X)

            # 5 đèn cảm biến cổng
            sens_row = tk.Frame(gframe, bg="white")
            sens_row.pack(fill=tk.X, pady=(2, 0))
            pills = {}
            for bit_mask, sname in (
                (IN_FRONT_SENSOR, "Trước cổng"),
                (IN_BARRIER_ZONE, "Vùng chắn"),
                (IN_PAST_SENSOR, "Sau cổng"),
                (IN_OPEN_LIMIT, "HT Mở"),
                (IN_CLOSED_LIMIT, "HT Đóng"),
            ):
                p = tk.Label(
                    sens_row, text=sname, bg="#e2e8f0", fg="#475569",
                    font=("Segoe UI", 8), padx=5, pady=1,
                )
                p.pack(side=tk.LEFT, padx=(0, 4))
                pills[bit_mask] = p

            self.gate_widgets[uid] = {
                "barie": lbl_barie,
                "led1": lbl_led1,
                "led2": lbl_led2,
                "regs": lbl_regs,
                "pills": pills,  # type: ignore[dict-item]
            }

        # Bảng nút điều khiển mô phỏng phần cứng (chỉ hiển thị khi test không dùng cổng COM thật)
        if self.sim_u1 is not None and self.sim_u2 is not None:
            sim_box = tk.LabelFrame(
                col, text=" 5. Bộ Giả lập Cảm biến & Barie (Dành cho TEST) ", bg="white", fg="#0f172a",
                font=("Segoe UI", 10, "bold"), padx=8, pady=6,
            )
            sim_box.pack(fill=tk.X, pady=(8, 0))

            chk_row = tk.Frame(sim_box, bg="white")
            chk_row.pack(fill=tk.X)
            self.var_auto_gate_sim = tk.BooleanVar(value=True)
            tk.Checkbutton(
                chk_row, text="Tự nâng/hạ barie & cho xe qua cổng (1.4s/bước)",
                variable=self.var_auto_gate_sim, bg="white", font=("Segoe UI", 8, "bold"),
            ).pack(anchor="w")

            self.var_auto_park_sim = tk.BooleanVar(value=True)
            tk.Checkbutton(
                chk_row, text="Tự đỗ xe vào đúng ô giữ sau khi qua cổng (2.0s)",
                variable=self.var_auto_park_sim, bg="white", font=("Segoe UI", 8, "bold"),
            ).pack(anchor="w")

            preset_row = tk.Frame(sim_box, bg="white")
            preset_row.pack(fill=tk.X, pady=(4, 3))
            tk.Button(
                preset_row, text="Nạp mẫu B2 (A1,A2,B1 có xe)", command=self.sim_load_b2_preset,
                bg="#dbeafe", fg="#1e3a8a", relief=tk.FLAT, font=("Segoe UI", 8, "bold"), padx=6, pady=2,
            ).pack(side=tk.LEFT, padx=(0, 4))
            tk.Button(
                preset_row, text="Làm trống 6 ô", command=self.sim_clear_all_slots,
                bg="#e2e8f0", fg="#0f172a", relief=tk.FLAT, font=("Segoe UI", 8), padx=6, pady=2,
            ).pack(side=tk.LEFT, padx=(0, 4))
            self.btn_toggle_u1_link = tk.Button(
                preset_row, text="Ngắt RS-485 #01", command=self.sim_toggle_u1_online,
                bg="#fee2e2", fg="#991b1b", relief=tk.FLAT, font=("Segoe UI", 8, "bold"), padx=6, pady=2,
            )
            self.btn_toggle_u1_link.pack(side=tk.LEFT)

            # Các nút bấm từng bước cho cổng vào (#01) và cổng ra (#02) khi tắt tự động
            step1 = tk.Frame(sim_box, bg="white")
            step1.pack(fill=tk.X, pady=2)
            tk.Label(step1, text="Bước #01:", bg="white", font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT)
            for label, fn in (
                ("Xe chờ", lambda: self._sim_step(1, "front")),
                ("Mở hết", lambda: self._sim_step(1, "open")),
                ("Xe qua", lambda: self._sim_step(1, "pass")),
                ("Đóng hết", lambda: self._sim_step(1, "close")),
                ("Vật cản!", lambda: self._sim_step(1, "obstruct")),
            ):
                tk.Button(
                    step1, text=label, command=fn, bg="#f1f5f9", fg="#0f172a",
                    relief=tk.GROOVE, font=("Segoe UI", 8), padx=4, pady=1,
                ).pack(side=tk.LEFT, padx=2)

            step2 = tk.Frame(sim_box, bg="white")
            step2.pack(fill=tk.X, pady=(2, 0))
            tk.Label(step2, text="Bước #02:", bg="white", font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT)
            for label, fn in (
                ("Xe chờ", lambda: self._sim_step(2, "front")),
                ("Mở hết", lambda: self._sim_step(2, "open")),
                ("Xe qua", lambda: self._sim_step(2, "pass")),
                ("Đóng hết", lambda: self._sim_step(2, "close")),
            ):
                tk.Button(
                    step2, text=label, command=fn, bg="#f1f5f9", fg="#0f172a",
                    relief=tk.GROOVE, font=("Segoe UI", 8), padx=4, pady=1,
                ).pack(side=tk.LEFT, padx=2)

            rfid_row = tk.Frame(sim_box, bg="white")
            rfid_row.pack(fill=tk.X, pady=(4, 0))
            tk.Label(rfid_row, text="Thẻ RC522:", bg="white", font=("Segoe UI", 8, "bold")).pack(side=tk.LEFT)
            self.var_sim_rfid = tk.StringVar(value="A3B14C09")
            ttk.Combobox(
                rfid_row,
                textvariable=self.var_sim_rfid,
                values=("A3B14C09", "C2D48E11", "F0912B77"),
                width=10,
            ).pack(side=tk.LEFT, padx=(3, 4))
            tk.Button(
                rfid_row, text="Quẹt Thẻ Vào (#01)", command=lambda: self.sim_tap_rfid(UNIT_ENTRANCE),
                bg="#ede9fe", fg="#5b21b6", relief=tk.FLAT, font=("Segoe UI", 8, "bold"), padx=5, pady=1,
            ).pack(side=tk.LEFT, padx=(0, 3))
            tk.Button(
                rfid_row, text="Quẹt Thẻ Ra (#02)", command=lambda: self.sim_tap_rfid(UNIT_EXIT),
                bg="#fce7f3", fg="#9d174d", relief=tk.FLAT, font=("Segoe UI", 8, "bold"), padx=5, pady=1,
            ).pack(side=tk.LEFT)

    def _build_visits_table(self, parent: tk.Frame) -> None:
        box = tk.LabelFrame(
            parent, text=" 6. Danh sách Lượt xe Vào / Ra (SQLite) — Click chọn dòng để xử lý kiểm tra ",
            bg="white", fg="#0f172a", font=("Segoe UI", 10, "bold"), padx=6, pady=5,
        )
        box.grid(row=0, column=0, sticky="nsew", padx=(0, 6))

        columns = ("id", "dir", "plate", "rfid", "slot", "hold", "state", "in_at", "park_at", "out_at", "note")
        self.tree = ttk.Treeview(box, columns=columns, show="headings", height=8, selectmode="browse")
        specs = (
            ("id", "#Lượt", 48, "center"),
            ("dir", "Chiều", 46, "center"),
            ("plate", "Biển số", 88, "center"),
            ("rfid", "Thẻ RFID", 86, "center"),
            ("slot", "Ô", 40, "center"),
            ("hold", "Giữ", 42, "center"),
            ("state", "Trạng thái", 100, "center"),
            ("in_at", "Qua cổng vào", 78, "center"),
            ("park_at", "Vào ô", 68, "center"),
            ("out_at", "Qua cổng ra", 78, "center"),
            ("note", "Ghi chú", 200, "w"),
        )
        for col_id, heading, width, anchor in specs:
            self.tree.heading(col_id, text=heading)
            self.tree.column(col_id, width=width, anchor=anchor)

        self.tree.tag_configure("check", background="#fef3c7", foreground="#92400e")
        self.tree.tag_configure("parked", background="#eff6ff", foreground="#1e3a8a")
        self.tree.tag_configure("moving", background="#ecfdf5", foreground="#065f46")

        scroll = ttk.Scrollbar(box, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.bind("<<TreeviewSelect>>", self._on_visit_selected)

    def _build_event_log(self, parent: tk.Frame) -> None:
        box = tk.LabelFrame(
            parent, text=" 7. Nhật ký Điều phối & Thao tác ", bg="white", fg="#0f172a",
            font=("Segoe UI", 10, "bold"), padx=6, pady=5,
        )
        box.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

        self.txt_log = tk.Text(
            box, height=8, bg="#0f172a", fg="#e2e8f0", font=("Consolas", 9),
            wrap=tk.WORD, state=tk.DISABLED,
        )
        scroll = ttk.Scrollbar(box, orient=tk.VERTICAL, command=self.txt_log.yview)
        self.txt_log.configure(yscrollcommand=scroll.set)
        self.txt_log.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

    # ===================== HIỂN THỊ ẢNH & CAMERA OCR =====================
    def _render_placeholder_image(self, message: str) -> None:
        canvas = np.full((205, 360, 3), (30, 41, 59), dtype=np.uint8)
        pil_img = Image.fromarray(cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB))
        self.preview_photo = ImageTk.PhotoImage(pil_img, master=self.root)
        self.lbl_preview.configure(image=self.preview_photo, text=message, compound=tk.CENTER, fg="#cbd5e1",
                                   font=("Segoe UI", 9, "bold"))

    def _show_bgr_frame(self, bgr: np.ndarray) -> None:
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        pil_img = Image.fromarray(rgb)
        pil_img.thumbnail((360, 205), Image.Resampling.BILINEAR)
        bg = Image.new("RGB", (360, 205), (30, 41, 59))
        bg.paste(pil_img, ((360 - pil_img.width) // 2, (205 - pil_img.height) // 2))
        self.preview_photo = ImageTk.PhotoImage(bg, master=self.root)
        self.lbl_preview.configure(image=self.preview_photo, text="")

    def _ensure_recognizer_async(self) -> bool:
        if self.recognizer is not None:
            return True
        if self.recognizer_future is None:
            from nhan_dien import build_reader

            self.lbl_ocr_status.configure(text="OCR: Đang nạp YOLOv8n + EasyOCR trong nền (chờ vài giây)...")
            self.recognizer_future = self.executor.submit(
                build_reader, self.args.conf, self.args.ocr_conf, self.args.threads
            )
        elif self.recognizer_future.done():
            exc = self.recognizer_future.exception()
            if exc is not None:
                self.recognizer_future = None
                self.lbl_ocr_status.configure(text=f"OCR lỗi nạp mô hình: {exc}")
                self._append_ui_log(f"Lỗi nạp OCR: {exc}")
                return False
            self.recognizer = self.recognizer_future.result()
            self.lbl_ocr_status.configure(text="OCR: Đã sẵn sàng.")
            return True
        return False

    def toggle_camera(self) -> None:
        if self.camera_running:
            self._stop_camera()
            return
        idx = int(self.var_cam_idx.get())
        try:
            cap, first_frame = _open_camera(idx, self.args.width, self.args.height)
        except RuntimeError as exc:
            messagebox.showwarning("Không mở được camera", str(exc), parent=self.root)
            self._append_ui_log(f"Không mở được camera {idx}: {exc}")
            return
        self.capture = cap
        self.camera_running = True
        self.last_live_dispatched = ""
        self.btn_cam_toggle.configure(text="Tắt Camera", bg="#dc2626")
        self._show_bgr_frame(first_frame)
        self._ensure_recognizer_async()
        self._append_ui_log(f"Đã bật webcam USB chỉ số {idx} cho {self.var_cam_lane.get()}.")

    def _stop_camera(self) -> None:
        self.camera_running = False
        if self.capture is not None:
            self.capture.release()
            self.capture = None
        self.controller.set_reading_plate_indicator(False)
        self.btn_cam_toggle.configure(text="Bật Camera", bg="#2563eb")
        self._render_placeholder_image("Đã tắt camera")

    def test_sample_image(self) -> None:
        if not SAMPLE_IMAGE.is_file():
            messagebox.showerror("Thiếu ảnh mẫu", f"Không tìm thấy {SAMPLE_IMAGE}", parent=self.root)
            return
        self._analyze_image_file(SAMPLE_IMAGE)

    def pick_and_read_image(self) -> None:
        chosen = filedialog.askopenfilename(
            parent=self.root,
            title="Chọn ảnh xe / biển số để nhận diện",
            initialdir=str(PROJECT_DIR),
            filetypes=[("Ảnh", "*.png *.jpg *.jpeg *.bmp *.webp"), ("Tất cả tệp", "*.*")],
        )
        if chosen:
            self._analyze_image_file(Path(chosen))

    def _analyze_image_file(self, path: Path) -> None:
        frame = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            messagebox.showerror("Lỗi đọc ảnh", f"Không giải mã được tệp ảnh: {path}", parent=self.root)
            return
        if self.camera_running:
            self._stop_camera()
        self._show_bgr_frame(frame)
        self._append_ui_log(f"Đang nhận diện biển từ tệp ảnh: {path.name}...")

        def run_single(img: np.ndarray):
            if self.recognizer is None:
                from nhan_dien import build_reader

                self.recognizer = build_reader(self.args.conf, self.args.ocr_conf, self.args.threads)
            return self.recognizer.analyze(img, single_image=True)

        if self.ocr_future is not None and not self.ocr_future.done():
            self._append_ui_log("Bộ OCR đang bận xử lý khung trước, vui lòng chờ giây lát.")
            return
        self._pending_single_image = True
        self.lbl_ocr_status.configure(text=f"OCR: Đang đọc {path.name}...")
        self.ocr_future = self.executor.submit(run_single, frame)

    def _schedule_camera_tick(self) -> None:
        if self._closed:
            return
        self._camera_tick()
        if not self._closed:
            self._cam_after_id = self.root.after(45, self._schedule_camera_tick)

    def _camera_tick(self) -> None:
        # Nhận kết quả OCR bất đồng bộ (từ ảnh tĩnh hoặc từ webcam)
        if self.ocr_future is not None and self.ocr_future.done():
            was_single = self._pending_single_image
            self._pending_single_image = False
            fut = self.ocr_future
            self.ocr_future = None
            exc = fut.exception()
            if exc is not None:
                self.lbl_ocr_status.configure(text=f"OCR lỗi: {exc}")
            else:
                annotated, status = fut.result()
                self._show_bgr_frame(annotated)
                self.lbl_ocr_status.configure(text=f"OCR: {status}")
                if was_single:
                    plate = _extract_plate_from_status(status)
                    if plate:
                        self.var_plate_input.set(plate)
                        self._append_ui_log(f"Ảnh tĩnh đọc được biển: {plate}")
                        if self.var_auto_dispatch_ocr.get():
                            is_ent = self.var_cam_lane.get() == "Cổng vào"
                            self._dispatch_camera_plate(UNIT_ENTRANCE if is_ent else UNIT_EXIT, plate)
                    else:
                        self._append_ui_log(f"Ảnh tĩnh chưa đọc đủ biển hợp lệ ({status}).")
                elif self.recognizer is not None:
                    is_entrance = self.var_cam_lane.get() == "Cổng vào"
                    if is_entrance:
                        reading = ("Đang đối chiếu" in status) or ("Đã thấy biển" in status)
                        self.controller.set_reading_plate_indicator(reading)
                    confirmed = self.recognizer.last_announced
                    if not confirmed:
                        self.last_live_dispatched = ""
                    elif confirmed != self.last_live_dispatched:
                        self.var_plate_input.set(confirmed)
                        if self.var_auto_dispatch_ocr.get():
                            uid = UNIT_ENTRANCE if is_entrance else UNIT_EXIT
                            self._dispatch_camera_plate(uid, confirmed)
                            self.last_live_dispatched = confirmed

        if not self.camera_running or self.capture is None:
            return
        ok, frame = self.capture.read()
        if not ok or frame is None or not frame.size:
            return
        if self.ocr_future is None:
            self._show_bgr_frame(frame)
        now = time.monotonic()
        if self._ensure_recognizer_async() and self.ocr_future is None and now >= self.next_ocr_at:
            self._pending_single_image = False
            self.ocr_future = self.executor.submit(self.recognizer.analyze, frame.copy(), False)
            self.next_ocr_at = now + self.args.interval

    # ===================== THAO TÁC CỦA BẢO VỆ =====================
    def _clean_plate_entry(self) -> str:
        raw = re.sub(r"[^A-Z0-9]", "", self.var_plate_input.get().upper())
        self.var_plate_input.set(raw)
        return raw

    def _on_auth_mode_changed(self, _event=None) -> None:
        combined = "Bắt buộc" in self.var_auth_label.get()
        self.controller.auth_mode = "combined" if combined else "either"
        self.controller.pending_rfid.clear()
        self.controller.pending_plate.clear()
        self._append_ui_log(f"Đã chuyển chế độ mở cổng sang: {self.var_auth_label.get()}.")

    def _dispatch_camera_plate(self, unit_id: int, plate: str) -> bool:
        target = self.sim_u1 if unit_id == UNIT_ENTRANCE else self.sim_u2
        if target is not None:
            target.set_vehicle_sensors(front=True, barrier=False, past=False)
        outcome = self.controller.handle_camera_plate(unit_id, plate)
        self._flush_controller_events()
        self.controller.poll_once()
        self._refresh_all_views()
        return outcome.accepted

    def sim_tap_rfid(self, unit_id: int) -> None:
        unit = self.sim_u1 if unit_id == UNIT_ENTRANCE else self.sim_u2
        if unit is None:
            return
        try:
            if not (unit.gate_inputs & IN_FRONT_SENSOR):
                unit.set_vehicle_sensors(front=True, barrier=False, past=False)
            uid = unit.tap_rfid(self.var_sim_rfid.get())
        except ValueError as exc:
            messagebox.showwarning("Mã thẻ RFID sai định dạng", str(exc), parent=self.root)
            return
        self.var_sim_rfid.set(uid)
        self._append_ui_log(f"[Test RC522 #{unit_id:02d}] Đã quẹt thẻ UID={uid}.")
        self.controller.poll_once()
        self._flush_controller_events()
        self._refresh_all_views()

    def _dispatch_entry(self, plate: str) -> bool:
        if self.sim_u1 is not None:
            self.sim_u1.set_vehicle_sensors(front=True, barrier=False, past=False)
        outcome = self.controller.handle_entry_plate(plate)
        self._append_ui_log(f"[Bảo vệ / Cổng vào] {outcome.message}")
        self.controller.poll_once()
        self._refresh_all_views()
        return outcome.accepted

    def _dispatch_exit(self, plate: str) -> bool:
        if self.sim_u2 is not None:
            self.sim_u2.set_vehicle_sensors(front=True, barrier=False, past=False)
        outcome = self.controller.handle_exit_plate(plate)
        self._append_ui_log(f"[Bảo vệ / Cổng ra] {outcome.message}")
        self.controller.poll_once()
        self._refresh_all_views()
        return outcome.accepted

    def manual_entry_dispatch(self) -> None:
        plate = self._clean_plate_entry()
        if not plate:
            messagebox.showwarning("Thiếu biển số", "Vui lòng nhập biển số xe vào ô Biển số.", parent=self.root)
            return
        self._dispatch_entry(plate)

    def manual_exit_dispatch(self) -> None:
        plate = self._clean_plate_entry()
        if not plate:
            messagebox.showwarning("Thiếu biển số", "Vui lòng nhập biển số xe ra vào ô Biển số.", parent=self.root)
            return
        self._dispatch_exit(plate)

    def _on_visit_selected(self, _event=None) -> None:
        sel = self.tree.selection()
        if not sel:
            self.selected_visit_id = None
            return
        vid = int(sel[0])
        self.selected_visit_id = vid
        visit = self.store.get_visit(vid)
        if visit is None:
            return
        self.var_plate_input.set(visit.plate)
        if visit.slot_id in SLOTS:
            self.var_fix_slot.set(SLOTS[visit.slot_id].name)
        sname = SLOTS[visit.slot_id].name if visit.slot_id in SLOTS else "—"
        self.lbl_selected_visit.configure(
            text=f"Đang chọn: Lượt #{visit.visit_id} • Biển {visit.plate} • Ô {sname} • "
                 f"{VISIT_STATE_LABELS.get(visit.state, visit.state)}",
            fg="#0f172a",
        )

    def operator_confirm_slot(self) -> None:
        if self.selected_visit_id is None:
            messagebox.showinfo(
                "Chưa chọn lượt xe",
                "Hãy click chọn một lượt xe trong bảng Danh sách Lượt xe ở bên dưới trước.",
                parent=self.root,
            )
            return
        slot_info = SLOT_BY_NAME[self.var_fix_slot.get()]
        if self.sim_u1 is not None:
            self.sim_u1.set_slot_sensors(self.sim_u1.occupied_mask | slot_info.mask, self.sim_u1.valid_mask)
        self.controller.resolve_visit_check(self.selected_visit_id, parked_slot_id=slot_info.slot_id)
        self._append_ui_log(
            f"[Bảo vệ] Đã xác nhận lượt #{self.selected_visit_id} đỗ tại ô {slot_info.name}."
        )
        self.controller.poll_once()
        self._refresh_all_views()

    def operator_cancel_visit(self) -> None:
        if self.selected_visit_id is None:
            messagebox.showinfo(
                "Chưa chọn lượt xe",
                "Hãy click chọn một lượt xe trong bảng bên dưới để hủy lượt / trả ô giữ.",
                parent=self.root,
            )
            return
        visit = self.store.get_visit(self.selected_visit_id)
        if visit is None:
            return
        if visit.state == VISIT_RESERVED:
            if not self.controller.cancel_visit_before_open(visit.visit_id):
                self.controller.resolve_visit_check(visit.visit_id, cancel=True)
        else:
            self.controller.resolve_visit_check(visit.visit_id, cancel=True)
        self._append_ui_log(f"[Bảo vệ] Đã hủy lượt #{visit.visit_id} ({visit.plate}) và giải phóng ô giữ.")
        self.controller.poll_once()
        self._refresh_all_views()

    def operator_clear_device_checks(self) -> None:
        self.controller.clear_device_check(UNIT_ENTRANCE)
        self.controller.clear_device_check(UNIT_EXIT)
        self._append_ui_log("[Bảo vệ] Đã xóa cờ CHỜ KIỂM TRA trên cả hai cổng #01 và #02.")
        self.controller.poll_once()
        self._refresh_all_views()

    # ===================== MÔ PHỎNG PHẦN CỨNG ĐỂ TEST =====================
    def _slot_at_xy(self, x: int, y: int) -> int:
        for sid, (x1, y1, x2, y2) in self.SLOT_RECTS.items():
            if x1 <= x <= x2 and y1 <= y <= y2:
                return sid
        return 0

    def _on_map_left_click(self, event) -> None:
        if self.sim_u1 is None:
            return
        sid = self._slot_at_xy(event.x, event.y)
        if sid not in SLOTS:
            return
        mask = SLOTS[sid].mask
        new_occ = self.sim_u1.occupied_mask ^ mask
        self.sim_u1.set_slot_sensors(new_occ, self.sim_u1.valid_mask)
        state_str = "CÓ XE" if (new_occ & mask) else "TRỐNG"
        self._append_ui_log(f"[Test cảm biến] Gạt cảm biến ô {SLOTS[sid].name} -> {state_str}.")
        self.controller.poll_unit(UNIT_ENTRANCE)
        self._refresh_all_views()

    def _on_map_right_click(self, event) -> None:
        if self.sim_u1 is None:
            return
        sid = self._slot_at_xy(event.x, event.y)
        if sid not in SLOTS:
            return
        mask = SLOTS[sid].mask
        new_val = self.sim_u1.valid_mask ^ mask
        self.sim_u1.set_slot_sensors(self.sim_u1.occupied_mask, new_val)
        state_str = "HỢP LỆ" if (new_val & mask) else "MẤT CẢM BIẾN"
        self._append_ui_log(f"[Test cảm biến] Cảm biến ô {SLOTS[sid].name} -> {state_str}.")
        self.controller.poll_unit(UNIT_ENTRANCE)
        self._refresh_all_views()

    def sim_load_b2_preset(self) -> None:
        if self.sim_u1 is None:
            return
        occ = SLOTS[1].mask | SLOTS[2].mask | SLOTS[4].mask  # A1, A2, B1 đang có xe
        self.sim_u1.set_slot_sensors(occ, ALL_SLOTS_MASK)
        self._append_ui_log("[Test] Đã nạp mặt bằng mẫu: A1, A2, B1 có xe (còn B2, A3, B3; ưu tiên kế tiếp là B2).")
        self.controller.poll_once()
        self._refresh_all_views()

    def sim_clear_all_slots(self) -> None:
        if self.sim_u1 is None:
            return
        self.sim_u1.set_slot_sensors(0, ALL_SLOTS_MASK)
        self._append_ui_log("[Test] Đã đặt cả 6 cảm biến ô đỗ về trạng thái TRỐNG & HỢP LỆ.")
        self.controller.poll_once()
        self._refresh_all_views()

    def sim_toggle_u1_online(self) -> None:
        if self.sim_u1 is None:
            return
        self.sim_u1.online = not self.sim_u1.online
        if self.sim_u1.online:
            self.btn_toggle_u1_link.configure(text="Ngắt RS-485 #01", bg="#fee2e2", fg="#991b1b")
            self._append_ui_log("[Test] Đã nối lại đường truyền RS-485 của ESP32 #01.")
        else:
            self.btn_toggle_u1_link.configure(text="Nối lại RS-485 #01", bg="#dcfce7", fg="#166534")
            self._append_ui_log("[Test] Đã giả lập đứt dây RS-485 tới ESP32 #01.")
        self.controller.poll_once()
        self._refresh_all_views()

    def _sim_step(self, unit_id: int, action: str) -> None:
        unit = self.sim_u1 if unit_id == UNIT_ENTRANCE else self.sim_u2
        if unit is None:
            return
        if action == "front":
            unit.set_vehicle_sensors(front=True, barrier=False, past=False)
            self._append_ui_log(f"[Test #{unit_id:02d}] Cảm biến: Xe dừng chờ trước cổng.")
        elif action == "open":
            unit.finish_opening()
            self._append_ui_log(f"[Test #{unit_id:02d}] Công tắc hành trình: Barie đã MỞ HẾT.")
        elif action == "pass":
            unit.set_vehicle_sensors(front=False, barrier=True, past=True)
            unit.set_vehicle_sensors(front=False, barrier=False, past=False)
            self._append_ui_log(f"[Test #{unit_id:02d}] Xe đã đi qua vùng chắn & cảm biến sau cổng.")
        elif action == "close":
            unit.finish_closing()
            self._append_ui_log(f"[Test #{unit_id:02d}] Công tắc hành trình: Barie đã ĐÓNG HẾT.")
        elif action == "obstruct":
            unit.set_vehicle_sensors(front=False, barrier=True, past=False)
            self._append_ui_log(f"[Test #{unit_id:02d}] Giả lập có vật cản trong vùng chắn barie!")
        self.controller.poll_once()
        self._refresh_all_views()

    def _step_timed_simulation(self, now: float) -> None:
        if self.sim_u1 is None or self.sim_u2 is None:
            return
        if self.var_auto_gate_sim.get():
            for uid, unit in ((UNIT_ENTRANCE, self.sim_u1), (UNIT_EXIT, self.sim_u2)):
                key = (unit.gate_state, unit.active_visit)
                if self._sim_gate_stage_Key.get(uid) != key:
                    self._sim_gate_stage_Key[uid] = key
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

        if self.var_auto_park_sim.get():
            active_passing_ids = set()
            for v in self.store.list_visits(limit=15):
                if v.direction == "IN" and v.state == VISIT_PASSED_GATE and v.slot_id in SLOTS:
                    active_passing_ids.add(v.visit_id)
                    due = self._sim_park_due.setdefault(v.visit_id, now + 2.0)
                    if now >= due:
                        smask = SLOTS[v.slot_id].mask
                        if (self.sim_u1.valid_mask & smask) and not (self.sim_u1.occupied_mask & smask):
                            self.sim_u1.set_slot_sensors(
                                self.sim_u1.occupied_mask | smask, self.sim_u1.valid_mask
                            )
                        self._sim_park_due.pop(v.visit_id, None)
            for stale_id in list(self._sim_park_due):
                if stale_id not in active_passing_ids:
                    self._sim_park_due.pop(stale_id, None)

    # ===================== VÒNG QUÉT MODBUS & VẼ GIAO DIỆN =====================
    def _schedule_poll(self) -> None:
        if self._closed:
            return
        self._poll_tick()
        if not self._closed:
            self._poll_after_id = self.root.after(int(self.args.poll_interval * 1000), self._schedule_poll)

    def _poll_tick(self) -> None:
        now = time.monotonic()
        self._step_timed_simulation(now)
        self.controller.poll_once()
        self._flush_controller_events()
        self._refresh_all_views()

    def _append_ui_log(self, text: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self.txt_log.configure(state=tk.NORMAL)
        self.txt_log.insert(tk.END, f"[{stamp}] {text}\n")
        self.txt_log.see(tk.END)
        self.txt_log.configure(state=tk.DISABLED)

    def _flush_controller_events(self) -> None:
        events = self.controller.events
        if len(events) < self._seen_event_count:
            self._seen_event_count = 0
        while self._seen_event_count < len(events):
            self._append_ui_log(events[self._seen_event_count])
            self._seen_event_count += 1

    def _refresh_all_views(self) -> None:
        _, _, _, _, avail_count = self.controller.current_masks()
        if avail_count == UNKNOWN_AVAILABLE_COUNT:
            self.lbl_avail_badge.configure(text="Chỗ trống: CHỜ KIỂM TRA", bg="#d97706")
        elif avail_count == 0:
            self.lbl_avail_badge.configure(text="Còn cấp được: 0 / 6 (HẾT CHỖ)", bg="#dc2626")
        else:
            self.lbl_avail_badge.configure(text=f"Còn cấp được: {avail_count} / 6", bg="#059669")

        self._draw_parking_map()
        self._refresh_gate_panels(avail_count)
        self._refresh_visits_table()

    def _draw_parking_map(self) -> None:
        c = self.map_canvas
        c.delete("all")

        # Khung tường bao bãi xe mở ở cổng vào phía dưới
        c.create_polygon(
            12, 16, 388, 16, 388, 310, 238, 310, 238, 304, 382, 304, 382, 22, 18, 22, 18, 304, 162, 304, 162, 310, 12, 310,
            fill="#94a3b8", outline="",
        )
        c.create_rectangle(18, 22, 382, 304, fill="#f8fafc", outline="#94a3b8", width=2)
        c.create_line(162, 304, 238, 304, fill="#f8fafc", width=4)

        c.create_text(86, 33, text="Dãy A · bên trái", fill="#334155", font=("Segoe UI", 9, "bold"))
        c.create_text(200, 33, text="Lối đi", fill="#64748b", font=("Segoe UI", 9, "bold"))
        c.create_text(314, 33, text="Dãy B · bên phải", fill="#334155", font=("Segoe UI", 9, "bold"))

        # Trụ cổng vào phía dưới
        c.create_rectangle(156, 298, 166, 316, fill="#334155", outline="")
        c.create_rectangle(234, 298, 244, 316, fill="#334155", outline="")
        c.create_text(200, 334, text="▲ CỔNG VÀO (#01)", fill="#1e3a8a", font=("Segoe UI", 9, "bold"))

        slot_states = self.store.list_slot_states()
        reserved_by_slot = self.store.get_reserved_visits_by_slot()
        u1_fresh = self.controller.unit_is_fresh(UNIT_ENTRANCE)
        snap1 = self.controller.snapshots.get(UNIT_ENTRANCE)

        for sid, (x1, y1, x2, y2) in self.SLOT_RECTS.items():
            sinfo = SLOTS[sid]
            st = slot_states.get(sid)
            hold_visit = reserved_by_slot.get(sid)
            valid = bool(st and st.valid and u1_fresh)
            occupied = bool(st and st.occupied and valid)
            anomaly = bool(st and st.anomaly)

            if not valid:
                fill, border, bw, dash = "#fef3c7", "#d97706", 2, (4, 3)
                sub = "Mất cảm biến!"
                sub_color = "#b45309"
            elif hold_visit is not None and hold_visit.state == VISIT_CHECK_REQUIRED:
                fill, border, bw, dash = "#fef3c7", "#d97706", 3, ()
                sub = f"KT: {hold_visit.plate} (#{hold_visit.visit_id})"
                sub_color = "#b45309"
            elif occupied:
                if anomaly:
                    fill, border, bw, dash = "#fee2e2", "#dc2626", 2, ()
                    sub = "CÓ XE LẠ (Chưa khớp)"
                    sub_color = "#991b1b"
                else:
                    fill, border, bw, dash = "#e2e8f0", "#64748b", 2, ()
                    v_park = self.store.get_visit(st.active_visit_id) if (st and st.active_visit_id) else None
                    sub = f"Đang đỗ: {v_park.plate}" if v_park else "Đã có xe"
                    sub_color = "#334155"
            elif hold_visit is not None:
                fill, border, bw, dash = "#dbeafe", "#1d4ed8", 3, ()
                sub = f"Giữ: {hold_visit.plate} (#{hold_visit.visit_id})"
                sub_color = "#1e40af"
            else:
                fill, border, bw, dash = "#ffffff", "#16a34a", 2, (6, 3)
                sub = "Trống — Sẵn sàng"
                sub_color = "#15803d"

            c.create_rectangle(x1, y1, x2, y2, fill=fill, outline=border, width=bw, dash=dash)
            c.create_text(x1 + 14, y1 + 24, text=sinfo.name, anchor="w", fill="#0f172a", font=("Segoe UI", 16, "bold"))
            c.create_text(x1 + 12, y1 + 54, text=sub, anchor="w", fill=sub_color, font=("Segoe UI", 8, "bold"))

        # Vẽ mũi tên lộ trình chỉ dẫn khi cổng vào đang hướng dẫn hoặc đang mở cho lượt giữ ô
        guided_slot = 0
        dashed_arrow = False
        if snap1 is not None:
            if snap1.slot_shown in SLOTS:
                guided_slot = snap1.slot_shown
            elif snap1.active_visit != 0:
                av = self.store.get_visit(snap1.active_visit)
                if av is not None and av.slot_id in SLOTS:
                    guided_slot = av.slot_id
                    dashed_arrow = True

        if guided_slot in self.SLOT_RECTS:
            x1, y1, x2, y2 = self.SLOT_RECTS[guided_slot]
            ymid = (y1 + y2) // 2
            target_x = x2 - 6 if guided_slot <= 3 else x1 + 6
            c.create_line(
                200, 318, 200, ymid, target_x, ymid,
                fill="#1d4ed8", width=5, arrow=tk.LAST, arrowshape=(12, 15, 6),
                capstyle=tk.ROUND, joinstyle=tk.ROUND,
                dash=(6, 4) if dashed_arrow else (),
            )

    def _refresh_gate_panels(self, avail_count: int) -> None:
        for uid in (UNIT_ENTRANCE, UNIT_EXIT):
            w = self.gate_widgets[uid]
            snap: InputSnapshot | None = self.controller.snapshots.get(uid)
            fresh = self.controller.unit_is_fresh(uid)
            dev_row = self.store.get_device_row(uid)

            if snap is None or not fresh:
                w["barie"].configure(text="MẤT KẾT NỐI RS-485", bg="#fee2e2", fg="#991b1b")
                w["led1"].configure(text="LỖI THIẾT BỊ / MẤT KẾT NỐI", fg="#fca5a5")
                w["led2"].configure(text="Kiểm tra nguồn ESP32 & cáp RS-485")
                w["regs"].configure(text="Không nhận được phản hồi FC04")
                continue

            gname = GATE_STATE_NAMES.get(snap.gate_state, str(snap.gate_state))
            if snap.gate_state == GATE_OPEN:
                b_bg, b_fg = "#dcfce7", "#166534"
            elif snap.gate_state in (GATE_OPENING, GATE_CLOSING):
                b_bg, b_fg = "#fef3c7", "#92400e"
            elif snap.gate_state == GATE_FAULT:
                b_bg, b_fg = "#fee2e2", "#991b1b"
            else:
                b_bg, b_fg = "#e2e8f0", "#0f172a"
            w["barie"].configure(text=f"Barie: {gname}", bg=b_bg, fg=b_fg)

            line1, line2 = format_led_text(snap.led_shown, snap.slot_shown, avail_count)
            w["led1"].configure(text=line1, fg="#ffffff")
            w["led2"].configure(text=line2)

            check_flag = " • [CHỜ KT]" if int(dev_row["needs_check"]) else ""
            res_str = RESULT_NAMES.get(snap.result, str(snap.result))
            rfid_str = f" | RFID#{snap.rfid_seq}:{snap.rfid_uid}" if snap.rfid_uid else ""
            extra = f" | OCC=0x{snap.occupied_mask:02X}" if uid == UNIT_ENTRANCE else ""
            w["regs"].configure(
                text=f"ACK={snap.ack_seq} ({res_str}) | ACT={snap.active_visit} | "
                     f"PASS={snap.last_passed_visit}{extra}{rfid_str}{check_flag}"
            )

            pills: dict[int, tk.Label] = w["pills"]  # type: ignore[assignment]
            for bit_mask, lbl in pills.items():
                on = bool(snap.gate_inputs & bit_mask)
                if on:
                    bg = "#dc2626" if bit_mask == IN_BARRIER_ZONE else "#2563eb"
                    lbl.configure(bg=bg, fg="white")
                else:
                    lbl.configure(bg="#e2e8f0", fg="#64748b")

    def _refresh_visits_table(self) -> None:
        visits: list[VisitRecord] = self.store.list_visits(limit=40)
        keep_sel = str(self.selected_visit_id) if self.selected_visit_id is not None else None
        self.tree.delete(*self.tree.get_children())

        for v in visits:
            iid = str(v.visit_id)
            sname = SLOTS[v.slot_id].name if v.slot_id in SLOTS else "—"
            tag = ""
            if v.state == VISIT_CHECK_REQUIRED:
                tag = "check"
            elif v.state == VISIT_PARKED:
                tag = "parked"
            elif v.state in (VISIT_RESERVED, VISIT_PASSED_GATE, "OPENING"):
                tag = "moving"
            self.tree.insert(
                "",
                tk.END,
                iid=iid,
                tags=(tag,) if tag else (),
                values=(
                    v.visit_id,
                    "VÀO" if v.direction == "IN" else "RA",
                    v.plate,
                    v.rfid_uid or "—",
                    sname,
                    "Có" if v.reserved else "—",
                    VISIT_STATE_LABELS.get(v.state, v.state),
                    _fmt_time(v.entry_time),
                    _fmt_time(v.parked_at),
                    _fmt_time(v.exit_time),
                    v.note,
                ),
            )

        if keep_sel and self.tree.exists(keep_sel):
            self.tree.selection_set(keep_sel)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for after_id in (self._poll_after_id, self._cam_after_id):
            if after_id is not None:
                try:
                    self.root.after_cancel(after_id)
                except tk.TclError:
                    pass
        self._stop_camera()
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.store.close()
        self.client.close()
        self.root.destroy()


def _run_smoke_test(app: GuardConsoleApp) -> None:
    """Tự chạy kiểm tra giao diện: nạp mẫu B2, cho xe vào, đổi đích, đỗ và cho xe ra rồi thoát."""
    app.root.update()
    app.sim_load_b2_preset()
    app.var_plate_input.set("30A12345")
    app.manual_entry_dispatch()
    app._sim_step(UNIT_ENTRANCE, "open")
    app._sim_step(UNIT_ENTRANCE, "pass")
    app._sim_step(UNIT_ENTRANCE, "close")
    if app.sim_u1 is not None:
        app.sim_u1.set_slot_sensors(app.sim_u1.occupied_mask | SLOTS[5].mask, ALL_SLOTS_MASK)
    app.controller.poll_once()
    app._refresh_all_views()
    app.manual_exit_dispatch()
    app._sim_step(UNIT_EXIT, "open")
    app._sim_step(UNIT_EXIT, "pass")
    app._sim_step(UNIT_EXIT, "close")
    app.root.update()
    print("Smoke test giao diện bảo vệ Tkinter: OK", flush=True)
    app.close()


def main() -> None:
    is_arm_sbc = sys.platform.startswith("linux") and platform.machine().lower().startswith(("aarch64", "arm"))
    default_threads = 1 if is_arm_sbc else 2
    default_interval = 0.85 if is_arm_sbc else 0.40

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="Cổng USB–RS-485 thật (ví dụ COM3 hoặc /dev/ttyUSB0). Bỏ trống để chạy chế độ TEST mô phỏng.")
    parser.add_argument("--db", type=Path, default=Path("bai_do_xe.sqlite3"), help="Tệp CSDL SQLite lưu lượt xe")
    parser.add_argument(
        "--slot-mode",
        choices=("auto", "software", "esp32"),
        default="auto",
        help="Nguồn 6 ô: auto (software khi chạy cổng thật chưa lắp cảm biến ô, esp32 khi test bản đồ)",
    )
    parser.add_argument(
        "--auth-mode",
        choices=("either", "combined"),
        default="either",
        help="Chế độ mở cổng khởi đầu: either (RFID hoặc biển số) hay combined (bắt buộc cả hai)",
    )
    parser.add_argument("--baud", type=int, default=19200, help="Tốc độ baud RS-485 (mặc định 19200, 8E1)")
    parser.add_argument("--serial-timeout", type=float, default=0.18, help="Thời gian chờ phản hồi serial (giây)")
    parser.add_argument("--poll-interval", type=float, default=0.20, help="Chu kỳ quét FC04 (giây)")
    parser.add_argument("--parking-timeout", type=float, default=45.0, help="Thời gian tối đa xe đi từ cổng tới ô (giây)")
    parser.add_argument("--camera", type=int, default=0, help="Chỉ số webcam mặc định trên hộp chọn")
    parser.add_argument("--interval", type=float, default=default_interval, help="Khoảng cách tối thiểu giữa hai lần OCR webcam")
    parser.add_argument("--threads", type=int, default=default_threads, help="Số luồng CPU cho YOLOv8n + EasyOCR (Pi 3B mặc định 1)")
    parser.add_argument("--conf", type=float, default=0.35, help="Ngưỡng phát hiện biển YOLOv8n")
    parser.add_argument("--ocr-conf", type=float, default=0.40, help="Ngưỡng tin cậy OCR")
    parser.add_argument("--width", type=int, default=640, help="Chiều rộng yêu cầu từ webcam")
    parser.add_argument("--height", type=int, default=480, help="Chiều cao yêu cầu từ webcam")
    parser.add_argument("--smoke-test", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.smoke_test and args.db == Path("bai_do_xe.sqlite3"):
        args.db = Path(":memory:")

    root = tk.Tk()
    app = GuardConsoleApp(root, args)
    if args.smoke_test:
        root.after(80, lambda: _run_smoke_test(app))
    root.mainloop()


if __name__ == "__main__":
    if os.name == "nt":
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (ImportError, OSError, RuntimeError, ValueError, tk.TclError) as exc:
        sys.exit(f"Lỗi: {exc}")
