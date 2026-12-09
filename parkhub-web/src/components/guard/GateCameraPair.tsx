import * as React from "react";
import { Camera, CameraOff, ScanLine } from "lucide-react";
import { cn } from "@/lib/utils";

export type CameraSourceMode = "live_local" | "pi_stream" | "mock";

export interface GateCameraPairProps {
  exitPlate: string;
  entryPlate: string;
  exitTwoLine?: [string, string];
  entryTwoLine?: [string, string];
  exitCaption: string;
  entryCaption: string;
  rfidUid: string;
  slotCode: string;
  isMismatch: boolean;
  onCameraOnlineChange?: (online: boolean) => void;
  onOcrPlateDetected?: (plate: string) => void;
  /** true: biển đọc được gửi thẳng vào bộ điều phối (luồng cổng ra thật) */
  autoDispatch?: boolean;
  defaultSourceMode?: CameraSourceMode;
  /** Ảnh thật lưu lúc xe vào (/api/snapshot/<id>.jpg) */
  entryImageUrl?: string | null;
  /** true: được phép vẽ ảnh minh họa khi chưa có ảnh thật (chế độ DEMO) */
  entryIsDemo?: boolean;
}

interface MockFrameSvgProps {
  plate: string;
  twoLine?: [string, string];
  caption: string;
  variant: "exit" | "entry";
  isMismatch: boolean;
}

function MockVehicleSvg({
  plate,
  twoLine,
  caption,
  variant,
  isMismatch,
}: MockFrameSvgProps) {
  const bodyFill =
    variant === "exit" && isMismatch
      ? "#262324"
      : variant === "entry"
      ? "#3F3A3C"
      : "#332E30";

  return (
    <svg
      viewBox="0 0 480 300"
      className="h-full w-full"
      role="img"
      aria-label={`${caption} - Biển số ${plate}`}
    >
      <rect width="480" height="300" fill="#231F21" />
      <rect y="210" width="480" height="90" fill="#181516" />
      <line
        x1="36"
        y1="212"
        x2="444"
        y2="212"
        stroke="#6B6266"
        strokeWidth="2"
        strokeDasharray="14 10"
      />
      <path
        d="M 108 228 L 122 128 L 156 84 L 324 84 L 358 128 L 372 228 Z"
        fill={bodyFill}
        stroke="#8C8286"
        strokeWidth="2"
      />
      <polygon
        points="164,94 316,94 342,130 138,130"
        fill="#141213"
        stroke="#6B6266"
        strokeWidth="1.5"
      />
      <rect x="128" y="150" width="46" height="20" rx="3" fill="#FAF7F8" />
      <rect x="306" y="150" width="46" height="20" rx="3" fill="#FAF7F8" />
      <rect
        x="184"
        y="148"
        width="112"
        height="24"
        rx="3"
        fill="#181516"
        stroke="#6B6266"
        strokeWidth="1.5"
      />
      <rect x="114" y="216" width="36" height="34" rx="4" fill="#0F0D0E" />
      <rect x="330" y="216" width="36" height="34" rx="4" fill="#0F0D0E" />

      <rect
        x="170"
        y="180"
        width="140"
        height="48"
        fill="none"
        stroke={isMismatch ? "#D97706" : "#16A34A"}
        strokeWidth="2.5"
      />
      <rect
        x="178"
        y="186"
        width="124"
        height="36"
        rx="2"
        fill="#FFFFFF"
        stroke="#1F1A1C"
        strokeWidth="1.8"
      />
      {twoLine ? (
        <>
          <text
            x="240"
            y="201"
            textAnchor="middle"
            fill="#1F1A1C"
            fontFamily="'JetBrains Mono', Consolas, monospace"
            fontSize="12.5"
            fontWeight="700"
          >
            {twoLine[0]}
          </text>
          <text
            x="240"
            y="217"
            textAnchor="middle"
            fill="#1F1A1C"
            fontFamily="'JetBrains Mono', Consolas, monospace"
            fontSize="13.5"
            fontWeight="700"
          >
            {twoLine[1]}
          </text>
        </>
      ) : (
        <text
          x="240"
          y="209"
          textAnchor="middle"
          fill="#1F1A1C"
          fontFamily="'JetBrains Mono', Consolas, monospace"
          fontSize="15"
          fontWeight="700"
          letterSpacing="0.8"
        >
          {plate}
        </text>
      )}

      <rect x="0" y="0" width="480" height="30" fill="#141213" opacity="0.88" />
      <text
        x="12"
        y="20"
        fill="#FAF7F8"
        fontFamily="'JetBrains Mono', Consolas, monospace"
        fontSize="13"
        fontWeight="600"
      >
        {caption}
      </text>
    </svg>
  );
}

