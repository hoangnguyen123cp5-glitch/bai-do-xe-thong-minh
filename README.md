# Nhận diện biển số Việt Nam bằng webcam USB

Demo cho một xe dừng tại cổng bãi đỗ. YOLOv8n tìm biển trong khung hình. Chương trình cắt vùng đó từ ảnh camera gốc rồi dùng EasyOCR để đọc chữ và số. Cả hai chạy trên CPU. Kết quả được hiện trên màn hình và in ra terminal khi xác nhận.

Phần thiết kế cổng và bảng hiển thị có [sơ đồ sáu ô đỗ](so-do-chi-dan-o-do.svg) và [bảng thanh ghi Modbus RTU cho Pi 3B và 2×ESP32](thiet-ke-chi-dan-modbus.md). Mã nguồn điều phối tương ứng nằm ở `modbus_rtu.py`, `parking_controller.py`, `dieu_phoi_bai_xe.py`, giao diện bảo vệ `giao_dien_bao_ve.py` và firmware `firmware_esp32/esp32_modbus_gate/esp32_modbus_gate.ino`.

## Chạy trên laptop Windows đang dùng

Cắm webcam USB, đóng ứng dụng Camera hoặc cuộc gọi đang sử dụng webcam. Mở PowerShell và chạy:

```powershell
cd "C:\Users\hoang\Desktop\Bãi đỗ xe"
.\.venv\Scripts\python.exe nhan_dien.py --camera-only --camera 1
```

Che ống kính **webcam USB** bằng tay. Nếu hình tối đi, bạn đã chọn đúng camera. Nếu thấy hình từ camera tích hợp hoặc gặp lỗi mở thiết bị, nhấn **Q** hoặc **Esc**, thử lại với `--camera 0` rồi `--camera 2`. Dùng đúng chỉ số tìm được ở lệnh sau:

```powershell
.\.venv\Scripts\python.exe nhan_dien.py --camera 1
```

Để thử **một lượt** rồi đối chiếu kết quả, chạy `.\.venv\Scripts\python.exe nhan_dien.py --camera 1 --once`. Khi một biển được xác nhận, chương trình nhả webcam, dừng nhận diện và giữ khung hình kết quả cho đến khi bạn nhấn **Q** hoặc **Esc**. Trên Pi, thêm `--once` vào lệnh webcam tương tự. Khi dùng qua SSH với `--headless --once`, chương trình in kết quả rồi thoát.

Đưa từng xe vào khung. Đặt camera gần ngang biển, đủ sáng, sao cho đọc được cả biển bằng mắt. Bên trái là hình trực tiếp, bên phải là khung hình vừa được xử lý.

| Trạng thái | Ý nghĩa |
| --- | --- |
| Chưa thấy biển | Đưa biển gần camera hơn, để đủ bốn góc và tránh phản quang. |
| Khung vàng, chưa đọc đủ ký tự | YOLO đã tìm thấy biển. Giữ xe đứng yên, lấy nét vào chữ và kiểm tra độ sáng. |
| Đang đối chiếu | OCR đã đọc được chuỗi. Giữ xe trong khung thêm một lúc. |
| Biển chạm mép ảnh | Đưa cả biển vào khung để chương trình có thể kiểm tra đủ ký tự. |
| Khung xanh, Đã xác nhận | Lần đọc hiện tại trùng ít nhất 3 lần trong 5 lần xử lý gần nhất. Kiểm tra cả chuỗi với biển trước camera. |

Số mili giây cạnh kết quả là thời gian xử lý **một khung hình**. Chương trình ưu tiên một xe trong khung và chờ khi thấy nhiều biển. Bộ lọc OCR chấp nhận các dạng biển dân sự phổ biến của mô hình, gồm biển một hoặc hai dòng như `30A-123.45`, `59-A1 / 123.45`, `50LD-044.11` và một số dạng đuôi 4 số. Ảnh mờ vẫn có thể gây nhầm ký tự dù các lần đọc trùng nhau.

**Thử ảnh có sẵn.** Dự án kèm biển mẫu `bien_mau.png`. Lệnh dưới đây đọc trực tiếp tệp và in `30A12345` trong PowerShell. Bạn cũng có thể mở ảnh này trên điện thoại để thử qua webcam hoặc thay tên tệp bằng đường dẫn tới một ảnh xe thật.

```powershell
.\.venv\Scripts\python.exe nhan_dien.py --image bien_mau.png
```

## Chuyển sang Raspberry Pi 3B

