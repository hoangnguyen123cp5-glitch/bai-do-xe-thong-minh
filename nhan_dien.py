"""Demo camera tại cổng bãi xe: YOLOv8n (ONNX) tìm biển, EasyOCR đọc ký tự."""

import argparse
import math
import os
import sys
import time
from pathlib import Path

from plate_reader import PlateConsensus, read_plate


PROJECT = Path(__file__).resolve().parent
MODEL = PROJECT / "yolov8n_biensoxe.onnx"
OCR_DIR = PROJECT / "models_ocr"
INPUT_SIZE = 224  # Kích thước đầu vào cố định của bản YOLOv8n đi kèm.


class PlateDetector:
    def __init__(self, cv2, np, confidence):
        self.cv2 = cv2
        self.np = np
        self.confidence = confidence
        if not MODEL.is_file():
            raise FileNotFoundError(f"Thiếu trọng số YOLOv8n: {MODEL}. Xem README.md.")
        # Đọc qua NumPy để hỗ trợ đường dẫn Windows có dấu.
        self.net = cv2.dnn.readNetFromONNX(np.fromfile(MODEL, dtype=np.uint8))

    def detect(self, frame):
        """Trả về các khung (x1, y1, x2, y2) sau khi lọc khung trùng."""
        cv2, np = self.cv2, self.np
        height, width = frame.shape[:2]
        scale = INPUT_SIZE / max(width, height)
        w, h = max(1, round(width * scale)), max(1, round(height * scale))
        left, top = (INPUT_SIZE - w) // 2, (INPUT_SIZE - h) // 2
        canvas = np.full((INPUT_SIZE, INPUT_SIZE, 3), 114, dtype=np.uint8)
        canvas[top:top + h, left:left + w] = cv2.resize(frame, (w, h))
        self.net.setInput(cv2.dnn.blobFromImage(canvas, 1 / 255.0, swapRB=True))
        # Đầu ra YOLOv8 một lớp: (1, 5, N), mỗi cột là cx, cy, w, h, điểm.
        predictions = self.net.forward()[0].T
        boxes, scores = [], []
        for cx, cy, bw, bh, score in predictions[predictions[:, 4] >= self.confidence]:
            x1 = max(0, math.floor((cx - bw / 2 - left) * width / w))
            y1 = max(0, math.floor((cy - bh / 2 - top) * height / h))
            x2 = min(width, math.ceil((cx + bw / 2 - left) * width / w))
            y2 = min(height, math.ceil((cy + bh / 2 - top) * height / h))
            if x2 > x1 and y2 > y1:
                boxes.append([x1, y1, x2 - x1, y2 - y1])
                scores.append(float(score))
        result = []
        for idx in cv2.dnn.NMSBoxes(boxes, scores, self.confidence, 0.45):
            x, y, width_box, height_box = boxes[int(idx)]
            result.append((x, y, x + width_box, y + height_box))
        return result


def overlap_ratio(first, second):
    x1, y1 = max(first[0], second[0]), max(first[1], second[1])
    x2, y2 = min(first[2], second[2]), min(first[3], second[3])
    intersection = max(0, x2 - x1) * max(0, y2 - y1)
    first_area = (first[2] - first[0]) * (first[3] - first[1])
    second_area = (second[2] - second[0]) * (second[3] - second[1])
    return intersection / (first_area + second_area - intersection)


