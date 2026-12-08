# Chỉ dẫn ô đỗ và bảng thanh ghi Modbus RTU

Raspberry Pi 3B nhận diện biển số, đối chiếu thẻ RFID RC522, giữ ô cho từng lượt xe và lưu lượt vào/ra bằng SQLite. Thiết kế dùng hai ESP32 trên cùng đường RS-485:
- Thiết bị `01` (cổng vào): đọc thẻ **RFID RC522**, điều khiển barie **Servo SG90** (`GPIO 13`), đọc cảm biến **IR1** trước barie (`GPIO 32`) & **IR2** sau barie (`GPIO 33`), và hiển thị hướng ô đỗ trên màn hình **OLED SSD1306 0.96" I2C** (`SDA=21, SCL=22`).
- Thiết bị `02` (cổng ra): đọc thẻ **RFID RC522**, điều khiển barie **Servo SG90** (`GPIO 13`), đọc **IR1 / IR2** (`GPIO 32 / 33`), và hiển thị lời mời ra trên **LCD 1602 I2C** (`SDA=21, SCL=22`).
- Trạng thái 6 ô đỗ (`A1–A3`, `B1–B3`) có thể lấy từ cảm biến vật lý, từ bộ quản lý trạng thái theo lượt trên Pi 3B (`slot_mode="software"`), hoặc từ camera soi bãi (giai đoạn mở rộng).

## Mặt bằng và cách chọn ô

![Nhìn theo chiều xe vào, B2 là ô thứ hai bên phải. A1, A2 và B1 đã có xe.](so-do-chi-dan-o-do.svg)

Xe đi từ cổng vào tới cuối lối giữa. Số 1 là vị trí gần cổng nhất. Thứ tự ưu tiên đề xuất là **A1, B1, A2, B2, A3, B3**. Khi hai ô cách cổng như nhau, Pi ưu tiên dãy A. ESP32 suy ra hướng từ mã ô theo bảng sau.

| Ô | Mã ô gửi qua mạng | Bit cảm biến | Hướng nhìn từ cổng vào |
|---|---:|---:|---|
| A1 | 1 | 0 | Trái, ô thứ nhất |
| A2 | 2 | 1 | Trái, ô thứ hai |
| A3 | 3 | 2 | Trái, ô thứ ba |
| B1 | 4 | 3 | Phải, ô thứ nhất |
| B2 | 5 | 4 | Phải, ô thứ hai |
| B3 | 6 | 5 | Phải, ô thứ ba |

Mã ô `0` nghĩa là chưa cấp ô hoặc đang xử lý xe ra. Pi chỉ cấp những ô có dữ liệu cảm biến còn mới, đã ổn định, đang trống và chưa giữ cho lượt khác. Pi lưu quan hệ giữa mã lượt, biển và ô. Thao tác chọn rồi giữ ô phải hoàn tất trong cùng một giao dịch trước khi gửi lệnh mở.

```text
available_mask = valid_mask & ~(occupied_mask | reserved_mask) & 0x003F
available_count = số bit 1 trong available_mask
```

| Thời điểm | Trạng thái ô và nội dung LED cổng vào |
|---|---|
| A1, A2 và B1 đang có xe | Ba ô có thể cấp là B2, A3, B3. LED chờ hiện “CÒN 3 CHỖ”. |
| Pi xác nhận biển và giữ B2 | Hai ô còn cấp được là A3, B3. Khi barie đang nâng, LED hiện “ĐANG MỞ CỔNG”. Khi xác nhận mở hết, LED hiện “RẼ PHẢI → B2”, dòng dưới “Ô THỨ 2”. |
| Xe qua cổng | ESP32 ghi mã lượt đã qua. Pi ghi giờ vào và duy trì việc giữ B2 trong lúc xe đang đi đến ô. Khi chu kỳ cổng kết thúc, LED có thể phục vụ xe kế tiếp. |
| Cảm biến B2 báo có xe ổn định | Nếu khớp với lượt đang chờ đỗ, Pi cập nhật B2 có xe và xóa việc giữ B2 trong cùng một giao dịch. Số ô còn cấp được vẫn là 2. |
| Xe rời B2 | Khi cảm biến B2 báo trống ổn định và B2 không còn lượt giữ, Pi đưa B2 trở lại danh sách có thể cấp. Giờ ra được ghi riêng khi xe qua cổng ra. |

**Nếu B2 đổi trạng thái**, Pi xử lý theo vị trí của xe. Trước khi phát lệnh mở, Pi có thể chọn lại ô và cập nhật lượt. Nếu lệnh mở đã gửi nhưng chưa biết kết quả, Pi đọc lại trạng thái cổng trước khi quyết định. Nếu xe vẫn đứng ở cổng và cần đổi đích, Pi giữ ô mới, giải phóng ô cũ cho lượt đó và gửi lệnh cập nhật LED với cùng mã lượt. Sau khi xe đã qua bảng LED, Pi đánh dấu trường hợp cần kiểm tra nếu ô dự kiến và cảm biến không khớp. Cảm biến ô cho biết có xe hoặc trống. Việc xác định chính xác biển nào đỗ nhầm cần người vận hành hoặc nguồn nhận diện bổ sung.

