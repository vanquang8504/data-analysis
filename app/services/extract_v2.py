"""Trích xuất V2: MỘT lần gọi cho mỗi bài (mỗi đoạn với bài dài), có ứng viên đánh dấu ⟦Cn⟧,
bắt buộc gán nhãn đủ; chỉ gọi thêm 1 lần SỬA khi thiếu nhãn > REPAIR_MISSING_RATIO; kiểm tra hậu kỳ bằng code.

Số request tối đa cho một bài = MAX_CALLS_PER_POST (+3 cho mỗi đoạn thêm). Mọi request đều được đếm,
kể cả request lỗi (429, 5xx, JSON hỏng, bị cắt cụt). Lỗi 429 chờ RATE_LIMIT_WAIT_S giây.
"""
import json
import re
import time
from dataclasses import dataclass, field

from app.clients.base import LLMClient, Usage, is_rate_limit
from app.config import (MAX_CALLS_PER_POST, MAX_RETRIES, MIN_HAN, RATE_LIMIT_WAIT_S, REPAIR_MISSING_RATIO,
                        V2_MAX_OUTPUT_TOKENS)
from app.services.candidates import candidate_list_text, find_candidates, group_by_name, mark_text, strip_marks
from app.services.chunker import make_chunks
from app.services.extractor import parse_json
from app.services.normalizer import canon_of
from app.services.preprocess import PostDoc
from app.services.prompt_v2 import REPAIR_TEMPLATE, SCHEMA, build_system, build_user
from app.services.verify import verify

STRENGTH = {k: i for i, k in enumerate("KMNSHPXQD")}   # D mạnh nhất


class CapExceeded(RuntimeError):
    pass


@dataclass
class V2Result:
    post_id: str
    model: str
    variant: str
    route: str = ""
    route_raw: str = ""
    has_trajectory: bool | None = None
    nodes: list = field(default_factory=list)
    labels: dict = field(default_factory=dict)
    bo_sung: list = field(default_factory=list)
    ly_do: str = ""
    n_mentions: int = 0
    n_names: int = 0
    missing_labels: list = field(default_factory=list)
    missing_ratio: float = 0.0
    dq_outside_route: list = field(default_factory=list)
    suspected_returns: list = field(default_factory=list)
    post_flags: list = field(default_factory=list)
    needs_review: bool = False
    han: int = 0
    chunks: int = 1
    usage: Usage = field(default_factory=Usage)
    usage_by_step: dict = field(default_factory=lambda: {"trich": Usage(), "sua": Usage()})
    calls: int = 0
    calls_by_step: dict = field(default_factory=lambda: {"trich": 0, "sua": 0})
    cap: int = MAX_CALLS_PER_POST
    events: list = field(default_factory=list)
    latency_s: float = 0.0
    error: str = ""

    def to_dict(self) -> dict:
        d = self.__dict__.copy()
        d["usage"] = self.usage.to_dict()
        d["usage_by_step"] = {k: v.to_dict() for k, v in self.usage_by_step.items()}
        return d


def _call(client: LLMClient, system: str, user: str, res: V2Result, step: str, schema: dict | None = None) -> dict:
    tok, last = V2_MAX_OUTPUT_TOKENS, None
    for attempt in range(MAX_RETRIES):
        if res.calls >= res.cap:
            raise CapExceeded(f"vượt trần {res.cap} request cho bài này")
        res.calls += 1
        res.calls_by_step[step] += 1
        try:
            r = client.chat(system, [{"role": "user", "content": user}], tok, schema)
        except Exception as e:                                   # lỗi API: không bị tính token
            last = e
            res.events.append(f"{step}:loi_api:{type(e).__name__}")
            if attempt < MAX_RETRIES - 1:
                time.sleep(RATE_LIMIT_WAIT_S if is_rate_limit(e) else 5 * 2 ** attempt)
            continue
        res.usage = res.usage + r.usage
        res.usage_by_step[step] = res.usage_by_step[step] + r.usage
        res.latency_s += r.latency_s
        if r.finish_reason == "length":                          # bị cắt cụt: vẫn tính tiền, tăng trần rồi gọi lại
            res.events.append(f"{step}:cat_cut")
            tok, last = int(tok * 1.5), RuntimeError("đầu ra bị cắt cụt")
            continue
        try:
            return parse_json(r.text)
        except Exception as e:
            res.events.append(f"{step}:json_hong")
            last = e
    raise RuntimeError(f"{step}: thất bại sau {MAX_RETRIES} lần ({last})")


