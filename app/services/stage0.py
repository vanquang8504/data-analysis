"""Giai đoạn 0 – Chuẩn bị dữ liệu.

Mọi bài bị loại đều được GẮN NHÃN và CHÉP vào thư mục riêng (không xoá), có log lý do:
  [KHONG_CO_CHU]      sau khi làm sạch không còn chữ Hán nào;
  [KHONG_CO_DIA_DIEM] lưới ứng viên không tìm thấy địa danh nào.
Không loại bài theo độ dài hay ngôn ngữ. Không lọc trùng: khâu thu thập dữ liệu đã lọc trùng,
nên trong kho không có bài trùng.
"""
import csv
import hashlib
import json
import random
import re
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path

from app.config import DATA_DIR, ROOT, STAGE0_DIR
from app.services.candidates import NER_STOP_FILE, find_candidates, reset_cache
from app.services.preprocess import META_KEYS, PostDoc, prepare

LABELS = ("KHONG_CO_CHU", "KHONG_CO_DIA_DIEM")


def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _ns(s: str) -> str:
    return re.sub(r"\s+", "", s)


def _inventory_row(doc: PostDoc, raw_path: Path, n_cand: int, n_names: int, ner: int) -> dict:
    return {
        "post_id": doc.post_id, "tac_gia_id": doc.author_id, "tieu_de": doc.title, "ngay_dang": doc.date,
        **{k: doc.meta.get(k, "") for k in META_KEYS},
        "ky_tu_goc": doc.raw_chars, "ky_tu_sau_lam_sach": doc.clean_chars,
        "ky_tu_bi_bo": doc.raw_chars - doc.clean_chars, "chu_han": doc.han,
        "so_lan_nhac_dia_danh": n_cand, "so_ten_dia_danh": n_names, "tu_ner": ner,
        "sha256_goc": sha256_file(raw_path),
    }


