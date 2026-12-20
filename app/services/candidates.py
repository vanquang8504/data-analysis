"""Lưới ứng viên địa danh (Giai đoạn 4) — không dùng LLM, cùng đầu vào luôn cho cùng kết quả.

Ba nguồn:
  1. gazetteer: so khớp mọi tên và tên khác trong data/gazetteer.json (+ gazetteer_extra.json),
     ưu tiên chuỗi dài nhất (胡志明市 trước 胡志明);
  2. ner: từ được jieba gắn nhãn địa danh (ns) mà gazetteer chưa có (nếu đã cài jieba);
  3. pattern: mẫu câu "động từ di chuyển + tên + 站/机场/古镇…".
Mỗi LẦN NHẮC là một ứng viên riêng (giữ được các lần quay lại), có vị trí ký tự trong PostDoc.body.

Kế thừa: geoparsing hai bước (Gritta và cs. 2018; Welscher và cs. 2026), tệp tri thức địa danh
(陈敏颉 và cs. 2026), tri thức địa lý trong prompt (Hu và cs. 2023).
"""
import json
import re
from dataclasses import asdict, dataclass
from functools import lru_cache

from app.config import ROOT
from app.services.normalizer import COARSE, canon_of, gazetteer

# Từ chung chung jieba hay gắn nhầm nhãn địa danh (quan sát trên 230 bài). Danh sách tự sinh theo
# tần suất tài liệu (stage0 ghi vào data/ner_stoplist.json) được cộng thêm khi có.
STOP_NER = {
    "海滩", "城市", "海鲜", "东西", "大海", "太阳", "美丽", "巴士", "海关", "新鲜", "古镇", "入口", "立马",
    "城堡", "哥哥", "海滨", "欧美", "海洋", "美美", "夕阳", "海岛", "香水", "山城", "越美", "银联", "下山",
    "下海", "海湾", "三角梅", "大街", "大马", "滑沙", "天黑", "上岛", "满大街", "南北", "上山", "安利", "汉堡",
    "东北", "大城市", "夕阳西下", "治安", "中巴", "馆内", "古典", "古堡", "台风", "芝士", "华夏", "湖泊",
    "老城区", "深度", "高山", "碧海", "东东", "山坡", "满街", "海港", "大桥", "百万富翁", "湖畔", "大都",
    "普及", "上铺", "山洞", "拜拜", "人山人海", "上楼", "河水", "落山", "太冷", "福利", "安顿", "沧桑",
    "越野", "西瓜", "太累", "古都", "江南", "山脚", "西南", "城镇", "下坡", "礼拜", "安宁", "青春", "湖水",
    "长大", "滨海", "上路", "山竹", "大型超市", "中原", "河畔", "古街", "山丘", "山区", "串联", "福地",
    "奥巴马", "太平洋", "苏联", "登岛", "南洋", "蓉蓉", "河边", "海边", "山顶", "山上", "山下", "海上",
}
NER_STOP_FILE = ROOT / "data" / "ner_stoplist.json"


@lru_cache
def stop_ner() -> set[str]:
    extra = set(json.loads(NER_STOP_FILE.read_text(encoding="utf-8"))) if NER_STOP_FILE.exists() else set()
    return STOP_NER | extra

try:                                            # jieba là tùy chọn
    import logging

    import jieba
    import jieba.posseg as pseg
    jieba.setLogLevel(logging.WARNING)
    HAS_JIEBA = True
except Exception:                               # pragma: no cover
    HAS_JIEBA = False

MARK_L, MARK_R = "⟦", "⟧"
PATTERN = re.compile(
    r"(?:到|抵达|前往|回到|飞往|飞到|飞抵|来到|进入|离开|出发去|坐车去)"
    r"([\u4e00-\u9fff]{2,4}?)(?:机场|火车站|汽车站|码头|口岸|古镇|古城|站)")