def _norm_label(x) -> str | None:
    s = str(x or "").strip().upper()[:1]
    return s if s in STRENGTH else None


def _as_map(x, key: str, val: str) -> dict:
    """'nhan' / 'ten_viet' có thể là từ điển (định dạng cũ) hoặc mảng [{ten, nhan}] (bản 7, JSON Schema)."""
    if isinstance(x, dict):
        return {str(k): v for k, v in x.items()}
    out = {}
    for it in x if isinstance(x, list) else []:
        if isinstance(it, dict) and it.get(key):
            out[str(it[key])] = it.get(val)
    return out


def _merge_labels(dst: dict, src: dict):
    for name, lab in (src or {}).items():
        lab = _norm_label(lab)
        if lab and (name not in dst or STRENGTH[lab] > STRENGTH[dst[name]]):
            dst[name] = lab


def _canon_key(it: dict, mentions, bo_sung, ten_viet) -> str:
    from app.services.normalizer import match_key
    iid = it.get("id", "")
    m = next((m for m in mentions if m.id == iid), None)
    if it.get("thuoc"):
        return match_key(str(it["thuoc"]))
    if m:
        return match_key(m.canon or ten_viet.get(m.name, m.name))
    b = next((b for b in bo_sung if b.get("id") == iid), {})
    return match_key(canon_of(str(b.get("ten_trung", ""))) or str(b.get("ten_viet", "")) or iid)


