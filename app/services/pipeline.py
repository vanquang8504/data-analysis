"""Điều phối quy trình V2: chạy (run) có manifest, khoá tập test, đánh giá, độ bền vững, baseline,
hàng đợi người duyệt, chi phí và PPI. Mỗi lần chạy nằm trong outputs/runs/<tên>/:
  manifest.json      cấu hình đầy đủ (model ID, mã băm prompt, tham số, seed, mã băm tập test, thời điểm)
  posts/<id>.json    kết quả từng bài (lộ trình, nhãn, câu trích, cảnh báo, token, chi phí, số lần gọi)
  danh_gia.xlsx/json kết quả đánh giá (sau lệnh evaluate)
"""
import hashlib
import json
import platform
import statistics
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

from app import config as C
from app.clients.factory import make_client
from app.config import DATA_DIR, GOLD_XLSX, MODELS, RUNS_DIR
from app.services.candidates import find_candidates, strip_marks
from app.services.cost import cost_usd
from app.services.costing import corpus_lengths, cost_report
from app.services.extract_v2 import extract_post
from app.services.gold import load_gold
from app.services.metrics import compare_exact, score_post, with_ci
from app.services.normalizer import nodes_to_route
from app.services.ppi import metric, ppi_mean
from app.services.preprocess import load_doc
from app.services.prompt_v2 import prompt_hash
from app.services.split import SPLIT_FILE, ids_for, length_tier, load_split

TEST_LOCK = RUNS_DIR / "TEST_LOCK.json"
_running_models: set[str] = set()
_guard = threading.Lock()


