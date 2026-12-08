/*
 * Firmware ESP32 Modbus RTU — Hệ thống Bãi đỗ xe thông minh (Raspberry Pi 3B + 2×ESP32).
 *
 * Khớp 100% sơ đồ đấu nối phần cứng:
 *   - RFID RC522 (SPI): SDA(SS)=GPIO 5, SCK=GPIO 19, MOSI=GPIO 18, MISO=GPIO 23, RST=GPIO 27
 *   - Servo SG90 (Barie): GPIO 13 (PWM 50 Hz trực tiếp bằng LEDC, tương thích ESP32 Core 2.x & 3.x)
 *   - I2C Display (SDA=GPIO 21, SCL=GPIO 22):
 *       + UNIT_ID = 1 (Cổng vào): OLED SSD1306 0.96" I2C (128x64, 3.3V)
 *       + UNIT_ID = 2 (Cổng ra) : LCD 1602 I2C (16x2, tự dò địa chỉ 0x27 / 0x3F)
 *   - Cảm biến hồng ngoại cổng (INPUT_PULLUP, tích cực mức LOW với FC-51 / E18-D80NK):
 *       + IR1 (trước barie): GPIO 32
 *       + IR2 (sau barie)  : GPIO 33
 *   - RS-485 tự động đảo chiều: ESP32 RX2 = GPIO 16, ESP32 TX2 = GPIO 17 (19.200 baud, 8E1)
 *
 * Thư viện cần cài trong Arduino IDE (Library Manager):
 *   - MFRC522 (by GithubCommunity)
 *   - Khi nạp UNIT_ID = 1: Adafruit GFX Library + Adafruit SSD1306
 *   - Khi nạp UNIT_ID = 2: LiquidCrystal I2C (by Frank de Brabander)
 */

#include <Arduino.h>
#include <SPI.h>
#include <Wire.h>
#include <MFRC522.h>

// ===================== CHỌN ĐỊA CHỈ CỔNG KHI NẠP =====================
#ifndef UNIT_ID
#define UNIT_ID 1  // Đặt 1 cho ESP32 CỔNG VÀO (OLED), đổi thành 2 cho ESP32 CỔNG RA (LCD 1602)
#endif

// Đặt 0 theo sơ đồ hiện tại (6 ô đỗ do Pi 3B quản lý phần mềm / camera ở giai đoạn 3).
#define ENABLE_LOCAL_SLOT_SENSORS 0

#if UNIT_ID == 1
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#else
#include <LiquidCrystal_I2C.h>
#endif

// ===================== SƠ ĐỒ CHÂN GPIO =====================
// 1. RFID RC522
static const int PIN_RFID_SS   = 5;
static const int PIN_RFID_SCK  = 19;
static const int PIN_RFID_MOSI = 18;
static const int PIN_RFID_MISO = 23;
static const int PIN_RFID_RST  = 27;

// 2. Servo SG90 làm thanh chắn barie
static const int PIN_SERVO          = 13;
static const int SERVO_CLOSED_ANGLE = 0;   // Đổi 0 <-> 90 nếu tay cần servo lắp ngược chiều
static const int SERVO_OPEN_ANGLE   = 90;

// 3. Màn hình I2C (OLED SSD1306 ở cổng vào #1 / LCD 1602 ở cổng ra #2)
static const int PIN_I2C_SDA = 21;
static const int PIN_I2C_SCL = 22;

// 4. Hai cảm biến hồng ngoại tại cổng (FC-51 / E18: có xe = LOW)
static const int PIN_IR1_FRONT = 32;
static const int PIN_IR2_AFTER = 33;
#define SENSOR_ACTIVE_LEVEL LOW

// 5. Module UART - RS485 tự động đảo chiều (không cần chân DE/RE; nếu dùng MAX485 thường thì đổi thành GPIO điều khiển)
static const uint32_t RS485_BAUD = 19200;
static const int PIN_RS485_RX = 16;
static const int PIN_RS485_TX = 17;
static const int PIN_RS485_DE = -1;

// Thời gian chống dội & hành trình (ms)
static const uint32_t IR_DEBOUNCE_MS         = 40;
static const uint32_t SERVO_TRAVEL_MS        = 650;
static const uint32_t PASS_CLEAR_DELAY_MS    = 350;   // Đợi đuôi xe thoát hẳn IR2 rồi mới hạ servo
static const uint32_t OPEN_IDLE_AUTOCLOSE_MS = 15000; // Tự đóng nếu xe không đi qua sau 15s và cổng trống
static const uint32_t BUS_WATCHDOG_MS        = 5000;
static const uint32_t RFID_POLL_INTERVAL_MS  = 60;
static const uint32_t RFID_REPEAT_GUARD_MS   = 2000;
static const uint32_t RFID_BANNER_SHOW_MS    = 2000;
static const uint32_t MODBUS_SILENT_US       = 2500;  // > 3.5 ký tự ở 19.200 baud 8E1

// ===================== HẰNG SỐ GIAO THỨC MODBUS =====================
enum ModbusFc : uint8_t {
  FC_READ_HOLDING   = 0x03,
  FC_READ_INPUT     = 0x04,
  FC_WRITE_MULTIPLE = 0x10,
};

