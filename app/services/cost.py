"""Tính chi phí từ số token thực tế, và ước tính trước khi chạy (lệnh `estimate`)."""
from datetime import datetime, timezone

from app.clients.base import Usage
from app.config import ModelSpec
from app.services.prompt import SYSTEM_PROMPT, USER_TEMPLATE


def is_deepseek_peak(ts: datetime) -> bool:
    """Giờ cao điểm DeepSeek: 01–04 và 06–10 UTC, thứ Hai–thứ Sáu (không xét ngày lễ Trung Quốc)."""
    ts = ts.astimezone(timezone.utc)
    return ts.weekday() < 5 and (1 <= ts.hour < 4 or 6 <= ts.hour < 10)


def cost_usd(spec: ModelSpec, u: Usage, ts: datetime | None = None) -> float:
    p_in, p_out = spec.price_in, spec.price_out
    if spec.peak_price and ts and is_deepseek_peak(ts):
        p_in, p_out = spec.peak_price
    cached_price = spec.price_cached if spec.price_cached is not None else p_in
    if spec.peak_price and ts and is_deepseek_peak(ts) and spec.price_cached is not None:
        cached_price = spec.price_cached * 2
    uncached = max(0, u.input_tokens - u.cached_tokens)
    return (uncached * p_in + u.cached_tokens * cached_price + u.output_tokens * p_out) / 1_000_000


# Ước lượng số token cho văn bản hỗn hợp: chữ Hán theo tỉ lệ của mô hình, ký tự Latin ~ 4 ký tự / token
def estimate_tokens(text: str, tokens_per_han: float) -> int:
    han = sum(1 for ch in text if "一" <= ch <= "鿿")
    other = len(text) - han
    return int(han * tokens_per_han + other / 4)


def estimate_post(spec: ModelSpec, text: str, verify: bool = False) -> Usage:
    prompt_tokens = estimate_tokens(SYSTEM_PROMPT + USER_TEMPLATE, spec.tokens_per_char)
    inp = prompt_tokens + estimate_tokens(text, spec.tokens_per_char)
    out = 250  # JSON khoảng 8 điểm × ~25 token + khung
    if verify:
        inp = inp * 2 + out + 120
        out *= 2
    return Usage(input_tokens=inp, output_tokens=out)
