"""Đọc vùng biển số và xác nhận kết quả từ nhiều lần quan sát cùng một xe."""

import re
from collections import deque
from dataclasses import dataclass
from statistics import median


# Các dạng biển dân sự thường dùng trong mô hình, ví dụ 30A, 59A1, 50AA.
SERIES = r"[0-9]{2}[A-Z][A-Z0-9]?"
SUFFIX = r"[0-9]{4,5}"
ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
DIGITS = "0123456789"
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


@dataclass
class _Fragment:
    x: float
    y: float
    height: float
    text: str
    confidence: float


def assemble_plate(detections, min_confidence=0.4) -> tuple[str, float]:
    """Ghép các vùng chữ EasyOCR trả về theo dòng, rồi từ trái sang phải."""
    fragments = []
    for points, text, score in detections:
        text = re.sub(r"[^A-Z0-9]", "", text.upper())
        if not text:
            continue
        # Bỏ cả lần đọc nếu có một phần biển mờ, tránh tự bỏ mất ký tự.
        if not min_confidence <= score <= 1.0:
            return "", 0.0
        xs, ys = zip(*points)
        fragments.append(_Fragment(
            x=min(xs),
            y=(min(ys) + max(ys)) / 2,
            height=max(1, max(ys) - min(ys)),
            text=text,
            confidence=float(score),
        ))
    if not fragments:
        return "", 0.0

    row_tolerance = 0.65 * median(part.height for part in fragments)
    rows = []
    for part in sorted(fragments, key=lambda fragment: fragment.y):
        if not rows or part.y - median(item.y for item in rows[-1]) > row_tolerance:
            rows.append([])
        rows[-1].append(part)
    lines = [
        "".join(part.text for part in sorted(row, key=lambda item: item.x))
        for row in rows
    ]
    if len(lines) == 1:
        valid = re.fullmatch(SERIES + SUFFIX, lines[0])
    elif len(lines) == 2:
        valid = re.fullmatch(SERIES, lines[0]) and re.fullmatch(SUFFIX, lines[1])
    else:
        valid = False
    if not valid:
        return "", 0.0
    return "".join(lines), min(part.confidence for part in fragments)


def _rectify_light_plate(gray):
    """Tìm bốn mép biển sáng trong vùng YOLO, sửa phối cảnh khi đủ bốn góc."""
    import cv2
    import numpy as np

    bright = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
    contours = cv2.findContours(bright, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]
    for contour in sorted(contours, key=cv2.contourArea, reverse=True):
        if cv2.contourArea(contour) < gray.size * 0.25:
            break
        polygon = cv2.approxPolyDP(contour, 0.035 * cv2.arcLength(contour, True), True)
        if len(polygon) != 4 or not cv2.isContourConvex(polygon):
            continue
        points = polygon.reshape(4, 2)
        sums = points.sum(axis=1)
        diffs = points[:, 0] - points[:, 1]
        indices = [sums.argmin(), diffs.argmax(), sums.argmax(), diffs.argmin()]
        if len(set(indices)) != 4:
            continue
        corners = np.float32(points[indices])
        sides = np.linalg.norm(corners - np.roll(corners, -1, axis=0), axis=1)
        width, height = round(float(sides[::2].mean())), round(float(sides[1::2].mean()))
        if height < 16 or not 1 <= width / height <= 8:
            continue
        target = np.float32([[0, 0], [width-1, 0], [width-1, height-1], [0, height-1]])
        matrix = cv2.getPerspectiveTransform(corners, target)
        return cv2.warpPerspective(gray, matrix, (width, height))
    return None


def _read_glyph_group(reader, gray, labels, group, alphabet, min_confidence):
    """Đọc nhóm ký tự đã định vị, bỏ khung và các nét nằm ngoài nhóm."""
    import cv2
    import numpy as np

    mask = np.isin(labels, group).astype(np.uint8)
    x, y, w, h = cv2.boundingRect(mask)
    mask = cv2.dilate(mask, np.ones((5, 5), dtype=np.uint8))
    segment = np.where(mask, gray, 255)[y:y+h, x:x+w]
    segment = cv2.copyMakeBorder(segment, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=255)
    result = reader.recognize(segment, allowlist=alphabet)
    if result:
        _, text, score = result[0]
        if len(text) == len(group) and min_confidence <= score <= 1:
            return text, float(score)
    return "", 0.0