# ------------------------------------------------------------------ cấu hình, manifest, khoá test
def config_hash(model: str, variant: str, use_ner: bool) -> str:
    s = MODELS[model]
    blob = json.dumps({
        "model_id": s.model_id, "extra_body": s.extra_body, "use_temperature": s.use_temperature,
        "prompt": prompt_hash(variant), "use_ner": use_ner,
        **{k: getattr(C, k) for k in ("CHUNK_THRESHOLD_HAN", "CHUNK_SIZE_CHARS", "CHUNK_OVERLAP_CHARS",
                                      "REPAIR_MISSING_RATIO", "EVIDENCE_MIN_SIM", "V2_MAX_OUTPUT_TOKENS")},
    }, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def _manifest(name, model, split, variant, ids, use_ner) -> dict:
    s = MODELS[model]
    sp = json.loads(SPLIT_FILE.read_text(encoding="utf-8")) if SPLIT_FILE.exists() else {}
    return {
        "ten_lan_chay": name, "tao_luc_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mo_hinh": {"key": model, "ten": s.name, "model_id": s.model_id, "provider": s.provider,
                    "gia_vao": s.price_in, "gia_ra": s.price_out, "extra_body": s.extra_body,
                    "temperature": 0 if s.use_temperature else "mặc định của hãng"},
        "prompt_bien_the": variant, "prompt_sha256": prompt_hash(variant), "dung_ner": use_ner,
        "tham_so": {k: getattr(C, k) for k in ("MAX_RETRIES", "MAX_CALLS_PER_POST", "RATE_LIMIT_WAIT_S",
                                               "CHUNK_THRESHOLD_HAN", "CHUNK_SIZE_CHARS", "CHUNK_OVERLAP_CHARS",
                                               "REPAIR_MISSING_RATIO", "EVIDENCE_MIN_SIM", "V2_MAX_OUTPUT_TOKENS")},
        "config_hash": config_hash(model, variant, use_ner),
        "tap": split, "so_bai": len(ids), "split_seed": sp.get("seed"), "sha256_test": sp.get("sha256_test"),
        "python": platform.python_version(),
    }


def _check_test_lock(model, variant, use_ner, allow_new: bool):
    if not TEST_LOCK.exists():
        return
    lock = json.loads(TEST_LOCK.read_text(encoding="utf-8"))
    ch = config_hash(model, variant, use_ner)
    if lock["config_hash"] != ch and not allow_new:
        raise RuntimeError(
            f"Tập test đã được chạy với cấu hình {lock['config_hash']} (lần chạy '{lock['ten_lan_chay']}'). "
            f"Cấu hình hiện tại {ch} khác. Chạy lại test bằng cấu hình mới sẽ làm mất ý nghĩa của tập test; "
            "chỉ làm khi có lý do và ghi vào báo cáo (tham số allow_new_test_config).")


# ------------------------------------------------------------------ chạy
def post_path(name, pid):
    return RUNS_DIR / name / "posts" / f"{pid}.json"


def run(name: str, model: str, split: str = "dev", variant: str = "a", workers: int = 4, limit: int | None = None,
        force: bool = False, use_ner: bool = True, allow_new_test_config: bool = False, on_progress=None) -> dict:
    if model not in MODELS:
        raise ValueError(f"Không có mô hình {model}")
    with _guard:
        if model in _running_models:
            raise RuntimeError(f"Mô hình {model} đang được chạy ở một tác vụ khác — chờ xong rồi chạy tiếp "
                               "(tránh hai tác vụ cùng dùng chung hạn mức gây lỗi 429).")
        _running_models.add(model)
    try:
        ids = ids_for(split)
        ids = ids[:limit] if limit else ids
        if split == "test":
            _check_test_lock(model, variant, use_ner, allow_new_test_config)
        d = RUNS_DIR / name / "posts"
        d.mkdir(parents=True, exist_ok=True)
        (RUNS_DIR / name / "manifest.json").write_text(
            json.dumps(_manifest(name, model, split, variant, ids, use_ner), ensure_ascii=False, indent=1), encoding="utf-8")
        spec = MODELS[model]
        client = make_client(spec)

        def need(pid):
            p = post_path(name, pid)
            if force or not p.exists():
                return True
            try:
                return bool(json.loads(p.read_text(encoding="utf-8")).get("error"))
            except Exception:
                return True

        todo = [p for p in ids if need(p)]

        def work(pid):
            ts = datetime.now(timezone.utc)
            res = extract_post(client, load_doc(DATA_DIR / f"{pid}.txt"), variant, use_ner)
            out = res.to_dict()
            out.update(model_name=spec.name, timestamp_utc=ts.isoformat(timespec="seconds"),
                       cost_usd=cost_usd(spec, res.usage, ts))
            post_path(name, pid).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
            return out

        done, errors = 0, 0
        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            for f in as_completed([ex.submit(work, p) for p in todo]):
                r = f.result()
                done += 1
                errors += bool(r["error"])
                print(f"  [{name}] {done}/{len(todo)} {r['post_id']}: "
                      f"{('LỖI ' + r['error'][:70]) if r['error'] else r['route'][:80]}  (gọi {r['calls']})")
                if on_progress:
                    on_progress(done, len(todo), r)
        if split == "test" and not TEST_LOCK.exists():
            TEST_LOCK.write_text(json.dumps({"config_hash": config_hash(model, variant, use_ner), "ten_lan_chay": name,
                                             "khoa_luc": datetime.now().isoformat(timespec="seconds"),
                                             "sha256_test": load_split()["sha256_test"]}, ensure_ascii=False, indent=1),
                                 encoding="utf-8")
        return {"ten": name, "so_bai": len(ids), "da_chay": done, "loi": errors}
    finally:
        with _guard:
            _running_models.discard(model)


def load_run(name: str) -> dict[str, dict]:
    d = RUNS_DIR / name / "posts"
    if not d.exists():
        raise RuntimeError(f"Chưa có lần chạy '{name}'")
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(d.glob("*.json"))}


def list_runs() -> list[dict]:
    out = []
    for d in sorted(RUNS_DIR.glob("*/manifest.json")):
        m = json.loads(d.read_text(encoding="utf-8"))
        out.append({"ten": m["ten_lan_chay"], "mo_hinh": m["mo_hinh"]["key"], "tap": m["tap"],
                    "prompt": m["prompt_bien_the"], "so_bai": m["so_bai"],
                    "so_bai_da_co": len(list((d.parent / "posts").glob("*.json"))), "tao_luc": m["tao_luc_utc"]})
    return out


