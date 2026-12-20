"""Chia bài dài thành đoạn (Bước 3.3).

Bài có hơn CHUNK_THRESHOLD_HAN chữ Hán được cắt thành các đoạn khoảng CHUNK_SIZE_CHARS ký tự,
cắt ở dấu kết câu gần nhất, hai đoạn liền nhau chồng lấn CHUNK_OVERLAP_CHARS ký tự.
Kế thừa: Liu và cs. (TACL 2024) — mô hình bỏ sót thông tin nằm giữa văn bản dài.
"""
from app.config import CHUNK_OVERLAP_CHARS, CHUNK_SIZE_CHARS, CHUNK_THRESHOLD_HAN

ENDS = "。！？!?\n"


def han_count(text: str) -> int:
    return sum(1 for ch in text if "一" <= ch <= "鿿")


def make_chunks(text: str, threshold: int = CHUNK_THRESHOLD_HAN, size: int = CHUNK_SIZE_CHARS,
                overlap: int = CHUNK_OVERLAP_CHARS) -> list[tuple[int, int]]:
    """Trả về danh sách (đầu, cuối) theo vị trí ký tự. Bài ngắn: một đoạn duy nhất."""
    n = len(text)
    if han_count(text) <= threshold:
        return [(0, n)]
    spans, start = [], 0
    while start < n:
        end = min(n, start + size)
        if end < n:                                   # lùi về dấu kết câu gần nhất (trong 20% cuối đoạn)
            cut = max(text.rfind(c, start + int(size * 0.8), end) for c in ENDS)
            if cut > start:
                end = cut + 1
        spans.append((start, end))
        if end >= n:
            break
        start = max(end - overlap, start + 1)
    return spans
