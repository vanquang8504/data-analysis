"""Chạy nhiều mô hình trên toàn bộ bài, lưu kết quả từng bài, tổng hợp token, chi phí và điểm số."""
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment

from app.clients.base import Usage
from app.clients.factory import make_client
from app.config import DATA_DIR, GOLD_XLSX, MODELS, OUTPUT_DIR
from app.services.cost import cost_usd, estimate_post
from app.services.evaluator import score, summarize
from app.services.extractor import extract
from app.services.gold import load_gold
from app.services.preprocess import load_post


def list_posts(limit: int | None = None) -> list[tuple[str, Path]]:
    gold = load_gold(GOLD_XLSX)
    posts = [(pid, DATA_DIR / f"{pid}.txt") for pid in gold if (DATA_DIR / f"{pid}.txt").exists()]
    return posts[:limit] if limit else posts


def _out_path(model_key: str, pid: str) -> Path:
    return OUTPUT_DIR / "raw" / model_key / f"{pid}.json"


def _needs_run(model_key: str, pid: str) -> bool:
    """Chưa có kết quả, hoặc lần trước bị lỗi (mạng, hết hạn mức ngày...) thì chạy lại."""
    p = _out_path(model_key, pid)
    if not p.exists():
        return True
    try:
        return bool(json.loads(p.read_text(encoding="utf-8")).get("error"))
    except Exception:
        return True


# ---------------------------------------------------------------- estimate
def estimate(model_keys: list[str], limit: int | None, verify: bool) -> list[dict]:
    posts = list_posts(limit)
    texts = [load_post(p) for _, p in posts]
    rows = []
    for k in model_keys:
        spec = MODELS[k]
        total = Usage()
        for t in texts:
            total = total + estimate_post(spec, t, verify)
        rows.append({"model": spec.name, "posts": len(texts), "input_tokens": total.input_tokens,
                     "output_tokens": total.output_tokens,
                     "total_tokens": total.input_tokens + total.output_tokens,
                     "cost_usd": cost_usd(spec, total)})
    return rows


# ---------------------------------------------------------------- run
def extract_text(model_key: str, post_id: str, text: str, verify: bool = False, client=None) -> dict:
    """Trích một bài (văn bản đã làm sạch) với một mô hình, trả về dict kết quả kèm token và chi phí."""
    spec = MODELS[model_key]
    client = client or make_client(spec)
    ts = datetime.now(timezone.utc)
    res = extract(client, post_id, text, verify=verify)
    d = res.to_dict()
    d["model_name"] = spec.name
    d["timestamp_utc"] = ts.isoformat()
    d["cost_usd"] = cost_usd(spec, res.usage, ts)
    return d


def run_model(model_key: str, posts, workers: int, verify: bool, force: bool, on_progress=None) -> None:
    spec = MODELS[model_key]
    client = make_client(spec)
    todo = [(pid, p) for pid, p in posts if force or _needs_run(model_key, pid)]
    print(f"\n[{spec.name}] {len(posts) - len(todo)} bài đã có kết quả, cần chạy {len(todo)} bài")

    def work(pid, path):
        d = extract_text(model_key, pid, load_post(path), verify, client)
        out = _out_path(model_key, pid)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        return d

    done = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(work, pid, p): pid for pid, p in todo}
        for f in as_completed(futs):
            d = f.result()
            done += 1
            flag = "LỖI: " + d["error"][:80] if d["error"] else d["route"][:90]
            print(f"  {done}/{len(todo)} {d['post_id']}: {flag}")
            if on_progress:
                on_progress(model_key, done, len(todo), d)


# ---------------------------------------------------------------- report
def load_results(model_key: str, pids: list[str]) -> dict[str, dict]:
    out = {}
    for pid in pids:
        p = _out_path(model_key, pid)
        if p.exists():
            out[pid] = json.loads(p.read_text(encoding="utf-8"))
    return out


def build_report(model_keys: list[str], posts) -> Path:
    return _build_report(model_keys, posts)[0]


def report_summary(model_keys: list[str], posts) -> tuple[Path, list[dict]]:
    """Như build_report nhưng trả thêm bảng tổng hợp dạng dict (dùng cho API)."""
    return _build_report(model_keys, posts)