def extract_post(client: LLMClient, doc: PostDoc, variant: str = "a", use_ner: bool = True) -> V2Result:
    res = V2Result(post_id=doc.post_id, model=client.spec.key, variant=variant, han=doc.han)
    if getattr(doc, "truncated", False):
        res.post_flags.append("thieu_noi_dung")      # bài bị cắt khi thu thập: tách khỏi phép đo, thu thập lại
    try:
        mentions = find_candidates(doc.body, use_ner=use_ner)
        # lọc trước khi gọi AI: bài gần như không có chữ, hoặc không có tên địa danh nào -> loại, không tốn tiền
        if doc.han < MIN_HAN or not mentions:
            res.post_flags.append("khong_co_chu" if doc.han < MIN_HAN else "khong_co_dia_danh")
            res.has_trajectory, res.route = False, ""
            return res
        spans = make_chunks(doc.body)
        res.chunks, res.n_mentions = len(spans), len(mentions)
        res.n_names = len(group_by_name(mentions))
        res.cap = MAX_CALLS_PER_POST + 3 * (len(spans) - 1)
        system = build_system(variant)
        merged = {"co_lo_trinh": False, "ly_do": "", "nhan": {}, "bo_sung": [], "ten_viet": {}, "lo_trinh": []}
        prev: list[str] = []
        used_ids: set[str] = set()
        for k, (s, e) in enumerate(spans):
            ms = [m for m in mentions if s <= m.start < e]
            part = f" (phần {k + 1}/{len(spans)})" if len(spans) > 1 else ""
            user = build_user(doc.post_id, doc.header_text(), mark_text(doc.body[s:e], ms, offset=s),
                              candidate_list_text(ms) or "(không có ứng viên)", part, prev[-6:])
            d = _call(client, system, user, res, "trich", SCHEMA)
            merged["co_lo_trinh"] |= bool(d.get("co_lo_trinh", bool(d.get("lo_trinh"))))  # thiếu trường -> suy từ lộ trình
            merged["ly_do"] = merged["ly_do"] or str(d.get("ly_do") or "")
            _merge_labels(merged["nhan"], _as_map(d.get("nhan"), "ten", "nhan"))
            merged["ten_viet"].update({k2: str(v) for k2, v in _as_map(d.get("ten_viet"), "ten", "ten_viet").items() if v})
            idmap = {}
            for i, b in enumerate(d.get("bo_sung") or [], 1):
                if not isinstance(b, dict):
                    continue
                old = str(b.get("id") or f"N{i}")
                new = old if len(spans) == 1 else f"N{k + 1}_{i}"
                idmap[old] = new
                merged["bo_sung"].append({**b, "id": new})
            new_items = []
            for it in d.get("lo_trinh") or []:
                if isinstance(it, dict):
                    iid = idmap.get(str(it.get("id", "")).strip(), str(it.get("id", "")).strip())
                    if iid.startswith("C") and iid in used_ids:      # cùng một lần nhắc (vùng chồng lấn) -> bỏ
                        continue
                    new_items.append({**it, "id": iid})
            if k > 0:                                                # bỏ phần đoạn sau kể lại đuôi của đoạn trước
                key = lambda it: _canon_key(it, mentions, merged["bo_sung"], merged["ten_viet"])
                old_keys = [key(it) for it in merged["lo_trinh"]]
                new_keys = [key(it) for it in new_items]
                ov = max((L for L in range(1, min(len(old_keys), len(new_keys)) + 1)
                          if old_keys[-L:] == new_keys[:L]), default=0)
                if ov:
                    res.events.append(f"ghep_doan:bo_{ov}_diem_lap")
                new_items = new_items[ov:]
            merged["lo_trinh"].extend(new_items)
            used_ids.update(it["id"] for it in new_items)
            # tên các điểm đã có, truyền sang đoạn sau
            byid = {m.id: m for m in ms}
            for it in d.get("lo_trinh") or []:
                if not isinstance(it, dict):
                    continue
                m = byid.get(str(it.get("id", "")))
                if it.get("thuoc") or m:
                    nm = str(it.get("thuoc") or m.canon or m.name)
                    if not prev or prev[-1] != nm:
                        prev.append(nm)

        # ---- gọi SỬA một lần nếu thiếu nhãn quá nhiều
        names = list(group_by_name(mentions))
        missing = [n for n in names if n not in merged["nhan"]]
        if names and len(missing) / len(names) > REPAIR_MISSING_RATIO:
            grouped = group_by_name(mentions)
            items = []
            for n in missing:
                ctx = " | ".join(strip_marks(doc.body[max(0, m.start - 40): m.end + 40]).replace("\n", " ")
                                 for m in grouped[n][:2])
                items.append(f"- {n} [{grouped[n][0].canon or 'cần tên Việt'}]: …{ctx}…")
            d2 = _call(client, system, REPAIR_TEMPLATE.format(post_id=doc.post_id, items="\n".join(items)), res, "sua")
            _merge_labels(merged["nhan"], _as_map(d2.get("nhan"), "ten", "nhan"))
            merged["ten_viet"].update({k2: str(v) for k2, v in _as_map(d2.get("ten_viet"), "ten", "ten_viet").items() if v})

        v = verify(doc.body, mentions, merged)
        res.route, res.route_raw, res.has_trajectory = v["route"], v["route_raw"], v["has_trajectory"]
        res.nodes, res.missing_labels, res.missing_ratio = v["nodes"], v["missing_labels"], v["missing_ratio"]
        res.dq_outside_route, res.post_flags, res.needs_review = v["dq_outside_route"], v["post_flags"], v["needs_review"]
        res.suspected_returns = v["suspected_returns"]
        if getattr(doc, "truncated", False) and "thieu_noi_dung" not in res.post_flags:
            res.post_flags.append("thieu_noi_dung")  # verify() ghi đè post_flags nên gắn lại ở đây
        res.labels, res.bo_sung, res.ly_do = merged["nhan"], merged["bo_sung"], merged["ly_do"]
        if not res.has_trajectory and not res.route:
            res.route = res.ly_do or "Bài không mô tả chuyến đi"
    except Exception as e:
        res.error = f"{type(e).__name__}: {str(e)[:400]}"
        res.post_flags.append("loi_api")
        res.needs_review = True
    return res
