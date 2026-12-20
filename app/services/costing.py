"""Chi phí THẬT từ một lần chạy và ngoại suy cho kho lớn (ví dụ 10.000 bài).

- Chi phí từng bài lấy từ số token API trả về (không ước tính), tách theo bước: trích / sửa.
- Ngoại suy: hồi quy tuyến tính  chi_phí_bài = a + b · số_chữ_Hán  trên các bài đã chạy,
  rồi áp cho phân bố độ dài của kho cần chạy; khoảng tin cậy 95% bằng bootstrap theo bài.
"""
import random
from pathlib import Path

from app.services.preprocess import load_doc


def _fit(xs: list[float], ys: list[float]) -> tuple[float, float]:
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx else 0.0
    return my - b * mx, b


def corpus_lengths(src: Path) -> list[int]:
    return [load_doc(f).han for f in sorted(src.glob("*.txt"))]


def cost_report(results: list[dict], corpus: list[int] | None = None, target_n: int | None = None,
                usd_vnd: float = 27000, B: int = 1000) -> dict:
    ok = [r for r in results if not r.get("error")]
    if not ok:
        return {"loi": "chưa có kết quả hợp lệ"}
    n = len(ok)
    tot = sum(r["cost_usd"] for r in ok)
    calls = sum(r["calls"] for r in results)
    by_step = {}
    for step in ("trich", "sua"):
        u_in = sum(r.get("usage_by_step", {}).get(step, {}).get("input_tokens", 0) for r in ok)
        u_out = sum(r.get("usage_by_step", {}).get(step, {}).get("output_tokens", 0) for r in ok)
        by_step[step] = {"so_lan_goi": sum(r.get("calls_by_step", {}).get(step, 0) for r in results),
                         "token_vao": u_in, "token_ra": u_out}
    rep = {
        "so_bai": n, "so_bai_loi": len(results) - n, "tong_chi_phi_usd": round(tot, 4),
        "chi_phi_tb_moi_bai_usd": round(tot / n, 6), "tong_so_lan_goi": calls,
        "so_lan_goi_tb_moi_bai": round(calls / len(results), 3),
        "ty_le_bai_phai_goi_sua": round(sum(1 for r in ok if r.get("calls_by_step", {}).get("sua", 0)) / n, 3),
        "ty_le_bai_chia_doan": round(sum(1 for r in ok if r.get("chunks", 1) > 1) / n, 3),
        "token_vao_tb": round(sum(r["usage"]["input_tokens"] for r in ok) / n),
        "token_ra_tb": round(sum(r["usage"]["output_tokens"] for r in ok) / n),
        "theo_buoc": by_step,
    }
    xs, ys = [r.get("han", 0) for r in ok], [r["cost_usd"] for r in ok]
    a, b = _fit(xs, ys)
    rep["mo_hinh_chi_phi"] = {"a_usd": a, "b_usd_moi_chu_han": b}
    if corpus or target_n:
        if not corpus:                                   # không có kho: dùng phân bố độ dài của chính các bài đã chạy
            rnd0 = random.Random(1)
            corpus = [rnd0.choice(xs) for _ in range(target_n)]
        if target_n and len(corpus) != target_n:         # co giãn theo số bài mục tiêu
            scale = target_n / len(corpus)
        else:
            scale = 1.0
        est = sum(max(0.0, a + b * h) for h in corpus) * scale
        rnd = random.Random(2026)
        boots = []
        for _ in range(B):
            idx = [rnd.randrange(n) for _ in range(n)]
            a2, b2 = _fit([xs[i] for i in idx], [ys[i] for i in idx])
            boots.append(sum(max(0.0, a2 + b2 * h) for h in corpus) * scale)
        boots.sort()
        lo, hi = boots[int(0.025 * B)], boots[int(0.975 * B) - 1]
        rep["ngoai_suy"] = {"so_bai": int(len(corpus) * scale), "chu_han_tb": round(sum(corpus) / len(corpus)),
                            "uoc_tinh_usd": round(est, 2), "ci95_usd": [round(lo, 2), round(hi, 2)],
                            "uoc_tinh_vnd": round(est * usd_vnd), "ty_gia_dung": usd_vnd}
    return rep