export function GateCameraPair({
  exitPlate,
  entryPlate,
  exitTwoLine,
  entryTwoLine,
  exitCaption,
  entryCaption,
  rfidUid,
  slotCode,
  isMismatch,
  onCameraOnlineChange,
  onOcrPlateDetected,
  autoDispatch = false,
  defaultSourceMode = "live_local",
  entryImageUrl = null,
  entryIsDemo = true,
}: GateCameraPairProps) {
  const [sourceMode, setSourceMode] =
    React.useState<CameraSourceMode>(defaultSourceMode);
  const [entryImageFailed, setEntryImageFailed] = React.useState(false);
  React.useEffect(() => setEntryImageFailed(false), [entryImageUrl]);
  const [devices, setDevices] = React.useState<MediaDeviceInfo[]>([]);
  const [selectedDeviceId, setSelectedDeviceId] = React.useState<string>("");
  const [streamError, setStreamError] = React.useState<string | null>(null);
  const [isStreaming, setIsStreaming] = React.useState(false);
  const [ocrBusy, setOcrBusy] = React.useState(false);
  const [ocrHint, setOcrHint] = React.useState<string | null>(null);
  const [piFrameUrl, setPiFrameUrl] = React.useState<string | null>(null);

  const videoRef = React.useRef<HTMLVideoElement>(null);
  const streamRef = React.useRef<MediaStream | null>(null);

  const stopLocalStream = React.useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    setIsStreaming(false);
  }, []);

  // Mở webcam thời gian thực 30fps ngay trên trình duyệt (WebRTC getUserMedia)
  React.useEffect(() => {
    if (sourceMode !== "live_local") {
      stopLocalStream();
      return;
    }

    let cancelled = false;

    async function startWebcam() {
      setStreamError(null);
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        setStreamError(
          "Trình duyệt không hỗ trợ WebRTC camera (hãy mở qua localhost hoặc HTTPS)."
        );
        onCameraOnlineChange?.(false);
        return;
      }

      try {
        stopLocalStream();
        const constraints: MediaStreamConstraints = {
          video: selectedDeviceId
            ? {
                deviceId: { exact: selectedDeviceId },
                width: { ideal: 1280 },
                height: { ideal: 720 },
              }
            : { width: { ideal: 1280 }, height: { ideal: 720 } },
          audio: false,
        };
        const stream = await navigator.mediaDevices.getUserMedia(constraints);
        if (cancelled) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        streamRef.current = stream;
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          await videoRef.current.play().catch(() => undefined);
        }
        setIsStreaming(true);
        onCameraOnlineChange?.(true);

        const all = await navigator.mediaDevices.enumerateDevices();
        const cams = all.filter((d) => d.kind === "videoinput");
        if (!cancelled) {
          setDevices(cams);
          if (!selectedDeviceId && cams.length > 0) {
            const activeTrack = stream.getVideoTracks()[0];
            const activeId = activeTrack?.getSettings().deviceId;
            if (activeId) setSelectedDeviceId(activeId);
          }
        }
      } catch {
        if (!cancelled) {
          setIsStreaming(false);
          setStreamError(
            "Chưa mở được Webcam trực tiếp (kiểm tra quyền Camera trên trình duyệt hoặc cắm USB webcam)."
          );
          onCameraOnlineChange?.(false);
        }
      }
    }

    startWebcam();
    return () => {
      cancelled = true;
      stopLocalStream();
    };
  }, [sourceMode, selectedDeviceId, stopLocalStream, onCameraOnlineChange]);

  // Chế độ kéo luồng khung hình thời gian thực từ máy chủ Raspberry Pi 3B (/api/camera/frame)
  React.useEffect(() => {
    if (sourceMode !== "pi_stream") {
      setPiFrameUrl(null);
      return;
    }

    let active = true;
    setStreamError(null);

    // Tự động bật camera trên máy chủ Python nếu chưa bật
    fetch("/api/camera/toggle", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        enable: true,
        camera: 0,
        lane: "out",
        auto_dispatch: autoDispatch,
      }),
    }).catch(() => undefined);

    const pollPiCam = async () => {
      try {
        const res = await fetch("/api/state", { cache: "no-store" });
        if (!res.ok) throw new Error("offline");
        const data = (await res.json()) as {
          camera?: { has_frame?: boolean; frame_seq?: number; last_plate?: string };
        };
        if (!active) return;
        if (data.camera?.has_frame) {
          setPiFrameUrl(`/api/camera/frame?t=${data.camera.frame_seq ?? Date.now()}`);
          setStreamError(null);
          onCameraOnlineChange?.(true);
          if (data.camera.last_plate) {
            onOcrPlateDetected?.(data.camera.last_plate);
          }
        } else {
          setStreamError(
            "Máy chủ Pi 3B chưa có khung hình camera (kiểm tra webcam trên Pi hoặc bật web_bao_ve.py)."
          );
        }
      } catch {
        if (active) {
          setStreamError(
            "Chưa kết nối được máy chủ Python web_bao_ve.py (:8080)."
          );
          onCameraOnlineChange?.(false);
        }
      }
    };

    pollPiCam();
    const timer = window.setInterval(pollPiCam, 250);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [sourceMode, onCameraOnlineChange, onOcrPlateDetected, autoDispatch]);

  React.useEffect(() => {
    if (sourceMode === "mock") {
      setStreamError(null);
      onCameraOnlineChange?.(true);
    }
  }, [sourceMode, onCameraOnlineChange]);

  // Chụp khung hình thực tế từ <video> gửi sang YOLOv8n + EasyOCR (/api/camera/upload)
  const captureAndReadPlate = async () => {
    if (!videoRef.current || !isStreaming) return;
    const video = videoRef.current;
    const width = video.videoWidth || 640;
    const height = video.videoHeight || 480;
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.drawImage(video, 0, 0, width, height);
    const dataUrl = canvas.toDataURL("image/jpeg", 0.88);

    setOcrBusy(true);
    setOcrHint("Đang gửi ảnh chụp sang YOLOv8n + EasyOCR...");
    try {
      const res = await fetch("/api/camera/upload", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          filename: "guard_live_capture.jpg",
          data_url: dataUrl,
          lane: "out",
          auto_dispatch: autoDispatch,
        }),
      });
      if (!res.ok) throw new Error("ocr_failed");

      // Chờ kết quả OCR trả về trong /api/state
      window.setTimeout(async () => {
        try {
          const stRes = await fetch("/api/state", { cache: "no-store" });
          const st = (await stRes.json()) as {
            camera?: { last_plate?: string; ocr_status?: string };
          };
          if (st.camera?.last_plate) {
            onOcrPlateDetected?.(st.camera.last_plate);
            setOcrHint(`OCR đọc được: ${st.camera.last_plate}`);
          } else {
            setOcrHint(st.camera?.ocr_status ?? "Chưa rõ biển — đưa biển gần camera hơn.");
          }
        } catch {
          setOcrHint("Không đọc được phản hồi OCR từ máy chủ (:8080).");
        } finally {
          setOcrBusy(false);
        }
      }, 900);
    } catch {
      setOcrBusy(false);
      setOcrHint(
        "Đã chụp khung hình (bật thêm `python web_bao_ve.py` nếu muốn chạy AI EasyOCR tự động)."
      );
    }
  };

  return (
    <div className="space-y-3">
      {/* Thanh chọn nguồn Camera thời gian thực (vùng chạm >= 56px, chữ >= 18px) */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-[8px] border-2 border-[#CFC5C9] bg-[#FFFFFF] p-2">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setSourceMode("live_local")}
            className={cn(
              "inline-flex min-h-[56px] items-center gap-2 rounded-[8px] border-2 px-3.5 text-[18px] font-bold",
              sourceMode === "live_local"
                ? "border-[#16A34A] bg-[#16A34A] text-[#FFFFFF]"
                : "border-[#CFC5C9] bg-[#FAF7F8] text-[#1F1A1C]"
            )}
          >
            <Camera className="h-5 w-5" />
            Webcam Live (30fps)
          </button>

          <button
            type="button"
            onClick={() => setSourceMode("pi_stream")}
            className={cn(
              "inline-flex min-h-[56px] items-center gap-2 rounded-[8px] border-2 px-3.5 text-[18px] font-bold",
              sourceMode === "pi_stream"
                ? "border-[#16A34A] bg-[#16A34A] text-[#FFFFFF]"
                : "border-[#CFC5C9] bg-[#FAF7F8] text-[#1F1A1C]"
            )}
          >
            Cam Máy chủ Pi 3B
          </button>

          <button
            type="button"
            onClick={() => setSourceMode("mock")}
            className={cn(
              "inline-flex min-h-[56px] items-center gap-2 rounded-[8px] border-2 px-3.5 text-[18px] font-bold",
              sourceMode === "mock"
                ? "border-[#1F1A1C] bg-[#1F1A1C] text-[#FFFFFF]"
                : "border-[#CFC5C9] bg-[#FAF7F8] text-[#1F1A1C]"
            )}
          >
            Ảnh Kịch Bản Mẫu
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {sourceMode === "live_local" && devices.length > 1 && (
            <select
              aria-label="Chọn thiết bị Webcam USB"
              value={selectedDeviceId}
              onChange={(e) => setSelectedDeviceId(e.target.value)}
              className="min-h-[56px] rounded-[8px] border-2 border-[#CFC5C9] bg-[#FAF7F8] px-3 text-[18px] font-semibold text-[#1F1A1C]"
            >
              {devices.map((dev, idx) => (
                <option key={dev.deviceId} value={dev.deviceId}>
                  {dev.label || `Camera USB #${idx}`}
                </option>
              ))}
            </select>
          )}

          {sourceMode === "live_local" && isStreaming && (
            <button
              type="button"
              disabled={ocrBusy}
              onClick={captureAndReadPlate}
              className="inline-flex min-h-[56px] items-center gap-2 rounded-[8px] border-2 border-[#1F1A1C] bg-[#FFFFFF] px-3.5 text-[18px] font-bold text-[#1F1A1C] disabled:opacity-50"
            >
              <ScanLine className="h-5 w-5" />
              {ocrBusy ? "Đang đọc..." : "Chụp đọc biển"}
            </button>
          )}
        </div>
      </div>

      {ocrHint && (
        <p className="rounded-[8px] border border-[#CFC5C9] bg-[#FFFFFF] px-3.5 py-2 text-[18px] font-semibold text-[#1F1A1C]">
          {ocrHint}
        </p>
      )}

      {/* CẶP KHUNG ẢNH CHỮ NHẬT ĐẶT CẠNH NHAU ĐỂ SO SÁNH */}
      <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
        {/* KHUNG 1: CAMERA LÀN HIỆN TẠI (REAL-TIME VIDEO / PI STREAM / MOCK) */}
        <div
          className={cn(
            "flex flex-col overflow-hidden rounded-[8px] border-2 bg-[#FFFFFF]",
            isMismatch ? "border-[#D97706]" : "border-[#CFC5C9]"
          )}
        >
          <div
            className={cn(
              "flex items-center justify-between border-b px-3.5 py-2 text-[18px] font-bold",
              isMismatch
                ? "border-[#D97706] bg-[#FFFBEB] text-[#1F1A1C]"
                : "border-[#ECE6E8] bg-[#FAF7F8] text-[#1F1A1C]"
            )}
          >
            <span>CAMERA LÀN HIỆN TẠI</span>
            <span
              className={cn(
                "font-mono text-[18px] font-semibold",
                sourceMode !== "mock" && isStreaming
                  ? "text-[#16A34A]"
                  : isMismatch
                  ? "text-[#D97706]"
                  : "text-[#6B6266]"
              )}
            >
              {sourceMode === "live_local" && isStreaming
                ? "● LIVE 30FPS"
                : sourceMode === "pi_stream" && piFrameUrl
                ? "● LIVE PI 3B"
                : "MÔ PHỎNG"}
            </span>
          </div>

          <div className="relative aspect-[16/10] w-full bg-[#1F1A1C]">
            {sourceMode === "live_local" && (
              <>
                <video
                  ref={videoRef}
                  autoPlay
                  playsInline
                  muted
                  className={cn(
                    "h-full w-full object-cover",
                    !isStreaming && "hidden"
                  )}
                />
                {/* Khung ngắm chữ nhật căn vùng biển số trên luồng video thật */}
                {isStreaming && (
                  <div
                    aria-hidden="true"
                    className="pointer-events-none absolute inset-x-[22%] bottom-[16%] top-[46%] border-2 border-dashed border-[#16A34A]"
                  />
                )}
              </>
            )}

            {sourceMode === "pi_stream" && piFrameUrl && !streamError && (
              <img
                src={piFrameUrl}
                alt="Luồng camera từ máy chủ Raspberry Pi 3B"
                className="h-full w-full object-contain"
              />
            )}

            {sourceMode === "mock" && (
              <MockVehicleSvg
                variant="exit"
                plate={exitPlate}
                twoLine={exitTwoLine}
                caption={exitCaption}
                isMismatch={isMismatch}
              />
            )}

            {sourceMode !== "mock" && streamError && (
              <div className="flex h-full w-full flex-col items-center justify-center gap-3 px-4 text-center text-[#FFFFFF]">
                <CameraOff className="h-8 w-8 text-[#DC2626]" />
                <p className="text-[18px] font-bold text-[#FAF7F8]">
                  {streamError}
                </p>
                <button
                  type="button"
                  onClick={() => setSourceMode("mock")}
                  className="min-h-[56px] rounded-[8px] border-2 border-[#FAF7F8] bg-[#1F1A1C] px-4 text-[18px] font-bold text-[#FFFFFF]"
                >
                  Dùng tạm Ảnh Kịch Bản Mẫu
                </button>
              </div>
            )}
          </div>

          <div className="flex items-center justify-between border-t border-[#ECE6E8] bg-[#FFFFFF] px-3.5 py-2.5">
            <span className="text-[18px] font-medium text-[#6B6266]">
              Thẻ quẹt: {rfidUid}
            </span>
            <span
              className={cn(
                "tnum font-mono text-[22px] font-bold",
                isMismatch ? "text-[#D97706]" : "text-[#1F1A1C]"
              )}
            >
              {exitPlate}
            </span>
          </div>
        </div>

        {/* KHUNG 2: ẢNH CHỤP LÚC XE VÀO (ĐẶT SÁT BÊN CẠNH ĐỂ ĐỐI CHIẾU) */}
        <div
          className={cn(
            "flex flex-col overflow-hidden rounded-[8px] border-2 bg-[#FFFFFF]",
            isMismatch ? "border-[#D97706]" : "border-[#CFC5C9]"
          )}
        >
          <div
            className={cn(
              "flex items-center justify-between border-b px-3.5 py-2 text-[18px] font-bold",
              isMismatch
                ? "border-[#D97706] bg-[#FFFBEB] text-[#1F1A1C]"
                : "border-[#ECE6E8] bg-[#FAF7F8] text-[#1F1A1C]"
            )}
          >
            <span>ẢNH CHỤP LÚC VÀO</span>
            <span
              className={cn(
                "font-mono text-[18px] font-semibold",
                isMismatch ? "text-[#D97706]" : "text-[#6B6266]"
              )}
            >
              ĐỐI CHIẾU
            </span>
          </div>

          <div className="relative aspect-[16/10] w-full bg-[#1F1A1C]">
            {entryImageUrl && !entryImageFailed ? (
              <img
                src={entryImageUrl}
                alt={`${entryCaption} - Biển số ${entryPlate}`}
                className="h-full w-full object-contain"
                onError={() => setEntryImageFailed(true)}
              />
            ) : entryIsDemo ? (
              <MockVehicleSvg
                variant="entry"
                plate={entryPlate}
                twoLine={entryTwoLine}
                caption={entryCaption}
                isMismatch={isMismatch}
              />
            ) : (
              <div className="flex h-full w-full items-center justify-center px-6 text-center text-[18px] font-semibold text-[#CFC5C9]">
                {!exitPlate || exitPlate === "—"
                  ? "Chưa có xe ở cổng ra."
                  : !entryPlate
                  ? "Không tìm thấy lượt vào để đối chiếu."
                  : "Lượt vào này không có ảnh (xe vào bằng thẻ RFID hoặc nhập tay)."}
              </div>
            )}
          </div>

          <div className="flex items-center justify-between border-t border-[#ECE6E8] bg-[#FFFFFF] px-3.5 py-2.5">
            <span className="text-[18px] font-medium text-[#6B6266]">
              Vị trí đỗ: Ô {slotCode}
            </span>
            <span
              className={cn(
                "tnum font-mono text-[22px] font-bold",
                isMismatch ? "text-[#D97706]" : "text-[#1F1A1C]"
              )}
            >
              {entryPlate}
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
