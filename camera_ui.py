"""USB camera capture and optional preview for the license plate reader."""

import sys
import time
from concurrent.futures import ThreadPoolExecutor

import cv2


def _open_camera(index, width, height):
    if sys.platform == "win32":
        backends = [cv2.CAP_DSHOW, cv2.CAP_MSMF]
    elif sys.platform.startswith("linux"):
        backends = [cv2.CAP_V4L2]
    else:
        backends = [cv2.CAP_ANY]

    for backend in backends:
        try:
            capture = cv2.VideoCapture(index, backend)
        except cv2.error:
            continue
        keep = False
        try:
            if not capture.isOpened():
                continue
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
            if backend == cv2.CAP_V4L2:
                capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            # Some USB devices need a few reads after changing resolution.
            for _ in range(8):
                ok, frame = capture.read()
                if ok and frame is not None and frame.size:
                    keep = True
                    return capture, frame
                time.sleep(0.05)
        except cv2.error:
            continue
        finally:
            if not keep:
                capture.release()
    raise RuntimeError(
        f"Không đọc được camera {index}. Kiểm tra cáp USB, đóng ứng dụng "
        "đang dùng camera và thử chỉ số camera khác."
    )


class _Preview:
    def __init__(self, camera_only):
        try:
            import tkinter as tk
            from PIL import Image, ImageTk
        except ImportError as error:
            raise RuntimeError(
                "Thiếu Tkinter hoặc Pillow ImageTk. Trên Pi cài python3-tk, "
                "hoặc dùng --headless."
            ) from error
        try:
            self.root = tk.Tk()
        except tk.TclError as error:
            raise RuntimeError(
                "Không mở được cửa sổ. Trên Pi qua SSH hãy dùng --headless."
            ) from error
        self.image = Image
        self.image_tk = ImageTk
        self.running = True
        self.root.title("Webcam USB | Nhận diện biển số")
        columns = 1 if camera_only else 2
        self.bounds = (
            min(640, max(1, (self.root.winfo_screenwidth() - 40) // columns)),
            min(480, max(1, self.root.winfo_screenheight() - 150)),
        )
        self.live = tk.Label(self.root)
        self.live_title = tk.Label(self.root, text="Camera trực tiếp")
        self.live_title.grid(row=0, column=0)
        self.live.grid(row=1, column=0)
        if not camera_only:
            tk.Label(self.root, text="Khung hình vừa phân tích").grid(row=0, column=1)
            self.result = tk.Label(self.root)
            self.result.grid(row=1, column=1)
        self.status = tk.Label(self.root, text="Nhấn Q hoặc Esc để đóng.")
        self.status.grid(row=2, columnspan=columns)
        self.root.protocol("WM_DELETE_WINDOW", self.stop)
        for key in ("q", "Q", "<Escape>"):
            self.root.bind(key, self.stop)

    def stop(self, event=None):
        self.running = False
        self.root.quit()

    def show(self, widget, frame):
        rgb = self.image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        rgb.thumbnail(self.bounds, self.image.Resampling.BILINEAR)
        photo = self.image_tk.PhotoImage(rgb, master=self.root)
        widget.configure(image=photo)
        widget.image = photo  # Tk needs a live Python reference to the image.


def run_camera(index, camera_only, headless, interval, analyze, width, height, stop_when=None):
    """Preview camera frames and run at most one analysis at a time."""
    if not camera_only and analyze is None:
        raise ValueError("Thiếu hàm phân tích biển số.")
    capture, frame = _open_camera(index, width, height)
    preview = None
    worker = None
    try:
        print(f"Camera {index}: {frame.shape[1]} x {frame.shape[0]} px.", flush=True)
        if headless and camera_only:
            return
        if not headless:
            preview = _Preview(camera_only)
        if not camera_only:
            worker = ThreadPoolExecutor(max_workers=1)
        pending = None
        next_analysis = next_preview = 0.0
        last_frame_at = time.monotonic()
        while True:
            if preview:
                preview.root.update()
                if not preview.running:
                    break
            if pending is not None and pending.done():
                annotated, status = pending.result()
                pending = None
                if preview:
                    preview.show(preview.result, annotated)
                    preview.status.configure(text=status)
                if stop_when and stop_when():
                    capture.release()
                    capture = None
                    if preview:
                        preview.live_title.configure(text="Camera đã dừng")
                        preview.status.configure(text=f"{status}  •  Nhấn Q hoặc Esc để đóng.")
                        preview.root.mainloop()
                    break
            now = time.monotonic()
            if frame is not None and frame.size:
                last_frame_at = now
                if preview and now >= next_preview:
                    preview.show(preview.live, frame)
                    next_preview = now + 1 / 15
                if worker and pending is None and now >= next_analysis:
                    # OpenCV gives each read its own ndarray. The next read and
                    # the live preview never draw on this analysis frame.
                    pending = worker.submit(analyze, frame)
                    next_analysis = now + interval
            elif now - last_frame_at >= 2:
                raise RuntimeError("Camera đã ngừng gửi ảnh. Kiểm tra kết nối USB.")
            else:
                time.sleep(0.03)
            try:
                ok, frame = capture.read()
            except cv2.error as error:
                raise RuntimeError("Mất kết nối với webcam USB.") from error
            if not ok:
                frame = None
    except KeyboardInterrupt:
        pass
    finally:
        if capture is not None:
            capture.release()
        if preview:
            preview.root.destroy()
        if worker:
            worker.shutdown(wait=True)