# ------------------------------------------------------------------ baseline
def baseline_gazetteer(name: str = "baseline_gazetteer", split: str = "test") -> dict:
    """Đối chứng (a) ở Bước 8.4: lấy mọi địa danh gazetteer theo thứ tự xuất hiện, bỏ trùng liền nhau."""
    ids = ids_for(split)
    (RUNS_DIR / name / "posts").mkdir(parents=True, exist_ok=True)
    man = {"ten_lan_chay": name, "tao_luc_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "mo_hinh": {"key": "baseline-gazetteer", "ten": "Chỉ dùng gazetteer", "model_id": "-"},
           "prompt_bien_the": "-", "tap": split, "so_bai": len(ids)}
    (RUNS_DIR / name / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    for pid in ids:
        doc = load_doc(DATA_DIR / f"{pid}.txt")
        ms = [m for m in find_candidates(doc.body, use_ner=False) if m.canon]
        nodes = [{"name_zh": m.name, "name_vi": m.canon, "transit": False} for m in ms]
        route = nodes_to_route(nodes)
        out = {"post_id": pid, "model": "baseline-gazetteer", "model_name": "Chỉ dùng gazetteer", "route": route,
               "has_trajectory": bool(nodes), "nodes": nodes, "han": doc.han, "calls": 0, "cost_usd": 0.0,
               "usage": {"input_tokens": 0, "cached_tokens": 0, "output_tokens": 0, "reasoning_tokens": 0},
               "error": "", "needs_review": False, "post_flags": []}
        post_path(name, pid).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"ten": name, "so_bai": len(ids)}


# ------------------------------------------------------------------ đánh giá
def _final_route(name: str, after_review: bool) -> dict[str, str]:
    p = RUNS_DIR / name / "review_final.json"
    return json.loads(p.read_text(encoding="utf-8")) if after_review and p.exists() else {}


def scores_for(name: str, after_review: bool = False) -> dict[str, dict]:
    gold = load_gold(GOLD_XLSX)
    res = load_run(name)
    fixed = _final_route(name, after_review)
    out = {}
    for pid, r in res.items():
        if pid not in gold:
            continue
        body = load_doc(DATA_DIR / f"{pid}.txt").body
        route = fixed.get(pid, r["route"])
        has = r.get("has_trajectory") if pid not in fixed else not route.lower().startswith(("bài", "không"))
        out[pid] = score_post(route, has, gold[pid]["route"], body, r.get("nodes"))
    return out


def evaluate(name: str, after_review: bool = False, corpus_dir=None, target_n: int | None = 10000) -> dict:
    gold = load_gold(GOLD_XLSX)
    res = load_run(name)
    sc = scores_for(name, after_review)
    summ = with_ci(list(sc.values()))
    groups = {}
    for pid, s in sc.items():
        r = res[pid]
        for g in (f"Tầng {gold[pid]['tang']}", f"Độ dài {length_tier(r.get('han', 0))}"):
            groups.setdefault(g, []).append(s)
    by_group = {g: with_ci(v, B=500) for g, v in sorted(groups.items())}
    flags = {}
    for r in res.values():
        for f in r.get("post_flags", []):
            flags[f] = flags.get(f, 0) + 1
        for n in r.get("nodes", []):
            for f in n.get("flags", []):
                flags[f] = flags.get(f, 0) + 1
    review_share = sum(1 for r in res.values() if r.get("needs_review")) / max(1, len(res))
    corpus = corpus_lengths(corpus_dir) if corpus_dir else None
    cost = cost_report(list(res.values()), corpus, target_n)
    out = {"ten": name, "sau_duyet": after_review, "chi_so": summ, "theo_nhom": by_group, "canh_bao": flags,
           "ty_le_bai_can_duyet": round(review_share, 4), "chi_phi": cost}
    (RUNS_DIR / name / ("danh_gia_sau_duyet.json" if after_review else "danh_gia.json")).write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    out["file_excel"] = str(_eval_excel(name, res, sc, out, gold, after_review))
    return out