class PlateReader:
    def __init__(self, detector, reader, ocr_confidence):
        self.detector = detector
        self.reader = reader
        self.ocr_confidence = ocr_confidence
        self.votes = PlateConsensus()
        self.previous_box = None
        self.last_announced = ""

    def analyze(self, frame, single_image=False):
        cv2 = self.detector.cv2
        started = time.perf_counter()
        boxes = self.detector.detect(frame)
        output = frame.copy()
        height, width = frame.shape[:2]
        clipped = False
        if len(boxes) == 1:
            x1, y1, x2, y2 = boxes[0]
            clipped = x1 <= 1 or y1 <= 1 or x2 >= width - 1 or y2 >= height - 1
        if len(boxes) != 1 or clipped:
            for x1, y1, x2, y2 in boxes:
                cv2.rectangle(output, (x1, y1), (x2, y2), (0, 160, 255), 2)
            self.previous_box = None
            self.last_announced = ""
            self.votes.reset()
            status = "Chưa thấy biển" if not boxes else "Có nhiều biển trong ảnh. Đưa từng xe vào khung."
            if clipped:
                status = "Biển chạm mép ảnh. Đưa cả biển vào giữa khung."
        else:
            box = boxes[0]
            if self.previous_box and overlap_ratio(self.previous_box, box) < 0.15:
                self.votes.reset()
                self.last_announced = ""
            self.previous_box = box
            x1, y1, x2, y2 = box
            dx, dy = max(2, round((x2 - x1) * 0.04)), max(2, round((y2 - y1) * 0.06))
            crop = frame[max(0, y1 - dy):y2 + dy, max(0, x1 - dx):x2 + dx]
            text, score = read_plate(self.reader, crop, self.ocr_confidence)
            confirmed = "" if single_image else self.votes.update(text)
            color = (70, 200, 75) if confirmed else (0, 180, 255)
            cv2.rectangle(output, (x1, y1), (x2, y2), color, 2)
            status = "Đã thấy biển, chưa đọc đủ ký tự"
            if text:
                state = "Kết quả ảnh" if single_image else ("Đã xác nhận" if confirmed else "Đang đối chiếu")
                status = f"{state} • {text} • OCR {score:.2f}"
                cv2.putText(output, text, (x1, max(20, y1 - 5)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2, cv2.LINE_AA)
            if confirmed and confirmed != self.last_announced:
                print(f"Đã xác nhận: {confirmed}", flush=True)
                self.last_announced = confirmed
        latency = round((time.perf_counter() - started) * 1000)
        return output, f"{status}  |  {latency} ms"


def build_reader(confidence, ocr_confidence, threads):
    import cv2
    import easyocr
    import numpy as np
    import torch

    cv2.setNumThreads(threads)
    torch.set_num_threads(threads)
    detector = PlateDetector(cv2, np, confidence)
    weights_ready = all((OCR_DIR / file).is_file() for file in ("craft_mlt_25k.pth", "english_g2.pth"))
    message = "Đang nạp EasyOCR từ ổ đĩa…" if weights_ready else "Đang nạp EasyOCR. Lần đầu cần Internet để tải mô hình."
    print(message, flush=True)
    reader = easyocr.Reader(
        ["en"], gpu=False, model_storage_directory=str(OCR_DIR),
        user_network_directory=str(OCR_DIR / "user_network"), verbose=False,
    )
    return PlateReader(detector, reader, ocr_confidence)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--camera-only", action="store_true", help="Chỉ xem hình từ camera USB")
    mode.add_argument("--image", type=Path, help="Đọc thử một ảnh tĩnh")
    parser.add_argument("--camera", type=int, default=0, help="Chỉ số camera, mặc định 0")
    parser.add_argument("--headless", action="store_true", help="In kết quả trên terminal, dùng qua SSH")
    parser.add_argument("--once", action="store_true", help="Dừng camera sau lần xác nhận đầu tiên và giữ kết quả trên màn hình")
    parser.add_argument("--interval", type=float, default=0.35, help="Số giây tối thiểu giữa hai lần bắt đầu xử lý")
    parser.add_argument("--threads", type=int, default=2, help="Số luồng CPU cho mỗi bộ xử lý ảnh")
    parser.add_argument("--conf", type=float, default=0.35, help="Ngưỡng phát hiện biển")
    parser.add_argument("--ocr-conf", type=float, default=0.40, help="Ngưỡng tin cậy cho mỗi vùng chữ")
    parser.add_argument("--width", type=int, default=640, help="Chiều rộng yêu cầu từ webcam")
    parser.add_argument("--height", type=int, default=480, help="Chiều cao yêu cầu từ webcam")
    args = parser.parse_args()
    if args.camera < 0 or min(args.threads, args.width, args.height) <= 0:
        parser.error("Chỉ số camera phải >= 0, kích thước và số luồng phải > 0.")
    if not math.isfinite(args.interval) or args.interval < 0 or not (0 < args.conf < 1 and 0 <= args.ocr_conf <= 1):
        parser.error("Khoảng thời gian phải >= 0, conf nằm trong (0,1), ocr-conf nằm trong [0,1].")

    if args.image and not args.image.is_file():
        parser.error(f"Không tìm thấy ảnh {args.image}")
    if args.once and (args.camera_only or args.image):
        parser.error("--once dùng khi nhận diện từ webcam.")
    if args.camera_only:
        from camera_ui import run_camera
        run_camera(args.camera, True, args.headless, args.interval, None, args.width, args.height)
        return

    recognizer = build_reader(args.conf, args.ocr_conf, args.threads)
    if args.image:
        import cv2
        import numpy as np

        frame = cv2.imdecode(np.fromfile(args.image, dtype=np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise ValueError(f"Không đọc được ảnh {args.image}")
        _, status = recognizer.analyze(frame, single_image=True)
        print(status)
    else:
        from camera_ui import run_camera
        stop_when = (lambda: bool(recognizer.last_announced)) if args.once else None
        run_camera(args.camera, False, args.headless, args.interval, recognizer.analyze,
                   args.width, args.height, stop_when=stop_when)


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
