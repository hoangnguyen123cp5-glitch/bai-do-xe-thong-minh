"""Bảng giá gửi xe theo lượt và phân loại khách (vé tháng / khách lượt) cho cổng ra.

Toàn bộ đơn giá mặc định dưới đây là GIÁ TRỊ DEMO, cần chốt lại trước khi dùng thật.
Đơn giá được lưu trong bảng `settings` của SQLite để trang Quản lý (/admin) chỉnh sau.
"""
from __future__ import annotations

import math

# Khóa cấu hình (bảng settings) và giá trị mặc định
DEFAULT_TARIFF: dict[str, int] = {
    "base_fee": 5000,          # Phí block đầu (đ)
    "base_minutes": 120,       # Thời lượng block đầu (phút)
    "per_hour_fee": 3000,      # Phí mỗi giờ (hoặc phần lẻ giờ) sau block đầu (đ)
    "grace_minutes": 5,        # Vào rồi ra trong khoảng này thì miễn phí (quay đầu)
    "lost_ticket_fee": 50000,  # Phạt mất thẻ, cộng thêm vào phí gửi
    "hold_for_payment": 0,     # 1 = khách lượt có phí > 0 phải chờ bảo vệ xác nhận đã thu tiền
}

KIND_MONTHLY_VALID = "MONTHLY_VALID"
KIND_MONTHLY_EXPIRED = "MONTHLY_EXPIRED"
KIND_VISITOR = "VISITOR"
KIND_UNKNOWN = "UNKNOWN"  # Không tìm thấy lượt vào tương ứng


def compute_parking_fee(duration_s: float, tariff: dict[str, int]) -> int:
    """Tính phí gửi xe khách lượt theo thời lượng đỗ (giây)."""
    if duration_s < 0:
        duration_s = 0.0
    minutes = duration_s / 60.0
    if minutes <= tariff.get("grace_minutes", 0):
        return 0
    fee = int(tariff.get("base_fee", 0))
    extra_min = minutes - tariff.get("base_minutes", 0)
    if extra_min > 0:
        fee += math.ceil(extra_min / 60.0) * int(tariff.get("per_hour_fee", 0))
    return fee


def format_duration(duration_s: float) -> str:
    total_min = max(0, int(duration_s // 60))
    hours, mins = divmod(total_min, 60)
    return f"{hours:02d} giờ {mins:02d} phút"