def _eval_excel(name, res, sc, out, gold, after_review):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tong_hop"
    s, ci = out["chi_so"], out["chi_so"]["ci95"]
    rows = [["Chỉ số", "Giá trị", "KTC 95% thấp", "KTC 95% cao", "Ghi chú"]]
    labels = [("micro_f1", "F1 điểm (micro)", "bootstrap theo bài"), ("macro_f1", "F1 điểm (macro)", "bootstrap"),
              ("micro_precision", "Precision (micro)", "bootstrap"), ("micro_recall", "Recall (micro)", "bootstrap"),
              ("seq_sim", "Độ giống thứ tự (LCS)", "bootstrap"), ("khop_hoan_toan", "Tỉ lệ lộ trình khớp hoàn toàn", "Wilson"),
              ("ty_le_bia", "Tỉ lệ bịa (điểm không có trong bài)", "Wilson"), ("ty_le_sot", "Tỉ lệ sót", "Wilson")]
    for k, lab, note in labels:
        lo, hi = ci.get(k, ["", ""])
        rows.append([lab, round(s[k], 4), lo, hi, note])
    rows += [["Bài không lộ trình nhận đúng", f"{s['khong_lo_trinh_dung']}/{s['n_bai_khong_lo_trinh']}", *ci["khong_lo_trinh_dung"], "Wilson"],
             ["Số bài", s["n_bai"], "", "", ""], ["Tỉ lệ bài cần người duyệt", out["ty_le_bai_can_duyet"], "", "", ""],
             ["TP / FP / FN", f"{s['TP']} / {s['FP']} / {s['FN']}", "", "", ""]]
    _fill(ws, rows)
    ws2 = wb.create_sheet("Theo_nhom")
    _fill(ws2, [["Nhóm", "Số bài", "F1 micro", "KTC thấp", "KTC cao", "F1 macro", "Độ giống thứ tự", "Khớp hoàn toàn"]] +
          [[g, v["n_bai"], round(v["micro_f1"], 4), *v["ci95"]["micro_f1"], round(v["macro_f1"], 4),
            round(v["seq_sim"], 4), round(v["khop_hoan_toan"], 4)] for g, v in out["theo_nhom"].items()])
    ws3 = wb.create_sheet("Chi_tiet")
    fixed = _final_route(name, after_review)
    hdr = ["post_id", "Tầng", "Chữ Hán", "Lộ trình vàng", "Lộ trình AI", "Lộ trình sau duyệt", "P", "R", "F1", "Sim",
           "Khớp", "Cần duyệt", "Cảnh báo", "Số lần gọi", "Token vào", "Token ra", "Chi phí USD", "Lỗi"]
    rows = [hdr]
    for pid, r in res.items():
        x = sc.get(pid, {})
        fl = sorted(set(r.get("post_flags", []) + [f for n in r.get("nodes", []) for f in n.get("flags", [])]))
        rows.append([pid, gold.get(pid, {}).get("tang"), r.get("han"), gold.get(pid, {}).get("route"), r["route"],
                     fixed.get(pid, ""), round(x.get("precision", 0), 3), round(x.get("recall", 0), 3),
                     round(x.get("f1", float(x.get("correct", 0))), 3), round(x.get("seq_sim", float(x.get("correct", 0))), 3),
                     x.get("exact", x.get("correct")), r.get("needs_review"), ", ".join(fl), r.get("calls"),
                     r["usage"]["input_tokens"], r["usage"]["output_tokens"], round(r.get("cost_usd", 0), 6), r.get("error", "")])
    _fill(ws3, rows, wrap=True)
    ws4 = wb.create_sheet("Canh_bao")
    _fill(ws4, [["Cảnh báo", "Số lần"]] + sorted(out["canh_bao"].items(), key=lambda x: -x[1]))
    ws5 = wb.create_sheet("Chi_phi")
    flat = []
    for k, v in out["chi_phi"].items():
        if isinstance(v, dict):
            for k2, v2 in v.items():
                flat.append([f"{k}.{k2}", json.dumps(v2, ensure_ascii=False) if isinstance(v2, (dict, list)) else v2])
        else:
            flat.append([k, v])
    _fill(ws5, [["Mục", "Giá trị"]] + flat)
    path = RUNS_DIR / name / ("danh_gia_sau_duyet.xlsx" if after_review else "danh_gia.xlsx")
    wb.save(path)
    return path


