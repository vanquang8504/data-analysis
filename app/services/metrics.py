"""Bước 8 – Chỉ số đánh giá, khoảng tin cậy, so sánh mô hình.

- P/R/F1 cấp điểm theo ĐA TẬP (cùng tên chuẩn; mỗi điểm vàng ghép tối đa một điểm dự đoán), micro và macro.
- Độ giống thứ tự: Sim = 2·|LCS| / (|p| + |g|) (陈敏颉 và cs. 2026).
- Tỉ lệ bịa = điểm thừa mà KHÔNG tên nào của nó có trong bài / tổng điểm dự đoán; tỉ lệ sót = FN / tổng điểm vàng.
- Khoảng tin cậy: Wilson (1927) cho tỉ lệ; bootstrap theo BÀI (Efron 1979) cho F1 và Sim.
- So hai hệ thống: McNemar (1947) trên biến "lộ trình khớp hoàn toàn" từng bài.
"""
import math
import random
import re
from collections import Counter

from app.services.evaluator import is_no_trajectory, lcs, split_route
from app.services.normalizer import match_key, reverse_aliases


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (max(0.0, c - h), min(1.0, c + h))


def mcnemar(b: int, c: int) -> dict:
    if b + c == 0:
        return {"b": b, "c": c, "chi2": 0.0, "p_value": 1.0}
    chi2 = (abs(b - c) - 1) ** 2 / (b + c)
    p = math.erfc(math.sqrt(chi2 / 2))            # p-value của χ² 1 bậc tự do
    return {"b": b, "c": c, "chi2": round(chi2, 4), "p_value": round(p, 5)}


def _in_text(key: str, body_ns: str, extra: str = "") -> bool:
    names = set(reverse_aliases().get(key, [])) | ({extra} if extra else set())
    return any(n and n in body_ns for n in names)


def score_post(pred_route: str, pred_has: bool | None, gold_route: str, body: str = "",
               pred_nodes: list | None = None) -> dict:
    if is_no_trajectory(gold_route):
        return {"type": "no_trajectory", "correct": pred_has is False,
                "tp": 0, "fp": len(split_route(pred_route)) if pred_has else 0, "fn": 0, "halluc": 0,
                "n_pred": len(split_route(pred_route)) if pred_has else 0, "n_gold": 0}
    p = split_route(pred_route) if pred_has else []
    g = split_route(gold_route)
    cp, cg = Counter(p), Counter(g)
    tp = sum((cp & cg).values())
    fp_keys = list((cp - cg).elements())
    body_ns = re.sub(r"\s+", "", body)
    zh_of = {match_key(n.get("name_vi", "")): n.get("name_zh", "") for n in (pred_nodes or [])}
    halluc = sum(1 for k in fp_keys if body and not _in_text(k, body_ns, zh_of.get(k, "")))
    prec = tp / len(p) if p else 0.0
    rec = tp / len(g) if g else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    sim = 2 * lcs(p, g) / (len(p) + len(g)) if p or g else 1.0
    return {"type": "trajectory", "tp": tp, "fp": len(p) - tp, "fn": len(g) - tp, "halluc": halluc,
            "precision": prec, "recall": rec, "f1": f1, "seq_sim": sim, "exact": p == g,
            "n_pred": len(p), "n_gold": len(g)}


def aggregate(scores: list[dict]) -> dict:
    tr = [s for s in scores if s["type"] == "trajectory"]
    nt = [s for s in scores if s["type"] == "no_trajectory"]
    TP, FP, FN = (sum(s[k] for s in tr) for k in ("tp", "fp", "fn"))
    NP, NG = sum(s["n_pred"] for s in tr), sum(s["n_gold"] for s in tr)
    mp = TP / (TP + FP) if TP + FP else 0.0
    mr = TP / (TP + FN) if TP + FN else 0.0
    mean = lambda k: sum(s[k] for s in tr) / len(tr) if tr else 0.0
    ex = sum(s["exact"] for s in tr)
    hal = sum(s["halluc"] for s in tr)
    return {
        "n_bai": len(scores), "n_bai_co_lo_trinh": len(tr), "n_bai_khong_lo_trinh": len(nt),
        "micro_precision": mp, "micro_recall": mr, "micro_f1": 2 * mp * mr / (mp + mr) if mp + mr else 0.0,
        "macro_precision": mean("precision"), "macro_recall": mean("recall"), "macro_f1": mean("f1"),
        "seq_sim": mean("seq_sim"), "khop_hoan_toan": ex / len(tr) if tr else 0.0,
        "ty_le_bia": hal / NP if NP else 0.0, "ty_le_sot": FN / NG if NG else 0.0,
        "khong_lo_trinh_dung": sum(s["correct"] for s in nt), "TP": TP, "FP": FP, "FN": FN, "so_diem_du_doan": NP,
        "so_diem_vang": NG, "so_diem_bia": hal, "so_bai_khop": ex,
    }


def with_ci(scores: list[dict], B: int = 2000, seed: int = 2026) -> dict:
    a = aggregate(scores)
    rnd = random.Random(seed)
    boot = {k: [] for k in ("micro_f1", "macro_f1", "seq_sim", "micro_precision", "micro_recall")}
    n = len(scores)
    for _ in range(B if n else 0):
        sm = aggregate([scores[rnd.randrange(n)] for _ in range(n)])
        for k in boot:
            boot[k].append(sm[k])
    ci = {}
    for k, v in boot.items():
        v.sort()
        ci[k] = (v[int(0.025 * len(v))], v[min(len(v) - 1, int(0.975 * len(v)))]) if v else (0, 0)
    ci["khop_hoan_toan"] = wilson(a["so_bai_khop"], a["n_bai_co_lo_trinh"])
    ci["ty_le_bia"] = wilson(a["so_diem_bia"], a["so_diem_du_doan"])
    ci["ty_le_sot"] = wilson(a["FN"], a["so_diem_vang"])
    ci["khong_lo_trinh_dung"] = wilson(a["khong_lo_trinh_dung"], a["n_bai_khong_lo_trinh"])
    a["ci95"] = {k: [round(x, 4) for x in v] for k, v in ci.items()}
    return a


def compare_exact(scores_a: dict[str, dict], scores_b: dict[str, dict]) -> dict:
    """McNemar trên 'đúng hoàn toàn' (bài có lộ trình: khớp hoàn toàn; bài không lộ trình: nhận đúng)."""
    ok = lambda s: s.get("exact", s.get("correct", False))
    common = sorted(set(scores_a) & set(scores_b))
    b = sum(1 for p in common if ok(scores_a[p]) and not ok(scores_b[p]))
    c = sum(1 for p in common if not ok(scores_a[p]) and ok(scores_b[p]))
    return {"so_bai_chung": len(common), **mcnemar(b, c)}