def _read_single_line(reader, gray, min_confidence):
    """Tách nhóm theo dấu gạch ngang để đường viền không thành chữ số cuối."""
    import cv2

    height, width = gray.shape
    ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink)
    glyphs, dashes = [], []
    for label, (x, y, w, h, _) in enumerate(stats[1:], start=1):
        center_y = (y + h / 2) / height
        if (0.42 * height < h < 0.98 * height and 0.09 < w / h < 1.1
                and 1 < x and x + w < width - 1 and 0.27 < center_y < 0.79):
            glyphs.append((x, label))
        elif 0.06 * height <= h < 0.29 * height and w > h and 0.33 < center_y < 0.76:
            dashes.append(x + w / 2)
    glyphs.sort()
    for dash in dashes:
        prefix = [label for x, label in glyphs if x < dash]
        suffix = [label for x, label in glyphs if x > dash]
        if len(prefix) not in (3, 4) or len(suffix) not in (4, 5):
            continue
        # Cho phép chữ/số theo vị trí, giữ nguyên kết quả OCR từng nhóm.
        groups = [(prefix[:2], DIGITS), (prefix[2:3], LETTERS)]
        if len(prefix) == 4:
            groups.append((prefix[3:], ALPHABET))
        groups.append((suffix, DIGITS))
        parts, scores = [], []
        for group, alphabet in groups:
            text, score = _read_glyph_group(reader, gray, labels, group, alphabet, min_confidence)
            if not text:
                return "", 0.0
            parts.append(text)
            scores.append(score)
        return "".join(parts), float(min(scores))
    return "", 0.0


