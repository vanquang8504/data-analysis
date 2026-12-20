"""Mô hình GIẢ LẬP để chạy thử toàn bộ quy trình mà không tốn tiền, không cần API key.

Cách giả lập: đọc mã bài trong prompt, lấy lộ trình người gán trong file Excel, rồi trả JSON theo đúng
khuôn V2 với các lỗi được gieo có chủ đích và lặp lại được (cùng bài luôn ra cùng kết quả):
  - khoảng 8% điểm bị bỏ sót, 5% bài có thêm một điểm thừa, 6% bài thiếu 30% nhãn (để thử bước SỬA),
  - điểm không tìm được trong bài thì đưa vào 'bo_sung' với câu trích không có trong bài (để thử phát hiện bịa).
Số token được ƯỚC LƯỢNG từ độ dài prompt; giá tính theo Gemini 3.8 Flash. Kết quả KHÔNG phản ánh chất lượng
của mô hình thật — chỉ dùng để kiểm tra code, luồng dữ liệu và báo cáo.
"""
import hashlib
import json
import random
import re
from functools import lru_cache

from app.clients.base import LLMClient, LLMResponse, Usage
from app.config import GOLD_XLSX
from app.services.candidates import MARK_L, MARK_R
from app.services.evaluator import is_no_trajectory
from app.services.normalizer import canon_of, match_key


@lru_cache
def _gold():
    from app.services.gold import load_gold
    return load_gold(GOLD_XLSX) if GOLD_XLSX.exists() else {}


def _tok(s: str) -> int:
    han = sum(1 for ch in s if "一" <= ch <= "鿿")
    return int(han + (len(s) - han) / 3.5)


def _gold_parts(route: str) -> list[tuple[str, bool, str]]:
    out = []
    for p in re.split(r"\s*[-–]\s*", route or ""):
        if p.strip():
            out.append((match_key(p), "quá cảnh" in p.lower(), p.split("(quá cảnh)")[0].strip()))
    return out


class FakeClient(LLMClient):
    def chat(self, system, messages, max_tokens, schema=None):
        user = messages[-1]["content"]
        pid = (re.search(r"Mã bài: (\S+?)[\s.(]", user + " ") or [None, ""])[1]
        rnd = random.Random(int(hashlib.md5(pid.encode()).hexdigest(), 16))
        gold = _gold().get(pid, {}).get("route", "")
        names = re.findall(r"^(\S+) \[[^\]]*\] – \d+ lần", user, re.M)
        if "SỬA_NHÃN" in user:
            names = re.findall(r"^- (\S+) \[", user, re.M)
            keys = {k for k, _, _ in _gold_parts(gold)}
            out = {"nhan": {n: ("D" if (c := canon_of(n)) and match_key(c) in keys else "N") for n in names},
                   "ten_viet": {}}
            return self._resp(system, user, out)

        body = user.split("正文：\n", 1)[-1].split("\n\nDanh sách ứng viên", 1)[0]
        body = re.sub(r"^Các điểm lộ trình đã có.*$", "", body, flags=re.M)
        names_sorted = sorted(names, key=len, reverse=True)
        occ = []                                   # (id, name, vị trí trong văn bản đã bỏ mã)
        plain, i = "", 0
        for m in re.finditer(re.escape(MARK_L) + r"(C\d+)" + re.escape(MARK_R), body):
            plain += body[i:m.start()]
            rest = body[m.end():m.end() + 8]
            nm = next((n for n in names_sorted if rest.startswith(n)), None)
            if nm:
                occ.append((m.group(1), nm, len(plain)))
            i = m.end()
        plain += body[i:]

        if is_no_trajectory(gold):
            out = {"co_lo_trinh": False, "ly_do": gold or "Bài không mô tả chuyến đi",
                   "nhan": {n: "N" for n in names}, "bo_sung": [], "ten_viet": {}, "lo_trinh": []}
            return self._resp(system, user, out)

        parts = _gold_parts(gold)
        keys = {k for k, _, _ in parts}
        mp = re.search(r"\(phần (\d+)/(\d+)\)", user)     # bài dài: mỗi đoạn kể tiếp một phần lộ trình
        if mp:
            k, K = int(mp.group(1)), int(mp.group(2))
            G = len(parts)
            parts = parts[round((k - 1) * G / K): round(k * G / K)]
        labels = {}
        for n in names:
            c = canon_of(n)
            labels[n] = "D" if c and match_key(c) in keys else "N"
        route, bo, last = [], [], -1
        for key, transit, vi in parts:
            if rnd.random() < 0.08:                # gieo lỗi bỏ sót
                continue
            cands = [(cid, n, p) for cid, n, p in occ if (c := canon_of(n)) and match_key(c) == key]
            pick = next((x for x in cands if x[2] > last), cands[0] if cands else None)
            if pick:
                cid, n, p = pick
                last = max(last, p)
                if transit:
                    labels[n] = "Q"
                route.append({"id": cid, "loai": "Q" if transit else "D", "bang_chung": plain[p:p + len(n) + 10]})
            else:
                nid = f"N{len(bo) + 1}"
                bo.append({"id": nid, "ten_trung": "", "ten_viet": vi, "nhan": "D", "bang_chung": f"我们去了{vi}"})
                route.append({"id": nid, "loai": "D", "bang_chung": f"我们去了{vi}"})
        extra = [x for x in occ if labels.get(x[1]) == "N" and canon_of(x[1])]
        if extra and rnd.random() < 0.05:          # gieo lỗi thêm điểm thừa (câu trích có thật)
            cid, n, p = rnd.choice(extra)
            labels[n] = "D"
            route.insert(rnd.randrange(len(route) + 1), {"id": cid, "loai": "D", "bang_chung": plain[p:p + len(n) + 8]})
        if names and rnd.random() < 0.06:          # gieo lỗi thiếu nhãn
            for n in rnd.sample(names, max(1, int(len(names) * 0.3))):
                labels.pop(n, None)
        out = {"co_lo_trinh": True, "ly_do": "", "nhan": labels, "bo_sung": bo, "ten_viet": {}, "lo_trinh": route}
        return self._resp(system, user, out)

    def _resp(self, system, user, out):
        text = json.dumps(out, ensure_ascii=False)
        return LLMResponse(text=text, usage=Usage(input_tokens=_tok(system + user), output_tokens=_tok(text)),
                           latency_s=0.0, raw_model="fake", finish_reason="stop")
