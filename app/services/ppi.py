"""Bước 9 – Suy luận dựa trên dự đoán (PPI; Angelopoulos và cs., Science 2023) cho giá trị trung bình.

θ̂_PP = mean(f trên toàn kho N bài) − mean(f − Y trên n bài vàng)
KTC 95%: θ̂_PP ± 1,96 · sqrt( var(f_kho)/N + var(f − Y)/n )

Điều kiện: n bài vàng phải là MẪU NGẪU NHIÊN của cùng tổng thể với kho N bài. Nếu 230 bài vàng
không được rút ngẫu nhiên từ kho lớn thì kết quả chỉ mang tính tham khảo và phải ghi rõ trong báo cáo.
Đại lượng hỗ trợ: 'so_diem' (số điểm mỗi bài) và 'cap' (tỉ lệ bài có chặng A→B liền nhau).
"""
import math

from app.services.evaluator import is_no_trajectory, split_route
from app.services.normalizer import match_key


def _var(xs):
    m = sum(xs) / len(xs)
    return sum((x - m) ** 2 for x in xs) / (len(xs) - 1) if len(xs) > 1 else 0.0


def ppi_mean(f_all: list[float], f_gold: list[float], y_gold: list[float]) -> dict:
    N, n = len(f_all), len(f_gold)
    rect = [f - y for f, y in zip(f_gold, y_gold)]
    naive = sum(f_all) / N
    theta = naive - sum(rect) / n
    se = math.sqrt(_var(f_all) / N + _var(rect) / n)
    classic = sum(y_gold) / n
    se_c = math.sqrt(_var(y_gold) / n)
    return {"N_kho": N, "n_vang": n, "chi_dung_AI": round(naive, 4), "do_lech_TB_AI_tru_nguoi": round(sum(rect) / n, 4),
            "PPI": round(theta, 4), "PPI_ci95": [round(theta - 1.96 * se, 4), round(theta + 1.96 * se, 4)],
            "chi_dung_tap_vang": round(classic, 4), "tap_vang_ci95": [round(classic - 1.96 * se_c, 4), round(classic + 1.96 * se_c, 4)]}


def metric(route: str, has: bool | None, kind: str, pair: tuple[str, str] | None = None) -> float:
    pts = split_route(route) if has and not is_no_trajectory(route) else []
    if kind == "so_diem":
        return float(len(pts))
    if kind == "cap":
        a, b = (match_key(x) for x in pair)
        return float(any(x == a and y == b for x, y in zip(pts, pts[1:])))
    raise ValueError("kind phải là 'so_diem' hoặc 'cap'")