def _read_two_lines(reader, gray, min_confidence):
    """Trả None nếu thiếu hai hàng nét tách rời, chuỗi rỗng nếu bằng chứng mâu thuẫn."""
    import cv2
    import numpy as np

    height, width = gray.shape
    ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
    _, labels, stats, _ = cv2.connectedComponentsWithStats(ink)
    top, bottom = [], []
    for i, (x, y, w, h, area) in enumerate(stats[1:], 1):
        if not (0 < x < x + w < width and 0 < y < y + h < height):
            continue
        if not (0.17 * height < h < 0.5 * height and 0.10 < w / h < 1.15
                and area > 0.13 * w * h):
            continue
        cy = (y + h / 2) / height
        if 0.12 < cy < 0.44:
            top.append(i)
        elif 0.55 < cy < 0.89:
            bottom.append(i)
    for row in (top, bottom):
        row.sort(key=lambda i: stats[i, 0])
    if len(top) not in (3, 4) or len(bottom) not in (4, 5):
        return None
    for row in (top, bottom):
        heights = stats[row, 3]
        centers = stats[row, 1] + heights / 2
        typical = median(heights)
        if min(heights) < 0.70 * typical or np.ptp(centers) > 0.35 * typical:
            return None

    def read(group, alphabet):
        return _read_glyph_group(reader, gray, labels, group, alphabet, min_confidence)

    suffix, score = read(bottom, DIGITS)
    scores = [score]
    if not suffix:
        # Dấu chấm ngăn hai số cuối có thể bị OCR chèn thành một số 1.
        # Đọc lại riêng hai nhóm với đúng số nét đã đếm trên từng nhóm.
        head, head_score = read(bottom[:-2], DIGITS)
        tail, tail_score = read(bottom[-2:], DIGITS)
        if not head or not tail:
            return "", 0.0
        suffix, scores = head + tail, [head_score, tail_score]
    digits = list(suffix)
    for pos, (label, digit) in enumerate(zip(bottom, digits)):
        if digit not in "16":
            continue
        # Số 6 in rõ có vòng khép kín; số 1 không có. Nét mờ/đứt có thể
        # làm mất vòng, nên đọc lại ký tự độc lập thay vì tự đổi 6 thành 1.
        x, y, w, h, _ = stats[label]
        glyph = (labels[y:y+h, x:x+w] == label).astype(np.uint8)
        contours, hierarchy = cv2.findContours(glyph, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        has_loop = any(link[3] >= 0 and cv2.contourArea(c) > 0.025 * w * h
                       for c, link in zip(contours, hierarchy[0]))
        if has_loop != (digit == "6"):
            checked, score = read([label], DIGITS)
            if checked not in ("1", "6") or has_loop != (checked == "6"):
                return "", 0.0
            digits[pos] = checked
            scores.append(score)
    if len(bottom) == 4:
        # Bốn nét có thể là một biển bốn số thật hoặc dãy năm số có nét bị lóa.
        # Đọc cả dải ngang từ ảnh xám gốc trước khi chấp nhận dãy ngắn.
        lower_stats = stats[bottom]
        check, score = _read_digit_band(reader, gray, lower_stats[:, 1].min(),
                                        (lower_stats[:, 1] + lower_stats[:, 3]).max())
        if check != "".join(digits) or score < min_confidence:
            return None
        scores.append(score)
    prefix = []
    groups = [(top[:2], DIGITS), (top[2:3], LETTERS)]
    if len(top) == 4:
        groups.append((top[3:], ALPHABET))
    for group, alphabet in groups:
        text, score = read(group, alphabet)
        if not text:
            return "", 0.0
        prefix.append(text)
        scores.append(score)
    return "".join(prefix + digits), min(scores)


def _read_digit_band(reader, image, y_min, y_max):
    """Đọc cả chiều ngang để giữ được cả ký tự nằm ngoài các hộp đã tìm."""
    import cv2
    import numpy as np

    margin = max(2, round(0.025 * image.shape[0]))
    row = image[max(0, int(y_min) - margin):int(y_max) + margin + 1]
    if row.size:
        row = cv2.normalize(row, None, 0, 255, cv2.NORM_MINMAX)
        # Đường viền dọc của biển chạy suốt dải ảnh, có thể bị đọc thành 1.
        # Chỉ xóa thành phần ở sát rìa và chạm cả mép trên lẫn mép dưới.
        ink = cv2.threshold(row, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
        _, labels, stats, _ = cv2.connectedComponentsWithStats(ink)
        h, w = row.shape
        for i, (x, y, bw, bh, _) in enumerate(stats[1:], 1):
            if y == 0 and bh == h and (x + bw < 0.14 * w or x > 0.86 * w):
                edge = cv2.dilate((labels == i).astype(np.uint8), np.ones((3, 3), np.uint8))
                row[edge != 0] = 255
                ink[edge != 0] = 0
        if cv2.countNonZero(ink):
            left, _, span, _ = cv2.boundingRect(ink)
            row = row[:, max(0, left - margin):left + span + margin]
        check = reader.recognize(row, allowlist=DIGITS + ".")
        if check:
            _, raw, confidence = check[0]
            return raw.replace(".", ""), float(confidence)
    return "", 0.0


def _verify_lower_row(reader, image, detections, result, min_confidence):
    """Với bố cục hai dòng chưa tách được nét, đối chiếu lần đọc dễ nhầm."""
    import numpy as np

    text, score = result
    pieces = [(np.asarray(points), re.sub(r"[^A-Z0-9]", "", fragment.upper()))
              for points, fragment, _ in detections if re.search(r"[A-Z0-9]", fragment.upper())]
    by_y = sorted(pieces, key=lambda pair: pair[0][:, 1].mean())
    if len(by_y) < 2:
        return "", 0.0
    gaps = np.diff([box[:, 1].mean() for box, _ in by_y])
    split = int(np.argmax(gaps))
    if gaps[split] < 0.65 * median(float(np.ptp(box[:, 1])) for box, _ in by_y):
        return "", 0.0
    lower = sorted(by_y[split + 1:], key=lambda pair: pair[0][:, 0].min())
    suffix = "".join(part for _, part in lower)
    if len(suffix) == 5 and not any(c in "16" for c in suffix):
        return result
    points = np.concatenate([box for box, _ in lower])
    digits, confidence = _read_digit_band(reader, image, points[:, 1].min(), points[:, 1].max())
    if digits == suffix and confidence >= min_confidence:
        return text, min(score, confidence)
    return "", 0.0


def read_plate(reader, crop, min_confidence=0.4) -> tuple[str, float]:
    """Nhận ảnh vùng biển từ OpenCV, trả về chuỗi chuẩn hóa và điểm thấp nhất."""
    if crop is None or crop.size == 0:
        return "", 0.0
    import cv2

    height, width = crop.shape[:2]
    # Giữ tỉ lệ, hạn chế kích thước để OCR có thể chạy trên CPU của Pi 4.
    scale = min(3.0, 352 / width, 256 / height)
    if abs(scale - 1.0) > 0.05:
        size = (max(1, round(width * scale)), max(1, round(height * scale)))
        interpolation = cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA
        crop = cv2.resize(crop, size, interpolation=interpolation)
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    rectified = _rectify_light_plate(gray)
    plate = rectified if rectified is not None else gray
    two_lines = plate.shape[1] < 2.1 * plate.shape[0]
    if two_lines:
        result = _read_two_lines(reader, plate, min_confidence)
        if result is not None:
            return result
    if rectified is not None and rectified.shape[1] >= 2.1 * rectified.shape[0]:
        result = _read_single_line(reader, rectified, min_confidence)
        if result[0]:
            return result
    images = [gray] if rectified is None else [rectified, gray]
    for image in images:
        detections = reader.readtext(
            image, detail=1, paragraph=False, decoder="greedy",
            allowlist=ALPHABET + "-.", canvas_size=384, batch_size=1, workers=0,
        )
        result = assemble_plate(detections, min_confidence)
        if result[0] and two_lines:
            result = _verify_lower_row(reader, image, detections, result, min_confidence)
        if result[0]:
            return result
    return "", 0.0


class PlateConsensus:
    """Xác nhận khi kết quả hiện tại trùng ít nhất ba lần trong năm lần đọc."""

    def __init__(self):
        self._recent = deque(maxlen=5)

    def update(self, candidate: str) -> str:
        self._recent.append(candidate)
        if candidate and self._recent.count(candidate) >= 3:
            return candidate
        return ""

    def reset(self):
        self._recent.clear()