enum ModbusExc : uint8_t {
  EXC_ILLEGAL_FUNCTION = 0x01,
  EXC_ILLEGAL_ADDRESS  = 0x02,
  EXC_ILLEGAL_VALUE    = 0x03,
};

enum CommandOp : uint16_t {
  OP_UPDATE_LED = 1,
  OP_OPEN_GATE  = 2,
};

enum LedMode : uint16_t {
  LED_AVAILABLE     = 0,
  LED_READING_PLATE = 1,
  LED_GUIDE_SLOT    = 2,
  LED_LOT_FULL      = 3,
  LED_WAIT_CHECK    = 4,
  LED_EXIT_INVITE   = 5,
  LED_WAIT_SLOT     = 6,
  LED_GATE_OPENING  = 7,
  LED_GATE_CLOSING  = 8,
  LED_DEVICE_ERROR  = 9,
};

enum CmdResult : uint16_t {
  RESULT_NONE                 = 0,
  RESULT_ACCEPTED             = 1,
  RESULT_BUSY_OR_WRONG_VISIT  = 2,
  RESULT_INVALID_DATA         = 3,
  RESULT_DEVICE_OR_SLOT_ERROR = 4,
};

enum GateState : uint16_t {
  GATE_UNKNOWN = 0,
  GATE_CLOSED  = 1,
  GATE_OPENING = 2,
  GATE_OPEN    = 3,
  GATE_CLOSING = 4,
  GATE_FAULT   = 5,
};

static const uint16_t IN_FRONT_MASK   = (1u << 0);
static const uint16_t IN_BARRIER_MASK = (1u << 1);
static const uint16_t IN_PAST_MASK    = (1u << 2);
static const uint16_t IN_OPEN_MASK    = (1u << 3);
static const uint16_t IN_CLOSED_MASK  = (1u << 4);
static const uint16_t ALL_SLOTS_MASK  = 0x003Fu;
static const uint16_t UNKNOWN_AVAIL   = 0xFFFFu;

static const uint8_t HOLDING_COUNT = 8;
static const uint8_t INPUT_COUNT   = 20;  // 0..12 chuẩn + 13..19 RFID RC522

// ===================== BỘ LỌC CHỐNG DỘI CẢM BIẾN IR =====================
struct DebouncedInput {
  int pin;
  bool rawState;
  bool stableState;
  uint32_t lastEdgeMs;
  uint32_t debounceMs;

  void begin(int gpio, uint32_t windowMs) {
    pin = gpio;
    debounceMs = windowMs;
    pinMode(pin, INPUT_PULLUP);
    bool active = (digitalRead(pin) == SENSOR_ACTIVE_LEVEL);
    rawState = active;
    stableState = active;
    lastEdgeMs = millis();
  }

  void update(uint32_t nowMs) {
    bool active = (digitalRead(pin) == SENSOR_ACTIVE_LEVEL);
    if (active != rawState) {
      rawState = active;
      lastEdgeMs = nowMs;
    } else if ((nowMs - lastEdgeMs) >= debounceMs) {
      stableState = rawState;
    }
  }
};

// ===================== ĐỐI TƯỢNG PHẦN CỨNG & TRẠNG THÁI =====================
static MFRC522 gRfid(PIN_RFID_SS, PIN_RFID_RST);

#if UNIT_ID == 1
static Adafruit_SSD1306 gOled(128, 64, &Wire, -1);
static bool gDisplayReady = false;
#else
static LiquidCrystal_I2C *gLcd = nullptr;
static bool gDisplayReady = false;
#endif

static DebouncedInput gIr1Front;
static DebouncedInput gIr2After;

static uint16_t gHolding[HOLDING_COUNT] = {0};

static uint32_t gAckSeq = 0;
static uint16_t gResult = RESULT_NONE;
static uint32_t gCachedSeq = 0;
static uint16_t gCachedWords[HOLDING_COUNT] = {0};
static uint16_t gCachedResult = RESULT_NONE;

static uint16_t gGateState = GATE_CLOSED;
static uint16_t gGateInputs = IN_CLOSED_MASK;
static uint32_t gLastPassedVisit = 0;
static uint32_t gActiveVisit = 0;
static uint32_t gLastOpenedVisit = 0;

static uint16_t gOccupiedMask = 0;
static uint16_t gValidMask = 0;

// Trạng thái thẻ RFID RC522 (offset input 13..19)
static uint32_t gRfidSeq = 0;
static uint16_t gRfidUidLen = 0;
static uint8_t  gRfidUidBytes[8] = {0};
static char     gRfidHexStr[17] = "";
static uint32_t gLastRfidPollMs = 0;
static uint32_t gLastRfidTapMs = 0;

static uint16_t gIdleLedMode = (UNIT_ID == 1) ? LED_WAIT_CHECK : LED_AVAILABLE;
static uint16_t gActiveLedMode = LED_WAIT_CHECK;
static uint16_t gActiveSlotId = 0;
static uint16_t gAvailableCount = UNKNOWN_AVAIL;

static bool     gReachedPastSensor = false;
static uint32_t gIr2ClearedSinceMs = 0;
static uint32_t gMotionStartedMs = 0;
static uint32_t gOpenedSinceMs = 0;
static uint32_t gLastBusOkMs = 0;

