"""Giao diện chung cho mọi nhà cung cấp mô hình."""
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict

from app.config import ModelSpec


@dataclass
class Usage:
    input_tokens: int = 0        # tổng token đầu vào (kể cả phần trúng cache)
    cached_tokens: int = 0       # phần đầu vào trúng cache
    output_tokens: int = 0       # tổng token đầu ra (kể cả token suy luận)
    reasoning_tokens: int = 0    # phần đầu ra là suy luận (nếu hãng báo cáo)

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(*(a + b for a, b in zip(asdict(self).values(), asdict(other).values())))

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class LLMResponse:
    text: str
    usage: Usage = field(default_factory=Usage)
    latency_s: float = 0.0
    raw_model: str = ""
    finish_reason: str = ""      # "stop" = trả lời xong; "length" = bị cắt cụt vì hết token đầu ra


def is_rate_limit(e: Exception) -> bool:
    """Lỗi 429 (vượt giới hạn tần suất / hạn mức) của mọi SDK."""
    return "RateLimit" in type(e).__name__ or getattr(e, "status_code", None) == 429


class LLMClient(ABC):
    def __init__(self, spec: ModelSpec, api_key: str):
        self.spec = spec
        self.api_key = api_key
        self._lock = threading.Lock()
        self._last_call = 0.0

    def throttle(self):
        """Chờ cho đủ khoảng cách min_interval_s giữa hai lượt gọi (chung cho mọi luồng)."""
        if self.spec.min_interval_s <= 0:
            return
        with self._lock:
            wait = self._last_call + self.spec.min_interval_s - time.time()
            if wait > 0:
                time.sleep(wait)
            self._last_call = time.time()

    @abstractmethod
    def chat(self, system: str, messages: list[dict], max_tokens: int, schema: dict | None = None) -> LLMResponse:
        """schema: JSON Schema cho Structured Outputs (bỏ qua nếu nhà cung cấp không hỗ trợ).
        Gửi hội thoại (system + danh sách message user/assistant), trả về văn bản và số token."""