Dùng Raspberry Pi OS **64-bit** (ví dụ Bookworm Lite/Desktop với Python 3.11) để cài được bánh xe PyTorch `aarch64`. Vì **Raspberry Pi 3B chỉ có 1 GB RAM**, cần bật tối thiểu **1024 MB swap** trước khi nạp PyTorch + EasyOCR và chỉ dùng **`--threads 1 --interval 0.85`** (các chương trình `dieu_phoi_bai_xe.py` và `giao_dien_bao_ve.py` đã tự động đặt mặc định này khi phát hiện kiến trúc ARM Linux):

```bash
# Tăng swap lên 1024 MB trên Pi 3B (chỉ cần chạy 1 lần)
sudo sed -i 's/^CONF_SWAPSIZE=.*/CONF_SWAPSIZE=1024/' /etc/dphys-swapfile
sudo systemctl restart dphys-swapfile
```

Sao chép các tệp `.py`, `requirements.txt`, `bien_mau.png`, `yolov8n_biensoxe.onnx` và thư mục `models_ocr` từ laptop vào `~/bai-do-xe` trên Pi 3B rồi tạo môi trường ảo:

```bash
cd ~/bai-do-xe
uname -m
sudo apt update
sudo apt install -y python3-venv python3-tk libgomp1 v4l-utils
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install torch==2.11.0 torchvision==0.26.0 --index-url https://download.pytorch.org/whl/cpu
.venv/bin/python -m pip install -r requirements.txt pyserial
.venv/bin/python nhan_dien.py --image bien_mau.png
v4l2-ctl --list-devices
```

`uname -m` cần hiện `aarch64`. Tìm webcam USB trong danh sách thiết bị. Nếu nó dùng `/dev/video0`, chạy các lệnh dưới đây trên Pi 3B (dùng `--threads 1` để tiết kiệm ~150 MB RAM):

```bash
.venv/bin/python nhan_dien.py --camera-only --camera 0
.venv/bin/python nhan_dien.py --camera 0 --width 640 --height 480 --threads 1 --interval 0.85
```

Đóng cửa sổ thử camera bằng **Q** trước khi chạy lệnh thứ hai. Nếu kết nối qua **SSH**, dùng chế độ terminal:

```bash
.venv/bin/python nhan_dien.py --camera-only --camera 0 --headless
.venv/bin/python nhan_dien.py --camera 0 --threads 2 --interval 0.7 --headless
```

Lệnh đầu đọc một khung và in độ phân giải. Lệnh sau in biển đã xác nhận. Nhấn **Ctrl+C** để dừng. `--interval 0.7` đặt khoảng nghỉ tối thiểu giữa thời điểm bắt đầu hai lần phân tích. Mỗi lần chỉ xử lý một ảnh, tốc độ thực tế tùy Pi và kích thước vùng biển. Khi đánh giá, thử vài lượt với cả biển một dòng và hai dòng, ghi lại chuỗi đúng, chuỗi chương trình đọc và thời gian đến khi xác nhận.

## Cài mới trên một laptop Windows khác

Cài Python 3.11 hoặc 3.12 **64-bit** với Tcl/Tk và Python launcher. Trong thư mục dự án, ví dụ với Python 3.11:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -X utf8 -m pip install --upgrade pip
.\.venv\Scripts\python.exe -X utf8 -m pip install torch==2.11.0 torchvision==0.26.0 --index-url https://download.pytorch.org/whl/cpu
.\.venv\Scripts\python.exe -X utf8 -m pip install -r requirements.txt
```

Nếu Windows báo không mở được camera ở mọi chỉ số, kiểm tra **Settings → Privacy & security → Camera → Let desktop apps access your camera**, sau đó thử lại chế độ `--camera-only`.

## Bàn điều hành Web hiện đại (Khuyên dùng — mở trên Laptop, Pi 3B hoặc Điện thoại)

Khởi chạy máy chủ Web không cần cài thêm thư viện ngoài:

```powershell
cd "C:\Users\hoang\Desktop\Bãi đỗ xe"
.\.venv\Scripts\python.exe web_bao_ve.py
```

Sau đó mở trình duyệt truy cập **`http://127.0.0.1:8080`** (hoặc địa chỉ `http://<IP-LAN>:8080` in trên terminal để mở từ điện thoại cùng Wi-Fi). Khi nối mạch USB–RS-485 thật, thêm `--port COM4` (hoặc `--port /dev/ttyUSB0` trên Pi 3B).

### Cổng ra chế độ LAI và màn hình bảo vệ `/guard`