static char gLastLine1[24] = "";
static char gLastLine2[24] = "";
static char gLastHeader[24] = "";

static uint8_t  gRxBuf[64];
static size_t   gRxLen = 0;
static uint32_t gLastByteUs = 0;

// ===================== ĐIỀU KHIỂN SERVO SG90 (50 Hz PWM) =====================
static const uint32_t SERVO_PWM_FREQ = 50;
static const uint8_t  SERVO_PWM_RES  = 16;
static const uint8_t  SERVO_LEDC_CH  = 0;

static uint32_t angleToDuty(int angleDeg) {
  int clamped = constrain(angleDeg, 0, 180);
  // Xung chuẩn SG90: 500 us (0°) -> 2400 us (180°) trong chu kỳ 20.000 us (50 Hz)
  uint32_t pulseUs = 500u + static_cast<uint32_t>(clamped) * (2400u - 500u) / 180u;
  return (pulseUs * 65535u) / 20000u;
}

static void servoWriteAngle(int angleDeg) {
  uint32_t duty = angleToDuty(angleDeg);
#if defined(ESP_ARDUINO_VERSION_MAJOR) && (ESP_ARDUINO_VERSION_MAJOR >= 3)
  ledcWrite(PIN_SERVO, duty);
#else
  ledcWrite(SERVO_LEDC_CH, duty);
#endif
}

static void servoBegin() {
#if defined(ESP_ARDUINO_VERSION_MAJOR) && (ESP_ARDUINO_VERSION_MAJOR >= 3)
  ledcAttach(PIN_SERVO, SERVO_PWM_FREQ, SERVO_PWM_RES);
#else
  ledcSetup(SERVO_LEDC_CH, SERVO_PWM_FREQ, SERVO_PWM_RES);
  ledcAttachPin(PIN_SERVO, SERVO_LEDC_CH);
#endif
  servoWriteAngle(SERVO_CLOSED_ANGLE);
}

static void startOpeningGate(uint32_t nowMs) {
  gGateState = GATE_OPENING;
  gMotionStartedMs = nowMs;
  gIr2ClearedSinceMs = 0;
  servoWriteAngle(SERVO_OPEN_ANGLE);
}

static void startClosingGate(uint32_t nowMs) {
  gGateState = GATE_CLOSING;
  gMotionStartedMs = nowMs;
  servoWriteAngle(SERVO_CLOSED_ANGLE);
}

// ===================== TIỆN ÍCH SỐ, CRC & RS-485 =====================
static inline uint32_t unpackU32(uint16_t hi, uint16_t lo) {
  return (static_cast<uint32_t>(hi) << 16) | static_cast<uint32_t>(lo);
}

static inline void packU32(uint32_t val, uint16_t &hi, uint16_t &lo) {
  hi = static_cast<uint16_t>((val >> 16) & 0xFFFFu);
  lo = static_cast<uint16_t>(val & 0xFFFFu);
}

static uint16_t crc16Modbus(const uint8_t *data, size_t len) {
  uint16_t crc = 0xFFFFu;
  for (size_t i = 0; i < len; ++i) {
    crc ^= data[i];
    for (uint8_t b = 0; b < 8; ++b) {
      if (crc & 0x0001u) {
        crc = (crc >> 1) ^ 0xA001u;
      } else {
        crc >>= 1;
      }
    }
  }
  return crc;
}

static void rs485Send(const uint8_t *frame, size_t len) {
  if (PIN_RS485_DE >= 0) {
    digitalWrite(PIN_RS485_DE, HIGH);
    delayMicroseconds(60);
  }
  Serial2.write(frame, len);
  Serial2.flush();
  if (PIN_RS485_DE >= 0) {
    delayMicroseconds(60);
    digitalWrite(PIN_RS485_DE, LOW);
  }
}

static void sendException(uint8_t fc, uint8_t excCode) {
  uint8_t tx[5];
  tx[0] = UNIT_ID;
  tx[1] = static_cast<uint8_t>(fc | 0x80u);
  tx[2] = excCode;
  uint16_t crc = crc16Modbus(tx, 3);
  tx[3] = static_cast<uint8_t>(crc & 0xFFu);
  tx[4] = static_cast<uint8_t>((crc >> 8) & 0xFFu);
  rs485Send(tx, sizeof(tx));
}