Nếu xe bỏ lượt trước khi Pi phát lệnh mở, Pi hủy lượt và trả ô đã giữ. Nếu xe đã qua cổng nhưng ô đích vẫn trống sau thời gian dự kiến, Pi đánh dấu lượt để kiểm tra trước khi cấp lại ô.

## Quy ước truyền

Pi là Modbus RTU client qua bộ chuyển USB–RS-485. Cấu hình khởi đầu đề xuất là 19.200 baud, 8E1 trên cả ba thiết bị. Các địa chỉ bên dưới là **offset PDU thập phân, bắt đầu từ 0**. Hai thiết bị dùng chung bảng địa chỉ. Ví dụ, holding offset 0 thường được phần mềm HMI ghi là `40001`, input offset 0 là `30001`. Một thanh ghi là 16 bit. Với số 32 bit, dự án quy ước word cao trước, word thấp sau. Mã lượt và số thứ tự lệnh bắt đầu từ 1, giá trị 0 dành cho “chưa có”.

### Pi ghi lệnh và nội dung LED

Gửi **FC16 (0x10), bắt đầu tại offset 0, đúng 8 thanh ghi**. Firmware kiểm tra toàn bộ yêu cầu rồi áp dụng một lần. Một yêu cầu ghi lẻ hoặc ghi thiếu không kích hoạt cơ cấu. Có thể dùng FC03 để đọc lại các giá trị holding. Phản hồi FC16 xác nhận đã ghi khối dữ liệu. Kết quả xử lý lệnh và vị trí thực tế của barie được đọc bằng FC04. [Đặc tả Modbus, các mục 6.3, 6.4 và 6.12](https://www.modbus.org/docs/Modbus_Application_Protocol_V1_1b3.pdf)

| Holding offset | Trường | Kiểu | Giá trị |
|---|---|---|---|
| 0–1 | `CMD_SEQ` | U32 | Số thứ tự tăng theo từng ESP32. Gửi lại cùng lệnh dùng lại số này. |
| 2–3 | `VISIT_ID` | U32 | Mã lượt xe. Giá trị 0 dùng cho thông báo chung khi cổng rảnh. |
| 4 | `OP` | U16 | 1 cập nhật LED, 2 yêu cầu mở cổng. ESP32 tự đóng khi đã xác nhận xe qua và vùng chắn trống. |
| 5 | `LED_MODE` | U16 | 0 hiện số chỗ, 1 đang đọc biển, 2 chỉ ô đỗ, 3 bãi đầy, 4 chờ kiểm tra, 5 mời xe ra, 6 chờ có ô có thể cấp. |
| 6 | `SLOT_ID` | U16 | 1–6 theo bảng mặt bằng. Dùng 0 khi không chỉ ô, gồm cả lệnh mở cổng ra. |
| 7 | `AVAILABLE_COUNT` | U16 | 0–6 ô có thể cấp sau khi đã trừ ô giữ. `0xFFFF` nghĩa là chưa xác định. |

ESP32 dùng trạng thái cổng để chọn nội dung thực sự hiện trên LED. Các mã màn hình bổ sung là **7 đang mở, 8 đang đóng, 9 lỗi thiết bị hoặc mất kết nối**. Khi thanh chắn đang nâng, LED ưu tiên thông báo “ĐANG MỞ CỔNG”. Chỉ hiện lời mời đi hoặc mũi tên khi đã xác nhận vị trí mở bằng phản hồi tại cổng. Khi đang xử lý một lượt, ESP32 chỉ nhận cập nhật tuyến cho đúng `VISIT_ID` và khi xe còn ở phía trước cổng. Cổng ra dùng chế độ 5 khi vị trí mở đã được xác nhận.

### Pi đọc phản hồi, trạng thái cổng, cảm biến và thẻ RFID

Pi đọc **FC04 (0x04), bắt đầu tại offset 0, 20 thanh ghi** (13 thanh ghi trạng thái cổng `0–12` và 7 thanh ghi RFID RC522 `13–19`). ESP32 trả về một bản chụp nhất quán cho cả khối, kể cả các trường hai word và UID nhiều word. Pi có thể bắt đầu bằng chu kỳ đọc khoảng 200 ms cho mỗi thiết bị rồi đo lại trên mô hình.

| Input offset | Trường | Kiểu | Giá trị |
|---|---|---|---|
| 0–1 | `ACK_SEQ` | U32 | Số thứ tự lệnh gần nhất đã được xử lý. |
| 2 | `RESULT` | U16 | Kết quả của `ACK_SEQ`. 0 chưa có, 1 chấp nhận, 2 cổng bận hoặc sai lượt, 3 dữ liệu không hợp lệ, 4 lỗi thiết bị hoặc ô đã mất hiệu lực. |
| 3 | `GATE_STATE` | U16 | 0 chưa rõ, 1 đóng, 2 đang mở, 3 mở hết, 4 đang đóng, 5 lỗi. |
| 4 | `GATE_INPUTS` | U16 | Bit 0 xe chờ trước cổng (`IR1`), bit 1 có vật trong vùng chắn, bit 2 xe tại cảm biến sau cổng (`IR2`), bit 3 hành trình mở hết, bit 4 hành trình đóng hết. |
| 5–6 | `LAST_PASSED_VISIT` | U32 | Mã lượt gần nhất đã hoàn tất trình tự xe đi qua. Giữ giá trị để Pi vẫn đọc được nếu bỏ lỡ một chu kỳ. |
| 7 | `OCCUPIED_MASK` | U16 | Tại thiết bị 01 (khi bật cảm biến ô cục bộ), bit 0–5 tương ứng A1, A2, A3, B1, B2, B3. Trả 0 khi Pi tự quản lý trạng thái 6 ô hoặc trên thiết bị 02. |
| 8 | `VALID_MASK` | U16 | Tại thiết bị 01 (khi bật cảm biến ô cục bộ), từng bit bằng 1 khi dữ liệu ô đó hợp lệ. Trả 0 khi không gắn cảm biến ô trên ESP32 hoặc trên thiết bị 02. |
| 9–10 | `ACTIVE_VISIT` | U32 | Mã lượt ESP32 đang xử lý. Bằng 0 khi cổng rảnh. |
| 11 | `LED_SHOWN` | U16 | Mã màn hình firmware đang xuất ra OLED / LCD, gồm các mã 0–9 ở trên. |
| 12 | `SLOT_SHOWN` | U16 | Mã ô firmware đang hiển thị. Giá trị 0 khi màn hình đang hiện thông báo khác. |
| 13–14 | `RFID_SEQ` | U32 | Bộ đếm số lần quẹt thẻ RFID RC522 tại cổng này (tăng 1 mỗi lần đặt thẻ mới; bằng 0 khi chưa quẹt thẻ từ lúc khởi động). |
| 15 | `RFID_UID_LEN` | U16 | Số byte thực tế của mã thẻ UID (`4` với thẻ Mifare Classic 1K đi kèm RC522, `7` với thẻ NTAG/Ultralight; `0` khi chưa có thẻ). |
| 16–19 | `RFID_UID` | 4×U16 | Tối đa 8 byte UID xếp từ byte đầu ở MSB của offset 16 (ví dụ UID 4 byte `A3 B1 4C 09` có `offset 16 = 0xA3B1`, `offset 17 = 0x4C09`, `offset 18 = 0`, `offset 19 = 0`). |

Các bit chưa định nghĩa bằng 0. Nếu mất liên lạc với thiết bị 01, Pi coi dữ liệu sáu ô là hết hiệu lực đến khi nhận lại bản chụp mới. LED hiện “BÃI ĐẦY” khi cả sáu cảm biến hợp lệ và đều báo có xe. Nếu mọi ô còn trống đều đã giữ, dùng “CHỜ CẤP Ô”. Nếu thiếu dữ liệu để cấp ô, dùng “CHỜ KIỂM TRA”.

## Ví dụ ghi và đọc cho ô B2

Với lượt 105, A1/A2/B1 có xe và B2 đã được giữ, Pi gửi lệnh mở số 41 tới thiết bị `01`.

```text
FC16  start=0  count=8  values=[0, 41, 0, 105, 2, 2, 5, 2]
                                seq=41  visit=105  OPEN  GUIDE  B2  còn 2
```

Khi `ACK_SEQ=41` và `RESULT=1`, ESP32 đã nhận mở cho lượt 105. Sau đó, `GATE_STATE=3`, `LED_SHOWN=2` và `SLOT_SHOWN=5` cho biết cổng đã mở hết và firmware đang xuất hướng B2. Khi `LAST_PASSED_VISIT=105`, Pi ghi nhận xe đã qua. Trước khi đỗ, `OCCUPIED_MASK=0x000B`, `VALID_MASK=0x003F` và `reserved_mask=0x0010` trên Pi. Khi B2 có xe, `OCCUPIED_MASK` thành `0x001B` và Pi xóa bit giữ B2 sau khi đối soát lượt. Cả hai thời điểm đều cho `available_mask=0x0024`, tương ứng A3 và B3.

**Gửi lại và khôi phục.** Pi chỉ chờ một lệnh trên mỗi thiết bị tại một thời điểm. Khi hết thời gian chờ, Pi kiểm tra `ACK_SEQ`, `ACTIVE_VISIT` và `LAST_PASSED_VISIT`. Nếu cần thử lại, gửi nguyên tám word cũ. ESP32 trả lại kết quả đã lưu cho cùng số thứ tự và cùng nội dung. Một lệnh LED mới dùng số thứ tự mới và giữ nguyên mã lượt. ESP32 chống mở lặp theo mã lượt, kể cả khi có lệnh LED xen giữa. Pi lưu sự kiện xe qua trước khi cấp lượt tiếp theo trên cùng cổng. Sau khi khởi động lại, hai đầu đối chiếu số lệnh, mã lượt đã lưu và trạng thái vật lý trước khi tiếp tục. Khi chưa đối chiếu được, giữ trạng thái “CHỜ KIỂM TRA”.