- Xe ra **khớp lượt vào** (khách lượt hoặc vé tháng còn hạn): hệ thống tự mở barie cổng ra, ghi phí của lượt vào bảng `visits` (cột `fee`, `customer_kind`, `link_visit_id`).
- Xe ra **không khớp** (không có lượt vào, thẻ RFID và biển số lệch nhau, vé tháng hết hạn): barie **giữ đóng**, tạo lượt `EXIT_HOLD`, LED cổng ra hiện *CHỜ KIỂM TRA*; bảo vệ quyết định trên `/guard` (Enter = cho qua, Esc = từ chối, F2 = sửa biển, F4 = mất thẻ / mở thủ công có lý do).
- Muốn khách lượt phải chờ bảo vệ xác nhận đã thu tiền: đặt `hold_for_payment = 1` qua `POST /api/tariff`.
- Bảng giá mặc định trong `bang_gia.py` (**giá trị DEMO, cần chốt lại**): 5.000 đ cho 120 phút đầu, 3.000 đ mỗi giờ tiếp theo, miễn phí nếu ra trong 5 phút, phạt mất thẻ 50.000 đ.
- Mọi thao tác của bảo vệ và việc kết ca được lưu trong SQLite (bảng `events`, `shifts`); trang `/admin` sẽ đọc từ các bảng này.

| Phương thức | Endpoint | Việc |
|---|---|---|
| GET | `/api/guard?actor=<tên>` | Xe đang ở cổng ra, lượt chờ, 5 lượt gần nhất, xe trong bãi, bảng giá, ca đang mở |
| POST | `/api/guard/approve` · `/reject` · `/correct-plate` | Duyệt / từ chối / sửa biển cho lượt đang bị giữ |
| POST | `/api/guard/manual-open` · `/lost-ticket` | Mở thủ công (bắt buộc lý do) · xử lý mất thẻ (bắt buộc giấy tờ đối chiếu) |
| POST | `/api/shift/open` · `/api/shift/close` | Mở ca · kết ca và đối soát tiền mặt |
| GET/POST | `/api/tariff`, `/api/monthly-pass(es)`, GET `/api/events`, `/api/shifts` | Bảng giá, vé tháng, nhật ký, lịch sử ca |
| GET | `/api/snapshot/<visit_id>.jpg` | Ảnh khung hình lưu khi camera gửi biển số của lượt đó |

Khi máy chủ không chạy, `/guard` báo **mất kết nối** và không giả vờ điều khiển barie; nút *Chế độ DEMO* ở chân trang chỉ để xem thử giao diện bằng dữ liệu mẫu.

Sau khi sửa giao diện React, build lại rồi commit cả `parkhub-web/dist/`:

```powershell
cd parkhub-web
npm run build
```

## Bàn điều hành trực quan cho bảo vệ (Tkinter)

Mở giao diện điều hành trực quan ở chế độ **TEST mô phỏng** (không cần cắm mạch RS-485 hay webcam vẫn thử được đầy đủ sơ đồ 6 ô, mũi tên dẫn đường, 2 bảng LED, đọc ảnh biển mẫu/ảnh chọn từ máy và xử lý ngoại lệ):

```powershell
.\.venv\Scripts\python.exe giao_dien_bao_ve.py
```

Trên giao diện TEST:
- Bấm **Nạp mẫu B2 (A1,A2,B1 có xe)** rồi bấm **Thử biển mẫu (30A)** hoặc **Cấp ô & Mở Cổng Vào** để quan sát barie nâng, LED chuyển `ĐANG MỞ CỔNG` → `RẼ PHẢI → B2 / Ô THỨ 2`, mũi tên dẫn đường và xe tự đỗ vào `B2`.
- **Click chuột trái** trực tiếp vào từng ô trên sơ đồ mặt bằng để bật/tắt cảm biến `Có xe / Trống`, **click chuột phải** để giả lập `Lỗi cảm biến` (ví dụ: bỏ chọn tự động chuyển bước cổng, cho xe dừng trước cổng đang mở rồi click vào `B2` để thấy hệ thống tự đổi tuyến sang `A3`).
- Click chọn một lượt trong bảng dưới để **Xác nhận đỗ ô thực tế** (khi xe đỗ nhầm ô / quá hạn) hoặc **Hủy lượt / Trả ô giữ**.
- Khi nối cổng USB–RS-485 thật, chạy `.\.venv\Scripts\python.exe giao_dien_bao_ve.py --port COM3` (hoặc `/dev/ttyUSB0` trên Pi).

## Điều phối ô đỗ và cổng Modbus RTU (CLI)

Chạy thử ngay trên laptop toàn bộ kịch bản giữ ô `B2` (lượt 105, lệnh 41), nâng/hạ barie, cập nhật cảm biến ô và luồng xe ra trên bus RS-485 ảo (có thể kèm ảnh biển mẫu):