// ===================== ĐỌC THẺ RFID RC522 =====================
static void pollRfidReader(uint32_t nowMs) {
  if ((nowMs - gLastRfidPollMs) < RFID_POLL_INTERVAL_MS) return;
  gLastRfidPollMs = nowMs;

  if (!gRfid.PICC_IsNewCardPresent() || !gRfid.PICC_ReadCardSerial()) {
    return;
  }

  uint8_t uidLen = gRfid.uid.size;
  if (uidLen >= 4) {
    if (uidLen > 8) uidLen = 8;
    bool sameUid = (uidLen == gRfidUidLen) && (memcmp(gRfidUidBytes, gRfid.uid.uidByte, uidLen) == 0);
    if (!sameUid || gRfidSeq == 0 || (nowMs - gLastRfidTapMs) >= RFID_REPEAT_GUARD_MS) {
      memset(gRfidUidBytes, 0, sizeof(gRfidUidBytes));
      memcpy(gRfidUidBytes, gRfid.uid.uidByte, uidLen);
      gRfidUidLen = uidLen;
      gRfidSeq++;
      gLastRfidTapMs = nowMs;

      for (uint8_t i = 0; i < uidLen; ++i) {
        snprintf(&gRfidHexStr[i * 2], 3, "%02X", gRfidUidBytes[i]);
      }
      gRfidHexStr[uidLen * 2] = '\0';
      Serial.printf("[ESP32 #%02d RC522] Quẹt thẻ seq=%lu UID=%s\n",
                    UNIT_ID, static_cast<unsigned long>(gRfidSeq), gRfidHexStr);
    }
  }

  gRfid.PICC_HaltA();
  gRfid.PCD_StopCrypto1();
}

// ===================== ĐỌC IR1/IR2 & MÁY TRẠNG THÁI BARIE =====================
static void updateSensorsAndGate(uint32_t nowMs) {
  gIr1Front.update(nowMs);
  gIr2After.update(nowMs);

  bool ir1 = gIr1Front.stableState;
  bool ir2 = gIr2After.stableState;

  uint16_t inputs = 0;
  if (ir1) inputs |= IN_FRONT_MASK;
  if (ir2) {
    inputs |= IN_PAST_MASK;
    // Dùng IR2 ngay sau thanh chắn làm vùng bảo vệ chống hạ servo trúng thân xe
    inputs |= IN_BARRIER_MASK;
  }

  if (gGateState == GATE_OPENING) {
    if ((nowMs - gMotionStartedMs) >= SERVO_TRAVEL_MS) {
      gGateState = GATE_OPEN;
      gOpenedSinceMs = nowMs;
    }
  } else if (gGateState == GATE_OPEN) {
    if (gActiveVisit != 0) {
      if (ir2) {
        gReachedPastSensor = true;
        gIr2ClearedSinceMs = 0;
      } else if (gReachedPastSensor) {
        if (gIr2ClearedSinceMs == 0) {
          gIr2ClearedSinceMs = nowMs;
        } else if ((nowMs - gIr2ClearedSinceMs) >= PASS_CLEAR_DELAY_MS) {
          // Xe đã đi qua IR2 và thoát hoàn toàn khỏi thanh chắn -> chốt lượt & tự hạ servo
          gLastPassedVisit = gActiveVisit;
          startClosingGate(nowMs);
        }
      } else if (!ir1 && !ir2 && (nowMs - gOpenedSinceMs) >= OPEN_IDLE_AUTOCLOSE_MS) {
        // Xe không đi qua quá 15 giây và cả IR1/IR2 đều trống -> tự hạ servo, không chốt LAST_PASSED_VISIT
        startClosingGate(nowMs);
      }
    }
  } else if (gGateState == GATE_CLOSING) {
    if (ir2) {
      // An toàn chống kẹt: đang hạ servo mà xe vướng IR2 -> bật mở ngược lên 90° ngay lập tức
      startOpeningGate(nowMs);
    } else if ((nowMs - gMotionStartedMs) >= SERVO_TRAVEL_MS) {
      gGateState = GATE_CLOSED;
      gActiveVisit = 0;
      gActiveSlotId = 0;
      gReachedPastSensor = false;
      gIr2ClearedSinceMs = 0;
    }
  }

  if (gGateState == GATE_OPEN) {
    inputs |= IN_OPEN_MASK;
  } else if (gGateState == GATE_CLOSED) {
    inputs |= IN_CLOSED_MASK;
  }
  gGateInputs = inputs;
}

// ===================== HIỂN THỊ OLED SSD1306 (#1) / LCD 1602 (#2) =====================
static bool probeI2cAddress(uint8_t addr) {
  Wire.beginTransmission(addr);
  return (Wire.endTransmission() == 0);
}

static void initDisplay() {
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
#if UNIT_ID == 1
  uint8_t oledAddr = probeI2cAddress(0x3C) ? 0x3C : (probeI2cAddress(0x3D) ? 0x3D : 0);
  if (oledAddr != 0 && gOled.begin(SSD1306_SWITCHCAPVCC, oledAddr)) {
    gDisplayReady = true;
    gOled.clearDisplay();
    gOled.setTextColor(SSD1306_WHITE);
    gOled.setTextSize(1);
    gOled.setCursor(0, 0);
    gOled.println("CONG VAO #01 - RS485");
    gOled.setTextSize(2);
    gOled.setCursor(0, 24);
    gOled.println("KHOI DONG");
    gOled.display();
  } else {
    Serial.println("[ESP32 #01] Cảnh báo: Chưa tìm thấy OLED SSD1306 trên I2C (0x3C/0x3D).");
  }
#else
  uint8_t lcdAddr = probeI2cAddress(0x27) ? 0x27 : (probeI2cAddress(0x3F) ? 0x3F : 0);
  if (lcdAddr != 0) {
    gLcd = new LiquidCrystal_I2C(lcdAddr, 16, 2);
    gLcd->init();
    gLcd->backlight();
    gLcd->setCursor(0, 0);
    gLcd->print("CONG RA #02     ");
    gLcd->setCursor(0, 1);
    gLcd->print("KHOI DONG...    ");
    gDisplayReady = true;
  } else {
    Serial.println("[ESP32 #02] Cảnh báo: Chưa tìm thấy LCD 1602 I2C (0x27/0x3F).");
  }
#endif
}