def run_stage0(src: Path = DATA_DIR, out: Path = STAGE0_DIR, seed: int = 2026,
               update_stoplist: bool = False, use_ner: bool = True) -> dict:
    files = sorted(src.glob("*.txt"))
    if out.exists():
        shutil.rmtree(out)
    for d in ("clean", *[f"bi_loai/{l}" for l in LABELS], "kiem_tra"):
        (out / d).mkdir(parents=True, exist_ok=True)

    docs, inv, log = {}, {}, []
    ner_df = Counter()
    now = datetime.now().isoformat(timespec="seconds")

    def mark(pid, label, reason):
        log.append({"post_id": pid, "buoc": label, "nhan": f"[{label}]", "ly_do": reason, "thoi_diem": now})

    # ---- 0.1 + 0.2 + 0.3
    for f in files:
        doc = prepare(f.read_text(encoding="utf-8", errors="replace"), f.stem)
        doc.post_id = f.stem
        docs[doc.post_id] = (doc, f)
    for pid, (doc, f) in docs.items():
        if doc.han == 0:
            inv[pid] = _inventory_row(doc, f, 0, 0, 0)
            mark(pid, "KHONG_CO_CHU", "sau khi làm sạch không còn chữ Hán")
    alive = [pid for pid in docs if pid not in {r["post_id"] for r in log}]

    # ---- 0.4 không có địa danh
    for pid in alive:
        doc, f = docs[pid]
        ms = find_candidates(doc.body, use_ner=use_ner)
        ner_words = {m.name for m in ms if m.source == "ner"}
        ner_df.update(ner_words)
        inv[pid] = _inventory_row(doc, f, len(ms), len({m.name for m in ms}), len(ner_words))
        if not ms:
            mark(pid, "KHONG_CO_DIA_DIEM", "lưới ứng viên không tìm thấy địa danh nào")
    for pid in docs:
        if pid not in inv:
            doc, f = docs[pid]
            inv[pid] = _inventory_row(doc, f, 0, 0, 0)

    # ---- ghi tệp
    labelled = {r["post_id"]: r["buoc"] for r in log}
    for pid, (doc, f) in docs.items():
        if pid in labelled:
            shutil.copy(f, out / "bi_loai" / labelled[pid] / f.name)
        else:
            (out / "clean" / f"{pid}.txt").write_text(doc.header_text() + "\n正文：\n" + doc.body, encoding="utf-8")
    _csv(out / "log_loc_du_lieu.csv", log, ["post_id", "buoc", "nhan", "ly_do", "thoi_diem"])
    rows = list(inv.values())
    for r in rows:
        r["nhan_loai"] = f"[{labelled[r['post_id']]}]" if r["post_id"] in labelled else ""
    _csv(out / "kiem_ke_du_lieu.csv", rows, list(rows[0].keys()) if rows else [])
    _csv(out / "raw_manifest.csv", [{"tep": f.name, "sha256": inv[pid]["sha256_goc"]} for pid, (_, f) in docs.items()],
         ["tep", "sha256"])

    # ---- mẫu cho người kiểm tra (Bước 0.2, 0.4)
    rnd = random.Random(seed)
    kept = [pid for pid in docs if pid not in labelled]
    s_clean = rnd.sample(kept, min(30, len(kept)))
    _csv(out / "kiem_tra" / "mau_lam_sach_30_bai.csv",
         [{"post_id": p, "tep_goc": str(docs[p][1]), "tep_sach": str(out / "clean" / f"{p}.txt"),
           "ky_tu_bi_bo": inv[p]["ky_tu_bi_bo"], "co_cat_nham_noi_dung_khong (người điền)": ""} for p in s_clean],
         ["post_id", "tep_goc", "tep_sach", "ky_tu_bi_bo", "co_cat_nham_noi_dung_khong (người điền)"])
    nodia = [r["post_id"] for r in log if r["buoc"] == "KHONG_CO_DIA_DIEM"]
    k = min(len(nodia), max(20, -(-len(nodia) // 10)))
    _csv(out / "kiem_tra" / "mau_khong_co_dia_diem.csv",
         [{"post_id": p, "tep": str(docs[p][1]), "co_dia_danh_khong (người điền)": ""} for p in rnd.sample(nodia, k)],
         ["post_id", "tep", "co_dia_danh_khong (người điền)"])

    # ---- danh sách loại trừ NER tự sinh: từ ner xuất hiện ở >= 15% số bài
    auto_stop = sorted(w for w, n in ner_df.items() if len(alive) >= 50 and n / len(alive) >= 0.15)
    if update_stoplist and auto_stop:
        old = set(json.loads(NER_STOP_FILE.read_text(encoding="utf-8"))) if NER_STOP_FILE.exists() else set()
        NER_STOP_FILE.write_text(json.dumps(sorted(old | set(auto_stop)), ensure_ascii=False, indent=0), encoding="utf-8")
        reset_cache()

    flow = {
        "thu_muc_nguon": str(src), "thoi_diem": now, "tong_so_bai": len(files),
        "KHONG_CO_CHU": sum(1 for r in log if r["buoc"] == "KHONG_CO_CHU"),
        "KHONG_CO_DIA_DIEM": len(nodia),
        "so_bai_dua_vao_quy_trinh": len(kept),
        "ner_tu_dong_loai_tru": auto_stop,
        "thong_ke": _stats([inv[p] for p in kept]),
    }
    (out / "so_do_luong.json").write_text(json.dumps(flow, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "so_do_luong.md").write_text(_flow_md(flow), encoding="utf-8")
    return flow


def _stats(rows: list[dict]) -> dict:
    if not rows:
        return {}
    import statistics as st
    han = sorted(r["chu_han"] for r in rows)
    q = lambda p: han[min(len(han) - 1, int(p * len(han)))]
    tiers = Counter("<2k" if h < 2000 else "2-7k" if h < 7000 else "7-20k" if h < 20000 else ">20k" for h in han)
    return {"chu_han_trung_binh": round(st.mean(han)), "trung_vi": q(0.5), "p10": q(0.1), "p90": q(0.9),
            "lon_nhat": han[-1], "nho_nhat": han[0], "theo_tang_do_dai": dict(tiers),
            "so_lan_nhac_dia_danh_tb": round(st.mean(r["so_lan_nhac_dia_danh"] for r in rows), 1),
            "so_ten_dia_danh_tb": round(st.mean(r["so_ten_dia_danh"] for r in rows), 1),
            "ty_le_co_xuat_phat": round(sum(1 for r in rows if r.get("出发时间")) / len(rows), 3)}


def _flow_md(f: dict) -> str:
    n0 = f["tong_so_bai"]
    n1 = n0 - f["KHONG_CO_CHU"]
    return (f"# Sơ đồ luồng dữ liệu (Giai đoạn 0)\n\n"
            f"Tổng số bài: **{n0}**\n"
            f"  → loại [KHONG_CO_CHU]: {f['KHONG_CO_CHU']}  → còn {n1}\n"
            f"  → loại [KHONG_CO_DIA_DIEM]: {f['KHONG_CO_DIA_DIEM']}  → còn **{f['so_bai_dua_vao_quy_trinh']}** bài đưa vào quy trình\n\n"
            f"Thống kê bài được giữ: `{json.dumps(f['thong_ke'], ensure_ascii=False)}`\n")


def _csv(path: Path, rows: list[dict], fields: list[str]):
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
