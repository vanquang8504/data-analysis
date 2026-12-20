"""Chuẩn hóa tên địa điểm bằng tệp tri thức ngoài (data/gazetteer.json).

Theo mô-đun "khớp tên bằng truy xuất tri thức" của 陈敏颉 và cộng sự (地球信息科学学报, 2026):
mô hình trả về tên gốc tiếng Trung, chương trình tra tệp tri thức để ghi đúng tên chuẩn,
giúp xử lý tên gọi khác, viết tắt (胡志明 / 胡志明市 / 西贡) và giữ quy ước đặt tên thống nhất.
"""
import json
import re
import unicodedata
from functools import lru_cache

from app.config import ROOT

SUFFIXES = ("市", "省", "县", "区", "特别行政区")


EXTRA_PATH = ROOT / "data" / "gazetteer_extra.json"   # địa danh bổ sung sau khi người duyệt (Bước 4.1)

# Tên quá rộng (quốc gia, vùng, tỉnh) hoặc dễ nhầm: không đưa vào lưới ứng viên (codebook: cấp thành phố / điểm đến)
COARSE = {
    "越南", "中国", "国内", "柬埔寨", "老挝", "泰国", "缅甸", "马来西亚", "新加坡航空", "东南亚", "亚洲", "欧洲",
    "广西", "云南", "广东", "海南", "福建", "浙江", "江苏", "四川", "湖南", "湖北", "贵州", "北越", "南越", "中越",
    "越南北部", "越南南部", "越南中部", "大陆", "全国", "当地", "市区", "老城", "古城", "海边", "机场", "火车站",
}


@lru_cache
def gazetteer() -> dict[str, str]:
    """tên tiếng Trung (kể cả tên khác) -> tên chuẩn tiếng Việt; gộp tệp gốc và tệp bổ sung."""
    path = ROOT / "data" / "gazetteer.json"
    g = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if EXTRA_PATH.exists():
        g.update(json.loads(EXTRA_PATH.read_text(encoding="utf-8")))
    return g


def reload_gazetteer():
    gazetteer.cache_clear()
    reverse_aliases.cache_clear()
    _vi_by_key.cache_clear()


@lru_cache
def reverse_aliases() -> dict[str, list[str]]:
    """khóa so khớp của tên Việt -> mọi tên Trung tương ứng (dùng để kiểm tra câu trích có chứa tên)."""
    out: dict[str, list[str]] = {}
    for zh, vi in gazetteer().items():
        out.setdefault(match_key(vi), []).append(zh)
    return out


def canon_of(name_zh: str) -> str | None:
    """Tên chuẩn tiếng Việt của một tên Trung, None nếu gazetteer chưa có."""
    g = gazetteer()
    for cand in (name_zh.strip(), _strip_suffix(name_zh)):
        if cand in g:
            return g[cand]
    return None


def _strip_suffix(zh: str) -> str:
    zh = zh.strip()
    for s in SUFFIXES:
        if zh.endswith(s) and len(zh) > len(s) + 1:
            return zh[: -len(s)]
    return zh


def standard_name(name_zh: str, name_vi: str) -> str:
    g = gazetteer()
    for cand in (name_zh.strip(), _strip_suffix(name_zh)):
        if cand in g:
            return g[cand]
    return name_vi.strip()


@lru_cache
def _vi_by_key() -> dict[str, str]:
    out: dict[str, str] = {}
    for vi in gazetteer().values():
        out.setdefault(match_key(vi), vi)
    return out


def vi_canonical(name_vi: str) -> str:
    """Đưa tên Việt do mô hình viết (trường 'thuoc') về đúng dạng chuẩn trong gazetteer nếu có
    ('Nha Trang' -> 'Nha Trang (Khánh Hòa)', 'Thành phố Hồ Chí Minh' -> 'TP. Hồ Chí Minh'); không có thì giữ nguyên."""
    s = unicodedata.normalize("NFC", str(name_vi or "")).strip()
    return _vi_by_key().get(match_key(s), s) if s else ""


def nodes_to_route(nodes: list[dict]) -> str:
    """Ghép các điểm thành chuỗi 'A - B (quá cảnh) - C', bỏ điểm trùng liên tiếp."""
    out: list[str] = []
    for n in nodes:
        # điểm có 'thuoc' (bản 7): dùng thẳng tên thành phố đã chuẩn hoá, không tra lại tên Trung của lần nhắc
        name = n.get("route_name") or standard_name(str(n.get("name_zh", "")), str(n.get("name_vi", "")))
        if not name:
            continue
        if n.get("transit") and "quá cảnh" not in name:
            name = f"{name} (quá cảnh)"
        if out and match_key(out[-1]) == match_key(name):
            continue
        out.append(name)
    return " - ".join(out)


def match_key(name: str) -> str:
    """Khóa so khớp khi chấm điểm: phần tên trước ngoặc, chữ thường, bỏ 'TP.'."""
    s = unicodedata.normalize("NFC", name).replace("\xa0", " ")
    s = s.split("(")[0].strip().lower()
    s = re.sub(r"^(tp\.?|thành phố)\s*", "", s)
    return re.sub(r"\s+", " ", s)