static void computeLedState(uint32_t nowMs, uint16_t &ledShown, uint16_t &slotShown) {
  bool commLost = (gLastBusOkMs == 0) || ((nowMs - gLastBusOkMs) > BUS_WATCHDOG_MS);
  if (gGateState == GATE_FAULT || commLost) {
    ledShown = LED_DEVICE_ERROR;
    slotShown = 0;
    return;
  }
  if (gGateState == GATE_OPENING) {
    ledShown = LED_GATE_OPENING;
    slotShown = 0;
    return;
  }
  if (gGateState == GATE_CLOSING) {
    ledShown = LED_GATE_CLOSING;
    slotShown = 0;
    return;
  }
  if (gGateState == GATE_OPEN && gActiveVisit != 0) {
    if (UNIT_ID == 2) {
      ledShown = LED_EXIT_INVITE;
      slotShown = 0;
      return;
    }
    if (gActiveLedMode == LED_GUIDE_SLOT && gActiveSlotId >= 1 && gActiveSlotId <= 6) {
      ledShown = LED_GUIDE_SLOT;
      slotShown = gActiveSlotId;
      return;
    }
    ledShown = gActiveLedMode;
    slotShown = 0;
    return;
  }
  if (gActiveVisit != 0) {
    ledShown = gActiveLedMode;
    slotShown = 0;
    return;
  }
  ledShown = gIdleLedMode;
  slotShown = 0;
}

static void formatDisplayLines(uint16_t ledShown, uint16_t slotShown, uint16_t availCount,
                               uint32_t nowMs, char *line1, size_t len1, char *line2, size_t len2) {
  static const char *SLOT_NAMES[7] = {"", "A1", "A2", "A3", "B1", "B2", "B3"};
  static const uint8_t SLOT_ROWS[7] = {0, 1, 2, 3, 1, 2, 3};

  line2[0] = '\0';
  switch (ledShown) {
    case LED_AVAILABLE:
      if (availCount == UNKNOWN_AVAIL) {
        snprintf(line1, len1, "CHO KIEM TRA");
      } else {
        snprintf(line1, len1, "CON %u CHO", static_cast<unsigned>(availCount));
        snprintf(line2, len2, (UNIT_ID == 1) ? "MOI QUET THE" : "CONG RA SAN SANG");
      }
      break;
    case LED_READING_PLATE:
      snprintf(line1, len1, "DANG DOC BIEN");
      snprintf(line2, len2, "GIU XE DUNG YEN");
      break;
    case LED_GUIDE_SLOT:
      if (slotShown >= 1 && slotShown <= 6) {
        const char *dir = (slotShown <= 3) ? "TRAI" : "PHAI";
        snprintf(line1, len1, "RE %s->%s", dir, SLOT_NAMES[slotShown]);
        snprintf(line2, len2, "O THU %u", static_cast<unsigned>(SLOT_ROWS[slotShown]));
      } else {
        snprintf(line1, len1, "CHO KIEM TRA");
      }
      break;
    case LED_LOT_FULL:
      snprintf(line1, len1, "BAI DAY");
      snprintf(line2, len2, "XIN VUI LONG CHO");
      break;
    case LED_WAIT_CHECK:
      snprintf(line1, len1, "CHO KIEM TRA");
      snprintf(line2, len2, "BAO NHAN VIEN");
      break;
    case LED_EXIT_INVITE:
      snprintf(line1, len1, "MOI XE RA");
      snprintf(line2, len2, "CHUC THUONG LO");
      break;
    case LED_WAIT_SLOT:
      snprintf(line1, len1, "CHO CAP O");
      snprintf(line2, len2, "DANG GIU CHO");
      break;
    case LED_GATE_OPENING:
      snprintf(line1, len1, "DANG MO CONG");
      snprintf(line2, len2, "XIN CHO MO HET");
      break;
    case LED_GATE_CLOSING:
      snprintf(line1, len1, "DANG DONG CONG");
      snprintf(line2, len2, "KHONG DI QUA");
      break;
    default:
      snprintf(line1, len1, "MAT KET NOI PI");
      snprintf(line2, len2, "CHO RS-485...");
      break;
  }

  // Khi vừa quẹt thẻ RFID trong vòng 2 giây và cổng chưa mở, hiện mã thẻ ở dòng 2 để dễ quan sát
  if (gLastRfidTapMs != 0 && (nowMs - gLastRfidTapMs) <= RFID_BANNER_SHOW_MS &&
      ledShown != LED_GUIDE_SLOT && ledShown != LED_EXIT_INVITE) {
    snprintf(line2, len2, "THE:%s", gRfidHexStr);
  }
}

