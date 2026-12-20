"""Chấm điểm lộ trình mô hình so với lộ trình người gán trong file Excel.

Chỉ số theo 陈敏颉 và cộng sự (地球信息科学学报, 2026):
- Precision / recall / F1 của các ĐIỂM (so khớp theo tên, có tính số lần lặp lại).
- Độ tương đồng CHUỖI dựa trên dãy con chung dài nhất (LCS), xét cả thứ tự:
  sim = 2 * LCS / (số điểm dự đoán + số điểm chuẩn).
- Bài người gán là "không có lộ trình": mô hình đúng khi cũng trả has_trajectory = false.
"""
import re
from collections import Counter

from app.services.normalizer import match_key

NO_TRAJ_PREFIX = ("bài", "đây không", "đây là")


def split_route(route: str) -> list[str]:
    parts = re.split(r"\s*[-–]\s*", route or "")
    return [match_key(p) for p in parts if p.strip()]


def is_no_trajectory(gold: str) -> bool:
    g = (gold or "").strip().lower()
    return not g or g.startswith(NO_TRAJ_PREFIX)


def lcs(a: list, b: list) -> int:
    dp = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            dp[i + 1][j + 1] = dp[i][j] + 1 if x == y else max(dp[i][j + 1], dp[i + 1][j])
    return dp[-1][-1]


def score(pred_route: str, pred_has: bool | None, gold_route: str) -> dict:
    if is_no_trajectory(gold_route):
        ok = pred_has is False
        return {"type": "no_trajectory", "correct": ok}
    p, g = split_route(pred_route) if pred_has else [], split_route(gold_route)
    tp = sum((Counter(p) & Counter(g)).values())
    prec = tp / len(p) if p else 0.0
    rec = tp / len(g) if g else 0.0
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
    sim = 2 * lcs(p, g) / (len(p) + len(g)) if p or g else 1.0
    return {"type": "trajectory", "precision": prec, "recall": rec, "f1": f1,
            "seq_sim": sim, "exact": p == g, "n_pred": len(p), "n_gold": len(g)}


def summarize(scores: list[dict]) -> dict:
    tr = [s for s in scores if s["type"] == "trajectory"]
    nt = [s for s in scores if s["type"] == "no_trajectory"]
    mean = lambda k: sum(s[k] for s in tr) / len(tr) if tr else 0.0
    return {
        "n_posts": len(scores),
        "macro_precision": mean("precision"),
        "macro_recall": mean("recall"),
        "macro_f1": mean("f1"),
        "mean_seq_sim": mean("seq_sim"),
        "exact_match_rate": mean("exact"),
        "no_traj_posts": len(nt),
        "no_traj_correct": sum(s["correct"] for s in nt),
    }