def _fill(ws, rows, wrap=False):
    for r in rows:
        ws.append(list(r))
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="305496")
        c.alignment = Alignment(wrap_text=True, vertical="center")
    for col in ws.columns:
        w = max(len(str(c.value or "")) for c in col[:60])
        ws.column_dimensions[col[0].column_letter].width = min(55 if wrap else 45, max(9, w + 2))
    if wrap:
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "B2"


# ------------------------------------------------------------------ độ bền vững (chỉ tập dev)
def robustness(model: str, variants=("a", "b", "c"), repeats: int = 3, workers: int = 4, prefix: str = "rb",
               limit: int | None = None) -> dict:
    table, routes = [], {}
    for v in variants:
        for k in range(1, repeats + 1):
            name = f"{prefix}_{model}_{v}_r{k}"
            run(name, model, "dev", v, workers, limit, force=False)
            sc = scores_for(name)
            a = with_ci(list(sc.values()), B=300)
            table.append({"lan_chay": name, "prompt": v, "lan": k, "micro_f1": round(a["micro_f1"], 4),
                          "seq_sim": round(a["seq_sim"], 4), "khop_hoan_toan": round(a["khop_hoan_toan"], 4)})
            routes[(v, k)] = {p: r["route"] for p, r in load_run(name).items()}
    stab = {}
    for v in variants:
        rs = [routes[(v, k)] for k in range(1, repeats + 1)]
        common = set.intersection(*(set(r) for r in rs))
        stab[v] = round(sum(1 for p in common if len({r[p] for r in rs}) == 1) / max(1, len(common)), 4)
    f1s = [t["micro_f1"] for t in table]
    out = {"mo_hinh": model, "bang": table, "on_dinh_giua_cac_lan_chay": stab,
           "f1_min": min(f1s), "f1_trung_vi": statistics.median(f1s), "f1_max": max(f1s),
           "do_rong_dai": round(max(f1s) - min(f1s), 4)}
    (RUNS_DIR / f"{prefix}_{model}_tong_hop.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def compare(a: str, b: str) -> dict:
    sa, sb = scores_for(a), scores_for(b)
    ma, mb = with_ci(list(sa.values()), B=300), with_ci(list(sb.values()), B=300)
    return {"A": a, "B": b, "mcnemar_khop_hoan_toan": compare_exact(sa, sb),
            "micro_f1": {"A": round(ma["micro_f1"], 4), "B": round(mb["micro_f1"], 4)},
            "seq_sim": {"A": round(ma["seq_sim"], 4), "B": round(mb["seq_sim"], 4)}}


# ------------------------------------------------------------------ hàng đợi người duyệt
def review_export(name: str) -> str:
    res = load_run(name)
    gold = load_gold(GOLD_XLSX)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Hang_doi_duyet"
    rows = [["post_id", "Lộ trình AI", "Cảnh báo mức bài", "Các điểm bị đánh dấu (câu trích – trạng thái – cảnh báo)",
             "Tên có nhãn D/Q nhưng ngoài lộ trình", "Có thể sót lần quay lại (mã – ngữ cảnh)", "Tên chưa có nhãn", "LỘ TRÌNH ĐÚNG (người sửa ở cột này)", "Ghi chú / lý do"]]
    for pid, r in res.items():
        if not r.get("needs_review"):
            continue
        body = load_doc(DATA_DIR / f"{pid}.txt").body
        pts = []
        for n in r.get("nodes", []):
            if n.get("flags"):
                ctx = ""
                if n.get("pos") is not None:
                    ctx = " | ngữ cảnh: …" + strip_marks(body[max(0, n["pos"] - 30): n["pos"] + 40]).replace("\n", " ") + "…"
                pts.append(f"[{n['id']}] {n['name_zh']} → {n['name_vi']}: «{n['evidence']}» – {n['ev_status']} – "
                           f"{', '.join(n['flags'])}{ctx}")
        rows.append([pid, r["route"], ", ".join(r.get("post_flags", [])), "\n".join(pts),
                     ", ".join(r.get("dq_outside_route", [])),
                     "\n".join(f"[{x['id']}] ({'MẠNH' if x.get('muc') == 'manh' else 'gợi ý'}) …{x['ngu_canh']}…"
                               for x in r.get("suspected_returns", [])),
                     ", ".join(r.get("missing_labels", [])[:30]),
                     r["route"], ""])
    _fill(ws, rows, wrap=True)
    ws.column_dimensions["H"].width = 60
    path = RUNS_DIR / name / "hang_doi_duyet.xlsx"
    wb.save(path)
    return str(path)


def review_import(name: str, path=None) -> dict:
    path = path or RUNS_DIR / name / "hang_doi_duyet.xlsx"
    ws = openpyxl.load_workbook(path, read_only=True).active
    fixed = {}
    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if i and row[0]:
            fixed[str(row[0])] = str(row[7] or "").strip()
    (RUNS_DIR / name / "review_final.json").write_text(json.dumps(fixed, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"so_bai_da_duyet": len(fixed)}


# ------------------------------------------------------------------ PPI
def ppi_run(gold_run: str, corpus_run: str, kind: str = "so_diem", pair: tuple[str, str] | None = None) -> dict:
    gold = load_gold(GOLD_XLSX)
    g = load_run(gold_run)
    c = load_run(corpus_run)
    common = [p for p in g if p in gold and not g[p].get("error")]
    f_gold = [metric(g[p]["route"], g[p]["has_trajectory"], kind, pair) for p in common]
    y_gold = [metric(gold[p]["route"], True, kind, pair) for p in common]
    f_all = [metric(r["route"], r["has_trajectory"], kind, pair) for r in c.values() if not r.get("error")]
    out = ppi_mean(f_all, f_gold, y_gold)
    out["luu_y"] = ("Chỉ hợp lệ khi các bài vàng là mẫu ngẫu nhiên của cùng tổng thể với kho; "
                    "nếu không, ghi rõ giới hạn này trong báo cáo.")
    return out


# ------------------------------------------------------------------ chạy cả thư mục (API duy nhất POST /runs)
def _resolve_input(path_str: str):
    from pathlib import Path
    p = Path(path_str)
    if not p.is_absolute():
        p = C.ROOT / p
    if p.is_file():
        return p.parent, [p.stem]
    if p.is_dir():
        ids = sorted(f.stem for f in p.glob("*.txt"))
        if not ids:
            raise RuntimeError(f"Thư mục {p} không có file .txt nào")
        return p, ids
    raise RuntimeError(f"Không tìm thấy '{path_str}' (tính từ thư mục dự án {C.ROOT})")


def run_all(name: str, model: str, data_path: str, workers: int = 15, force: bool = False, on_progress=None) -> dict:
    """Chạy MỌI bài .txt trong thư mục chỉ định (hoặc một file .txt), không chia dev/test.
    Kết quả: outputs/runs/<name>/posts/<id>.json + manifest.json + ket_qua.xlsx."""
    if model not in MODELS:
        raise ValueError(f"Không có mô hình {model}")
    data_dir, ids = _resolve_input(data_path)
    variant, use_ner = "a", True
    with _guard:
        if model in _running_models:
            raise RuntimeError(f"Mô hình {model} đang được chạy ở một tác vụ khác, chờ xong rồi chạy tiếp.")
        _running_models.add(model)
    try:
        d = RUNS_DIR / name / "posts"
        d.mkdir(parents=True, exist_ok=True)
        man = _manifest(name, model, "all", variant, ids, use_ner)
        man.update(tap="thu_muc", thu_muc_du_lieu=str(data_dir))
        for k in ("split_seed", "sha256_test"):
            man.pop(k, None)
        (RUNS_DIR / name / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
        spec = MODELS[model]
        client = make_client(spec)

        def need(pid):
            p = post_path(name, pid)
            if force or not p.exists():
                return True
            try:
                return bool(json.loads(p.read_text(encoding="utf-8")).get("error"))
            except Exception:
                return True

        todo = [p for p in ids if need(p)]

        def work(pid):
            ts = datetime.now(timezone.utc)
            res = extract_post(client, load_doc(data_dir / f"{pid}.txt"), variant, use_ner)
            out = res.to_dict()
            out.update(model_name=spec.name, timestamp_utc=ts.isoformat(timespec="seconds"),
                       cost_usd=cost_usd(spec, res.usage, ts))
            post_path(name, pid).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
            return out

        done, errors = 0, 0
        with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
            for f in as_completed([ex.submit(work, p) for p in todo]):
                try:
                    r = f.result()
                except Exception as e:          # một bài lỗi không làm dừng cả lần chạy
                    done += 1
                    errors += 1
                    print(f"  [{name}] {done}/{len(todo)} LỖI {str(e)[:80]}")
                    continue
                done += 1
                errors += bool(r["error"])
                print(f"  [{name}] {done}/{len(todo)} {r['post_id']}: "
                      f"{('LỖI ' + r['error'][:70]) if r['error'] else r['route'][:80]}  (gọi {r['calls']})")
                if on_progress:
                    on_progress(done, len(todo), r)
        xlsx = write_results_xlsx(name, ids)
        res = load_run(name)
        return {"ten": name, "thu_muc": str(data_dir), "so_bai": len(ids), "da_chay_lan_nay": done, "loi": errors,
                "tong_chi_phi_usd": round(sum((res.get(p) or {}).get("cost_usd") or 0 for p in ids), 4),
                "file_ket_qua": str(xlsx.relative_to(C.OUTPUT_DIR))}
    finally:
        with _guard:
            _running_models.discard(model)


def write_results_xlsx(name: str, ids: list[str]):
    """Bảng kết quả từng bài; nếu bài có trong file Excel vàng thì thêm lộ trình Excel và F1 so với Excel."""
    res = load_run(name)
    gold = load_gold(GOLD_XLSX) if GOLD_XLSX.exists() else {}
    from app.services.evaluator import is_no_trajectory
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Kết quả"
    has_gold = any(p in gold for p in ids)
    head = ["Mã bài", "Có lộ trình", "Lộ trình", "Cảnh báo", "Lỗi", "Chi phí (USD)"]
    if has_gold:
        head += ["Lộ trình Excel", "F1 so với Excel", "Trùng hoàn toàn"]
    ws.append(head)
    scores = []
    for pid in ids:
        r = res.get(pid)
        if not r:
            ws.append([pid, "", "", "", "chưa chạy", ""])
            continue
        row = [pid, "Có" if r.get("has_trajectory") else "Không", r.get("route") or "",
               ", ".join(r.get("post_flags") or []), r.get("error") or "", round(r.get("cost_usd") or 0, 6)]
        if has_gold and pid in gold:
            g = gold[pid]["route"]
            s = score_post(r.get("route") or "", bool(r.get("has_trajectory")), g if not is_no_trajectory(g) else "")
            scores.append(s)
            f = s["f1"] if s["type"] == "trajectory" else float(s["correct"])
            ex = s.get("exact") if s["type"] == "trajectory" else s["correct"]
            row += [g, round(f, 4), "✓" if ex else ""]
        ws.append(row)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="305496")
    for col, w in zip("ABCDEFGHI", [12, 10, 70, 30, 30, 12, 70, 12, 10]):
        ws.column_dimensions[col].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "B2"
    if scores:
        from app.services.metrics import aggregate
        a = aggregate(scores)
        t = wb.create_sheet("F1 so với Excel", 0)
        t.append(["Chỉ số", "Giá trị"])
        for k, v in [("Số bài so được với Excel", len(scores)), ("Số bài có lộ trình (Excel)", a["n_bai_co_lo_trinh"]),
                     ("Micro P", a["micro_precision"]), ("Micro R", a["micro_recall"]), ("Micro F1", a["micro_f1"]),
                     ("Macro F1", a["macro_f1"]), ("Trùng hoàn toàn", a["so_bai_khop"]),
                     ("Bài không lộ trình đúng", f"{a['khong_lo_trinh_dung']}/{a['n_bai_khong_lo_trinh']}")]:
            t.append([k, round(v, 4) if isinstance(v, float) else v])
        t.column_dimensions["A"].width = 28
        for c in t[1]:
            c.font = Font(bold=True)
    p = RUNS_DIR / name / "ket_qua.xlsx"
    wb.save(p)
    return p