static void refreshDisplayIfChanged(uint32_t nowMs) {
  uint16_t ledShown = 0;
  uint16_t slotShown = 0;
  computeLedState(nowMs, ledShown, slotShown);

  char header[24];
  snprintf(header, sizeof(header), "CONG %s | IR:%c%c",
           (UNIT_ID == 1) ? "VAO" : "RA",
           (gGateInputs & IN_FRONT_MASK) ? '1' : '-',
           (gGateInputs & IN_PAST_MASK) ? '2' : '-');

  char line1[24];
  char line2[24];
  formatDisplayLines(ledShown, slotShown, gAvailableCount, nowMs,
                     line1, sizeof(line1), line2, sizeof(line2));

  if (strcmp(line1, gLastLine1) == 0 && strcmp(line2, gLastLine2) == 0 &&
      strcmp(header, gLastHeader) == 0) {
    return;
  }
  strncpy(gLastLine1, line1, sizeof(gLastLine1) - 1);
  strncpy(gLastLine2, line2, sizeof(gLastLine2) - 1);
  strncpy(gLastHeader, header, sizeof(gLastHeader) - 1);

  Serial.printf("[ESP32 #%02d Display mode=%u slot=%u] %s | %s\n",
                UNIT_ID, ledShown, slotShown, line1, line2);

  if (!gDisplayReady) return;

#if UNIT_ID == 1
  gOled.clearDisplay();
  gOled.setTextColor(SSD1306_WHITE);
  gOled.setTextSize(1);
  gOled.setCursor(0, 0);
  gOled.print(header);
  gOled.drawFastHLine(0, 12, 128, SSD1306_WHITE);

  // Chữ lớn ở giữa màn hình OLED 128x64 (10 ký tự/dòng ở cỡ chữ 2, dài hơn thì hạ xuống cỡ 1)
  gOled.setTextSize(strlen(line1) <= 10 ? 2 : 1);
  gOled.setCursor(0, 20);
  gOled.print(line1);

  gOled.setTextSize(strlen(line2) <= 10 ? 2 : 1);
  gOled.setCursor(0, 44);
  gOled.print(line2);
  gOled.display();
#else
  if (gLcd != nullptr) {
    char row0[17];
    char row1[17];
    snprintf(row0, sizeof(row0), "%-16.16s", line1);
    snprintf(row1, sizeof(row1), "%-16.16s", line2);
    gLcd->setCursor(0, 0);
    gLcd->print(row0);
    gLcd->setCursor(0, 1);
    gLcd->print(row1);
  }
#endif
}

// ===================== XỬ LÝ LỆNH HOLDING (FC16) =====================
static bool isSlotAssignableLocally(uint16_t slotId) {
  if (slotId < 1 || slotId > 6) return false;
#if ENABLE_LOCAL_SLOT_SENSORS
  uint16_t mask = static_cast<uint16_t>(1u << (slotId - 1));
  return ((gValidMask & mask) != 0) && ((gOccupiedMask & mask) == 0);
#else
  // Trạng thái 6 ô do Raspberry Pi 3B quản lý (phần mềm / camera bãi)
  return true;
#endif
}

static uint16_t validateAndApplyCommand(const uint16_t words[HOLDING_COUNT], uint32_t nowMs) {
  uint32_t cmdSeq = unpackU32(words[0], words[1]);
  uint32_t visitId = unpackU32(words[2], words[3]);
  uint16_t op = words[4];
  uint16_t ledMode = words[5];
  uint16_t slotId = words[6];
  uint16_t availCount = words[7];

  if (cmdSeq == 0) return RESULT_INVALID_DATA;

  if (cmdSeq == gCachedSeq) {
    bool samePayload = true;
    for (uint8_t i = 0; i < HOLDING_COUNT; ++i) {
      if (words[i] != gCachedWords[i]) {
        samePayload = false;
        break;
      }
    }
    return samePayload ? gCachedResult : RESULT_INVALID_DATA;
  }
  if (cmdSeq < gCachedSeq) {
    return RESULT_INVALID_DATA;
  }

  if (op != OP_UPDATE_LED && op != OP_OPEN_GATE) return RESULT_INVALID_DATA;
  if (ledMode > LED_WAIT_SLOT) return RESULT_INVALID_DATA;
  if (availCount != UNKNOWN_AVAIL && availCount > 6) return RESULT_INVALID_DATA;

  if (ledMode == LED_GUIDE_SLOT) {
    if (UNIT_ID != 1 || slotId < 1 || slotId > 6) return RESULT_INVALID_DATA;
  } else if (slotId != 0) {
    return RESULT_INVALID_DATA;
  }

  if (gGateState == GATE_FAULT || gGateState == GATE_UNKNOWN) {
    return RESULT_DEVICE_OR_SLOT_ERROR;
  }

  if (op == OP_OPEN_GATE) {
    if (visitId == 0) return RESULT_INVALID_DATA;
    if (UNIT_ID == 1 && ledMode != LED_GUIDE_SLOT) return RESULT_INVALID_DATA;
    if (UNIT_ID == 2 && ledMode != LED_EXIT_INVITE) return RESULT_INVALID_DATA;

    if (gActiveVisit != 0 || gGateState != GATE_CLOSED ||
        visitId == gLastOpenedVisit || visitId == gLastPassedVisit) {
      return RESULT_BUSY_OR_WRONG_VISIT;
    }
    if (UNIT_ID == 1 && !isSlotAssignableLocally(slotId)) {
      return RESULT_DEVICE_OR_SLOT_ERROR;
    }

    gActiveVisit = visitId;
    gLastOpenedVisit = visitId;
    gActiveLedMode = ledMode;
    gActiveSlotId = slotId;
    gAvailableCount = availCount;
    if (UNIT_ID == 1) {
      if (availCount == 0) {
        gIdleLedMode = LED_LOT_FULL;
      } else if (availCount != UNKNOWN_AVAIL) {
        gIdleLedMode = LED_AVAILABLE;
      }
    }
    gReachedPastSensor = false;
    gIr2ClearedSinceMs = 0;
    startOpeningGate(nowMs);
    return RESULT_ACCEPTED;
  }

  // OP == OP_UPDATE_LED
  if (gActiveVisit != 0) {
    if (visitId != gActiveVisit) return RESULT_BUSY_OR_WRONG_VISIT;
    bool stillInFront = ((gGateInputs & IN_FRONT_MASK) != 0) &&
                        ((gGateInputs & (IN_BARRIER_MASK | IN_PAST_MASK)) == 0);
    if (!stillInFront || gReachedPastSensor || gGateState == GATE_CLOSING) {
      return RESULT_BUSY_OR_WRONG_VISIT;
    }
    if (ledMode == LED_GUIDE_SLOT && !isSlotAssignableLocally(slotId)) {
      return RESULT_DEVICE_OR_SLOT_ERROR;
    }
    gActiveLedMode = ledMode;
    gActiveSlotId = slotId;
    gAvailableCount = availCount;
    return RESULT_ACCEPTED;
  }

  if (ledMode == LED_GUIDE_SLOT && !isSlotAssignableLocally(slotId)) {
    return RESULT_DEVICE_OR_SLOT_ERROR;
  }
  gIdleLedMode = ledMode;
  gAvailableCount = availCount;
  return RESULT_ACCEPTED;
}