@dataclass
class Mention:
    id: str            # C1, C2, ... theo thứ tự xuất hiện
    name: str          # tên đúng như trong bài (tiếng Trung)
    canon: str | None  # tên chuẩn tiếng Việt (None = gazetteer chưa có, mô hình phải đề xuất)
    start: int         # vị trí ký tự trong PostDoc.body
    end: int
    source: str        # gazetteer / ner / pattern

    def to_dict(self):
        return asdict(self)


@lru_cache
def _alias_index() -> dict[str, list[str]]:
    idx: dict[str, list[str]] = {}
    for a in gazetteer():
        if a and a not in COARSE:
            idx.setdefault(a[0], []).append(a)
    for k in idx:
        idx[k].sort(key=len, reverse=True)
    return idx


def reset_cache():
    _alias_index.cache_clear()
    stop_ner.cache_clear()


def _gazetteer_hits(text: str) -> list[tuple[int, int, str]]:
    idx, hits, i, n = _alias_index(), [], 0, len(text)
    while i < n:
        for a in idx.get(text[i], ()):
            if text.startswith(a, i):
                hits.append((i, i + len(a), a))
                i += len(a)
                break
        else:
            i += 1
    return hits


def _overlaps(spans: list[tuple[int, int]], s: int, e: int) -> bool:
    return any(s < b and a < e for a, b in spans)


def find_candidates(text: str, use_ner: bool = True) -> list[Mention]:
    raw: list[tuple[int, int, str, str]] = [(s, e, a, "gazetteer") for s, e, a in _gazetteer_hits(text)]
    spans = [(s, e) for s, e, _, _ in raw]
    for m in PATTERN.finditer(text):
        s, e = m.span(1)
        name = m.group(1)
        if name not in COARSE and not _overlaps(spans, s, e):
            raw.append((s, e, name, "pattern"))
            spans.append((s, e))
    if use_ner and HAS_JIEBA:
        pos = 0
        for w in pseg.cut(text):
            s, e = pos, pos + len(w.word)
            pos = e
            if (w.flag == "ns" and len(w.word) >= 2 and w.word not in COARSE and w.word not in stop_ner()
                    and not w.word.endswith(("省", "国", "洲")) and not _overlaps(spans, s, e)):
                raw.append((s, e, w.word, "ner"))
                spans.append((s, e))
    raw.sort()
    return [Mention(id=f"C{i}", name=name, canon=canon_of(name), start=s, end=e, source=src)
            for i, (s, e, name, src) in enumerate(raw, 1)]


def mark_text(text: str, mentions: list[Mention], offset: int = 0) -> str:
    """Chèn ⟦Cn⟧ ngay trước mỗi lần nhắc. offset = vị trí đầu đoạn trong body (khi chia đoạn)."""
    out, last = [], 0
    for m in mentions:
        s = m.start - offset
        out.append(text[last:s])
        out.append(f"{MARK_L}{m.id}{MARK_R}")
        last = s
    out.append(text[last:])
    return "".join(out)


def strip_marks(text: str) -> str:
    return re.sub(MARK_L + r"[CN][\d_]+" + MARK_R, "", text)


def group_by_name(mentions: list[Mention]) -> dict[str, list[Mention]]:
    g: dict[str, list[Mention]] = {}
    for m in mentions:
        g.setdefault(m.name, []).append(m)
    return g


def candidate_list_text(mentions: list[Mention]) -> str:
    """Danh sách ứng viên gom theo tên (gọn để tiết kiệm token), dạng:
    大叻 [Đà Lạt (Lâm Đồng)] – 66 lần: C1 … C134"""
    lines = []
    for name, ms in group_by_name(mentions).items():
        tag = ms[0].canon or "cần tên Việt"
        ids = ms[0].id if len(ms) == 1 else (f"{ms[0].id}, {ms[1].id}" if len(ms) == 2 else f"{ms[0].id} … {ms[-1].id}")
        lines.append(f"{name} [{tag}] – {len(ms)} lần: {ids}")
    return "\n".join(lines)


def context(text: str, m: Mention, width: int = 40) -> str:
    return text[max(0, m.start - width): m.end + width]