```powershell
.\.venv\Scripts\python.exe dieu_phoi_bai_xe.py --demo --image bien_mau.png
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Ghép webcam thật với bus ESP32 mô phỏng để thử trên laptop khi chưa cắm mạch RS-485:

```powershell
.\.venv\Scripts\python.exe dieu_phoi_bai_xe.py --simulate-bus --camera 1 --lane in
```

Khi nối bộ chuyển **USB–RS-485** thật (19.200 baud, `8E1`), truyền tên cổng (`COM3` trên Windows hoặc `/dev/ttyUSB0` trên Raspberry Pi 3B):

```bash
.venv/bin/python -m pip install pyserial
.venv/bin/python dieu_phoi_bai_xe.py --port /dev/ttyUSB0 --camera 0 --lane in --auth-mode combined
```

Với hai mạch ESP32, cài 3 thư viện trong **Arduino IDE → Library Manager**: **`MFRC522`** (by GithubCommunity), **`Adafruit SSD1306`** (kèm **`Adafruit GFX Library`**) và **`LiquidCrystal I2C`** (by Frank de Brabander), sau đó mở `firmware_esp32/esp32_modbus_gate/esp32_modbus_gate.ino`:
- Giữ `#define UNIT_ID 1` khi nạp cho **ESP32 cổng vào** (`RFID RC522`, `Servo SG90` chân 13, `OLED SSD1306 0.96"` I2C chân 21/22, `IR1/IR2` chân 32/33, `RS485` chân 16/17).
- Đổi thành `#define UNIT_ID 2` khi nạp cho **ESP32 cổng ra** (`RFID RC522`, `Servo SG90` chân 13, `LCD 1602` I2C chân 21/22 tự nhận `0x27`/`0x3F`, `IR1/IR2` chân 32/33, `RS485` chân 16/17).

## Mô hình và mã nguồn

- `nhan_dien.py` nạp YOLOv8n bằng OpenCV DNN, bỏ phần đệm để đưa tọa độ về ảnh gốc và gọi OCR trên ảnh cắt.
- `plate_reader.py` ghép các mảnh chữ từ trái sang phải, dòng trên trước dòng dưới, lọc kết quả và đối chiếu nhiều lần đọc.
- Với biển hai dòng, nếu tách được các ký tự, chương trình đọc riêng hai dòng và giới hạn dòng dưới ở các chữ số. Khi hình dạng nét chữ mâu thuẫn với kết quả `1` hoặc `6`, OCR đọc lại ký tự đó trước khi chấp nhận.
- `camera_ui.py` đọc webcam và hiển thị kết quả. Ảnh chỉ được xử lý trong bộ nhớ.
- `modbus_rtu.py` đóng gói khung nhị phân Modbus RTU (`FC03`, `FC04`, `FC16`, CRC-16), bảng thanh ghi 16/32-bit, driver USB–RS-485 và bộ mô phỏng ESP32.
- `parking_controller.py` lưu lượt xe vào/ra bằng giao dịch SQLite, chọn/giữ ô theo thứ tự ưu tiên `A1, B1, A2, B2, A3, B3`, gửi lại lệnh quá hạn, tự đổi đích khi xe còn trước cổng và đối soát khởi động.
- `dieu_phoi_bai_xe.py` kết nối luồng webcam nhận diện biển với vòng quét Modbus RTU 200 ms.
- `giao_dien_bao_ve.py` là bàn điều hành Tkinter cho bảo vệ.
- `web_bao_ve.py` và thư mục `web_ui/` là giao diện Web SCADA hiện đại (sơ đồ 6 ô SVG động, mũi tên chỉ đường phát sáng, thanh barie xoay mở, mô phỏng màn hình OLED `#01` & LCD 1602 `#02`, tải/kéo thả ảnh biển số, quẹt thẻ RC522).
- `firmware_esp32/esp32_modbus_gate/esp32_modbus_gate.ino` là firmware Arduino cho hai thiết bị ESP32 (`01` và `02`) trên đường RS-485.
- `yolov8n_biensoxe.onnx` là mô hình một lớp `plate`, đầu vào cố định 224 × 224. Đặt biển đủ gần đặc biệt quan trọng ở kích thước này. SHA-256 của tệp là `28c4c12958f705ae658c6901f2e9e755a7e03f629a73c23750c7d37761af31dd`. Nếu cần tải lại, lưu tệp về cùng thư mục với tên `yolov8n_biensoxe.onnx`. [Thông tin mô hình](https://huggingface.co/neitpm/vn-plate-detection-benchmark) · [Tải đúng bản trọng số](https://huggingface.co/neitpm/vn-plate-detection-benchmark/resolve/32c17e600e7de2a8074ff19bbf642a2f7eda50ca/weights/yolov8n_edge.onnx).
- `models_ocr` chứa các trọng số của EasyOCR. Nếu thiếu, lần chạy nhận diện đầu cần Internet để tải. [EasyOCR](https://github.com/JaidedAI/EasyOCR) · [Các phiên bản PyTorch CPU](https://pytorch.org/get-started/previous-versions/).