// ===================== ĐÓNG GÓI BẢN CHỤP 20 THANH GHI INPUT (FC04) =====================
static void buildInputSnapshot(uint32_t nowMs, uint16_t out[INPUT_COUNT]) {
  uint16_t ledShown = 0;
  uint16_t slotShown = 0;
  computeLedState(nowMs, ledShown, slotShown);

  packU32(gAckSeq, out[0], out[1]);
  out[2] = gResult;
  out[3] = gGateState;
  out[4] = gGateInputs & 0x001Fu;
  packU32(gLastPassedVisit, out[5], out[6]);
  out[7] = (UNIT_ID == 1 && ENABLE_LOCAL_SLOT_SENSORS) ? (gOccupiedMask & ALL_SLOTS_MASK) : 0;
  out[8] = (UNIT_ID == 1 && ENABLE_LOCAL_SLOT_SENSORS) ? (gValidMask & ALL_SLOTS_MASK) : 0;
  packU32(gActiveVisit, out[9], out[10]);
  out[11] = ledShown;
  out[12] = slotShown;

  // Offset 13..19: Sự kiện và mã thẻ RFID RC522 (tối đa 8 byte, byte đầu ở MSB của offset 16)
  packU32(gRfidSeq, out[13], out[14]);
  out[15] = gRfidUidLen;
  for (uint8_t w = 0; w < 4; ++w) {
    out[16 + w] = (static_cast<uint16_t>(gRfidUidBytes[w * 2]) << 8) |
                  static_cast<uint16_t>(gRfidUidBytes[w * 2 + 1]);
  }
}

