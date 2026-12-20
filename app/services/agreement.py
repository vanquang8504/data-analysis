"""Bước 2.4 – Đồng thuận giữa người A và người B (mức trần của con người).

Hai tầng:
  - tầng điểm: F1 (A làm chuẩn) và Krippendorff's α định danh trên bảng có/không;
    đơn vị = mỗi (bài, địa danh) với địa danh thuộc HỢP của: tên chuẩn của lưới ứng viên trong bài,
    điểm A ghi, điểm B ghi (Hayes & Krippendorff 2007);
  - tầng thứ tự: Sim = 2·|LCS| / (|A| + |B|).
Khoảng tin cậy 95% bằng bootstrap theo bài. Ngưỡng: α ≥ 0,80 đạt; 0,667–0,80 sửa codebook; < 0,667 không dùng được.
"""
import random

import openpyxl

from app.config import DATA_DIR, GOLD_XLSX
from app.services.candidates import find_candidates
from app.services.evaluator import is_no_trajectory, lcs, split_route
from app.services.gold import ROUTE_COL
from app.services.normalizer import match_key
from app.services.preprocess import load_doc


def load_sheet(path, sheet: str) -> dict[str, str]:
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    if sheet not in wb.sheetnames:
        raise RuntimeError(f"Không có sheet '{sheet}' trong {path}. Các sheet: {wb.sheetnames}")
    out, header = {}, False
    for row in wb[sheet].iter_rows(values_only=True):
        if not header:
            header = bool(row) and row[0] == "post_id"
            continue
        if row and row[0] is not None and len(row) >= ROUTE_COL and row[ROUTE_COL - 1]:
            out[str(row[0]).strip().removesuffix(".0")] = str(row[ROUTE_COL - 1]).strip()
    return out


def alpha_nominal(units: list[tuple[int, int]]) -> float:
    """Krippendorff's α định danh cho 2 người, không khuyết (mỗi đơn vị là cặp giá trị)."""
    if not units:
        return float("nan")
    vals = [v for u in units for v in u]
    n = len(vals)
    nc = {v: vals.count(v) for v in set(vals)}
    disagree = sum(1 for a, b in units if a != b)
    d_o = 2 * disagree / n                               # (o_01 + o_10) / n
    d_e = sum(nc[c] * nc[k] for c in nc for k in nc if c != k) / (n * (n - 1))
    return 1.0 - d_o / d_e if d_e else 1.0


def _post_units(pid: str, ra: str, rb: str) -> list[tuple[int, int]]:
    a = set(split_route(ra)) if not is_no_trajectory(ra) else set()
    b = set(split_route(rb)) if not is_no_trajectory(rb) else set()
    cands = {match_key(m.canon) for m in find_candidates(load_doc(DATA_DIR / f"{pid}.txt").body) if m.canon}
    return [(int(k in a), int(k in b)) for k in sorted(cands | a | b)]


def _pair_scores(ra: str, rb: str) -> dict:
    if is_no_trajectory(ra) or is_no_trajectory(rb):
        return {"both_no": is_no_trajectory(ra) and is_no_trajectory(rb), "f1": None, "sim": None}
    a, b = split_route(ra), split_route(rb)
    from collections import Counter
    tp = sum((Counter(a) & Counter(b)).values())
    p, r = tp / len(b) if b else 0, tp / len(a) if a else 0
    return {"f1": 2 * p * r / (p + r) if p + r else 0.0, "sim": 2 * lcs(a, b) / (len(a) + len(b)), "both_no": False}


def agreement(sheet_b: str = "PHIEU_nguoi_B", file_b=None, sheet_a: str | None = None, B: int = 1000) -> dict:
    A = load_sheet(GOLD_XLSX, sheet_a or openpyxl.load_workbook(GOLD_XLSX, read_only=True).sheetnames[0])
    Bm = load_sheet(file_b or GOLD_XLSX, sheet_b)
    common = sorted(set(A) & set(Bm))
    if not common:
        raise RuntimeError("Hai phiếu không có bài chung nào")
    units = {p: _post_units(p, A[p], Bm[p]) for p in common}
    pairs = {p: _pair_scores(A[p], Bm[p]) for p in common}

    def summary(ps):
        us = [u for p in ps for u in units[p]]
        f1s = [pairs[p]["f1"] for p in ps if pairs[p]["f1"] is not None]
        sims = [pairs[p]["sim"] for p in ps if pairs[p]["sim"] is not None]
        return {"alpha": alpha_nominal(us), "f1": sum(f1s) / len(f1s) if f1s else 0.0,
                "sim": sum(sims) / len(sims) if sims else 0.0}

    est = summary(common)
    rnd = random.Random(2026)
    boots = [summary([rnd.choice(common) for _ in common]) for _ in range(B)]
    ci = {}
    for k in est:
        v = sorted(b[k] for b in boots)
        ci[k] = [round(v[int(0.025 * B)], 4), round(v[int(0.975 * B) - 1], 4)]
    verdict = "đạt (α ≥ 0,80)" if est["alpha"] >= 0.8 else \
        "cần sửa codebook và gán lại phần lệch (0,667 ≤ α < 0,80)" if est["alpha"] >= 0.667 else "không dùng được (α < 0,667)"
    lech = [{"post_id": p, "nguoi_A": A[p], "nguoi_B": Bm[p], "f1": pairs[p]["f1"], "sim": pairs[p]["sim"]}
            for p in common if (pairs[p]["f1"] is not None and pairs[p]["f1"] < 1)
            or (pairs[p]["f1"] is None and not pairs[p]["both_no"])]
    return {"so_bai_chung": len(common), "uoc_luong": {k: round(v, 4) for k, v in est.items()}, "ci95": ci,
            "ket_luan": verdict, "cac_bai_lech_can_phan_xu": lech}