def _build_report(model_keys: list[str], posts) -> tuple[Path, list[dict]]:
    gold = load_gold(GOLD_XLSX)
    pids = [pid for pid, _ in posts]
    results = {k: load_results(k, pids) for k in model_keys}

    summary_rows, detail_rows = [], []
    for k in model_keys:
        spec, res = MODELS[k], results[k]
        u, cost, calls, errors, latency, scores = Usage(), 0.0, 0, 0, 0.0, []
        for pid in pids:
            d = res.get(pid)
            if not d:
                continue
            du = Usage(**d["usage"])
            u, cost, calls, latency = u + du, cost + d["cost_usd"], calls + d["calls"], latency + d["latency_s"]
            if d["error"]:
                errors += 1
            s = score(d["route"], d["has_trajectory"], gold[pid]["route"])
            scores.append(s)
            detail_rows.append([spec.name, pid, gold[pid]["route"], d["route"], d["error"],
                                du.input_tokens, du.cached_tokens, du.output_tokens, du.reasoning_tokens,
                                round(d["cost_usd"], 6), round(s.get("f1", float(s.get("correct", 0))), 4),
                                round(s.get("seq_sim", float(s.get("correct", 0))), 4)])
        m = summarize(scores) if scores else {}
        n = len(res)
        summary_rows.append([
            spec.name, n, errors, calls, u.input_tokens, u.cached_tokens, u.output_tokens, u.reasoning_tokens,
            u.input_tokens + u.output_tokens, round((u.input_tokens + u.output_tokens) / n) if n else 0,
            round(cost, 4), round(latency / n, 1) if n else 0,
            round(m.get("macro_precision", 0), 4), round(m.get("macro_recall", 0), 4), round(m.get("macro_f1", 0), 4),
            round(m.get("mean_seq_sim", 0), 4), round(m.get("exact_match_rate", 0), 4),
            f'{m.get("no_traj_correct", 0)}/{m.get("no_traj_posts", 0)}',
        ])

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tong_hop"
    _sheet(ws, ["Mô hình", "Số bài", "Lỗi", "Số lượt gọi", "Token vào", "Token vào (cache)", "Token ra",
                "Token suy luận", "Tổng token", "Token TB / bài", "Chi phí (USD)", "Giây TB / bài",
                "Precision điểm", "Recall điểm", "F1 điểm", "Tương đồng chuỗi", "Khớp hoàn toàn",
                "Bài không lộ trình đúng"], summary_rows)

    ws2 = wb.create_sheet("Lo_trinh")
    head = ["post_id", "Tầng", "Lộ trình người gán"] + [MODELS[k].name for k in model_keys]
    rows = [[pid, gold[pid]["tang"], gold[pid]["route"]] + [results[k].get(pid, {}).get("route", "") for k in model_keys]
            for pid in pids]
    _sheet(ws2, head, rows, wrap=True)

    ws3 = wb.create_sheet("Chi_tiet")
    _sheet(ws3, ["Mô hình", "post_id", "Lộ trình người gán", "Lộ trình mô hình", "Lỗi", "Token vào",
                 "Token vào (cache)", "Token ra", "Token suy luận", "Chi phí (USD)", "F1 điểm", "Tương đồng chuỗi"],
           detail_rows)

    OUTPUT_DIR.mkdir(exist_ok=True)
    path = OUTPUT_DIR / f"ket_qua_{datetime.now():%Y%m%d_%H%M}.xlsx"
    wb.save(path)

    print("\n=== TỔNG HỢP ===")
    for r in summary_rows:
        print(f"{r[0]:18s} bài {r[1]:>3}  lỗi {r[2]:>2}  tổng token {r[8]:>10,}  "
              f"(vào {r[4]:,} / ra {r[6]:,})  chi phí ${r[10]:.4f}  F1 {r[14]:.3f}  tương đồng chuỗi {r[15]:.3f}")
    print(f"\nĐã lưu: {path}")
    keys = ["model", "posts", "errors", "calls", "input_tokens", "cached_tokens", "output_tokens",
            "reasoning_tokens", "total_tokens", "avg_tokens_per_post", "cost_usd", "avg_seconds_per_post",
            "precision", "recall", "f1", "seq_sim", "exact_match", "no_trajectory_correct"]
    return path, [dict(zip(keys, r)) for r in summary_rows]


def _sheet(ws, header, rows, wrap=False):
    ws.append(header)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="305496")
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for r in rows:
        ws.append(r)
    for col in ws.columns:
        width = max(len(str(c.value or "")) for c in col[:50])
        ws.column_dimensions[col[0].column_letter].width = min(60 if wrap else 40, max(10, width + 2))
    if wrap:
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "B2"