static void processModbusFrame(const uint8_t *frame, size_t len, uint32_t nowMs) {
  if (len < 4 || frame[0] != UNIT_ID) return;
  uint16_t expectedCrc = crc16Modbus(frame, len - 2);
  uint16_t rxCrc = static_cast<uint16_t>(frame[len - 2]) |
                   (static_cast<uint16_t>(frame[len - 1]) << 8);
  if (expectedCrc != rxCrc) return;

  gLastBusOkMs = nowMs;
  uint8_t fc = frame[1];

  if (fc == FC_READ_HOLDING || fc == FC_READ_INPUT) {
    if (len != 8) {
      sendException(fc, EXC_ILLEGAL_VALUE);
      return;
    }
    uint16_t start = (static_cast<uint16_t>(frame[2]) << 8) | frame[3];
    uint16_t count = (static_cast<uint16_t>(frame[4]) << 8) | frame[5];
    uint16_t limit = (fc == FC_READ_HOLDING) ? HOLDING_COUNT : INPUT_COUNT;
    if (count < 1 || count > 125) {
      sendException(fc, EXC_ILLEGAL_VALUE);
      return;
    }
    if (start + count > limit) {
      sendException(fc, EXC_ILLEGAL_ADDRESS);
      return;
    }

    uint16_t snap[INPUT_COUNT];
    const uint16_t *src = gHolding;
    if (fc == FC_READ_INPUT) {
      buildInputSnapshot(nowMs, snap);
      src = snap;
    }

    uint8_t tx[3 + INPUT_COUNT * 2 + 2];
    tx[0] = UNIT_ID;
    tx[1] = fc;
    tx[2] = static_cast<uint8_t>(count * 2);
    for (uint16_t i = 0; i < count; ++i) {
      uint16_t w = src[start + i];
      tx[3 + i * 2] = static_cast<uint8_t>((w >> 8) & 0xFFu);
      tx[4 + i * 2] = static_cast<uint8_t>(w & 0xFFu);
    }
    size_t bodyLen = 3 + count * 2;
    uint16_t crc = crc16Modbus(tx, bodyLen);
    tx[bodyLen] = static_cast<uint8_t>(crc & 0xFFu);
    tx[bodyLen + 1] = static_cast<uint8_t>((crc >> 8) & 0xFFu);
    rs485Send(tx, bodyLen + 2);
    return;
  }

  if (fc == FC_WRITE_MULTIPLE) {
    if (len < 9) {
      sendException(fc, EXC_ILLEGAL_VALUE);
      return;
    }
    uint16_t start = (static_cast<uint16_t>(frame[2]) << 8) | frame[3];
    uint16_t count = (static_cast<uint16_t>(frame[4]) << 8) | frame[5];
    uint8_t byteCount = frame[6];
    if (byteCount != count * 2 || len != static_cast<size_t>(7 + byteCount + 2)) {
      sendException(fc, EXC_ILLEGAL_VALUE);
      return;
    }
    if (start != 0 || count != HOLDING_COUNT) {
      sendException(fc, EXC_ILLEGAL_ADDRESS);
      return;
    }

    uint16_t words[HOLDING_COUNT];
    for (uint8_t i = 0; i < HOLDING_COUNT; ++i) {
      words[i] = (static_cast<uint16_t>(frame[7 + i * 2]) << 8) | frame[8 + i * 2];
    }

    uint32_t seq = unpackU32(words[0], words[1]);
    uint16_t res = validateAndApplyCommand(words, nowMs);
    if (seq > gCachedSeq) {
      for (uint8_t i = 0; i < HOLDING_COUNT; ++i) {
        gHolding[i] = words[i];
        gCachedWords[i] = words[i];
      }
      gAckSeq = seq;
      gResult = res;
      gCachedSeq = seq;
      gCachedResult = res;
    } else if (seq == gCachedSeq) {
      gAckSeq = seq;
      gResult = res;
    } else {
      gResult = res;
    }

    uint8_t tx[8];
    tx[0] = UNIT_ID;
    tx[1] = fc;
    tx[2] = 0;
    tx[3] = 0;
    tx[4] = 0;
    tx[5] = HOLDING_COUNT;
    uint16_t crc = crc16Modbus(tx, 6);
    tx[6] = static_cast<uint8_t>(crc & 0xFFu);
    tx[7] = static_cast<uint8_t>((crc >> 8) & 0xFFu);
    rs485Send(tx, sizeof(tx));
    return;
  }

  sendException(fc, EXC_ILLEGAL_FUNCTION);
}

static void pollRs485Bytes(uint32_t nowMs) {
  while (Serial2.available() > 0) {
    uint8_t b = static_cast<uint8_t>(Serial2.read());
    if (gRxLen < sizeof(gRxBuf)) {
      gRxBuf[gRxLen++] = b;
    } else {
      gRxLen = 0;
    }
    gLastByteUs = micros();
  }

  if (gRxLen > 0 && (micros() - gLastByteUs) >= MODBUS_SILENT_US) {
    processModbusFrame(gRxBuf, gRxLen, nowMs);
    gRxLen = 0;
  }
}

// ===================== KHỞI TẠO & VÒNG LẶP CHÍNH =====================
void setup() {
  Serial.begin(115200);

  if (PIN_RS485_DE >= 0) {
    pinMode(PIN_RS485_DE, OUTPUT);
    digitalWrite(PIN_RS485_DE, LOW);
  }

  // Khởi tạo Servo SG90 (GPIO 13), IR1 (GPIO 32), IR2 (GPIO 33)
  servoBegin();
  gIr1Front.begin(PIN_IR1_FRONT, IR_DEBOUNCE_MS);
  gIr2After.begin(PIN_IR2_AFTER, IR_DEBOUNCE_MS);

  // Khởi tạo màn hình I2C (SDA=21, SCL=22): OLED SSD1306 (#1) hoặc LCD 1602 (#2)
  initDisplay();

  // Khởi tạo SPI ánh xạ đúng chân sơ đồ (SCK=19, MISO=23, MOSI=18, SS=5) cho RFID RC522
  SPI.begin(PIN_RFID_SCK, PIN_RFID_MISO, PIN_RFID_MOSI, PIN_RFID_SS);
  gRfid.PCD_Init();

  // Khởi tạo UART2 cho RS-485 (RX2=16, TX2=17, 19.200 baud, 8E1)
  Serial2.begin(RS485_BAUD, SERIAL_8E1, PIN_RS485_RX, PIN_RS485_TX);
  Serial.printf("ESP32 Modbus RTU sẵn sàng: UNIT_ID=%02d, %lu baud 8E1\n",
                UNIT_ID, static_cast<unsigned long>(RS485_BAUD));
}

void loop() {
  uint32_t nowMs = millis();
  updateSensorsAndGate(nowMs);
  pollRfidReader(nowMs);
  pollRs485Bytes(nowMs);
  refreshDisplayIfChanged(nowMs);
}
