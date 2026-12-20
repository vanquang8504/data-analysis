"""Bước 2.2 + 2.6 – Chia 230 bài vàng thành dev / test, phân tầng, hạt giống cố định, khoá bằng mã băm.

- Phân tầng theo cột "Tầng" trong file Excel (mặc định) hoặc theo độ dài (by="length").
- Tệp split.json ghi seed, xác suất được chọn của từng tầng và SHA-256 của tập test.
  Đã có split.json thì KHÔNG chia lại (trừ khi force=True) — tập test bị khoá.
"""
import hashlib
import json
import random
from collections import defaultdict
from datetime import datetime

from app.config import DATA_DIR, GOLD_XLSX, SPLIT_FILE
from app.services.gold import load_gold
from app.services.preprocess import load_doc


def length_tier(han: int) -> str:
    return "<2k" if han < 2000 else "2-7k" if han < 7000 else "7-20k" if han < 20000 else ">20k"


def test_hash(test_ids: list[str], gold: dict) -> str:
    s = "\n".join(f"{p}\t{gold[p]['route']}" for p in sorted(test_ids))
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def make_split(n_dev: int = 50, seed: int = 2026, by: str = "tang", force: bool = False) -> dict:
    if SPLIT_FILE.exists() and not force:
        raise RuntimeError(f"Đã có {SPLIT_FILE} (tập test đã khoá). Dùng force nếu thật sự muốn chia lại "
                           "— và phải ghi lý do vào báo cáo.")
    gold = load_gold(GOLD_XLSX)
    pids = [p for p in gold if (DATA_DIR / f"{p}.txt").exists()]
    docs = {p: load_doc(DATA_DIR / f"{p}.txt") for p in pids}
    stratum = {p: (str(gold[p]["tang"]) if by == "tang" else length_tier(docs[p].han)) for p in pids}
    groups = defaultdict(list)
    for p in pids:
        groups[stratum[p]].append(p)

    rnd = random.Random(seed)
    N = len(pids)
    alloc = {s: max(1, round(n_dev * len(ps) / N)) for s, ps in groups.items()}
    while sum(alloc.values()) > n_dev:                     # chỉnh cho đúng tổng
        alloc[max(alloc, key=lambda s: alloc[s])] -= 1
    while sum(alloc.values()) < n_dev:
        alloc[max(groups, key=lambda s: len(groups[s]) - alloc[s])] += 1
    dev = set()
    for s, ps in sorted(groups.items()):
        ps = sorted(ps)
        rnd.shuffle(ps)
        dev |= set(ps[: alloc[s]])

    test = sorted(set(pids) - dev)
    out = {
        "tao_luc": datetime.now().isoformat(timespec="seconds"), "seed": seed, "phan_tang_theo": by,
        "n_dev": len(dev), "n_test": len(test),
        "theo_tang": {s: {"tong": len(ps), "dev": sum(p in dev for p in ps), "test": sum(p not in dev for p in ps),
                          "xac_suat_vao_dev": round(sum(p in dev for p in ps) / len(ps), 4)}
                      for s, ps in sorted(groups.items())},
        "sha256_test": test_hash(test, gold),
        "dev": sorted(dev), "test": test,
    }
    SPLIT_FILE.parent.mkdir(parents=True, exist_ok=True)
    SPLIT_FILE.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def load_split() -> dict:
    if not SPLIT_FILE.exists():
        raise RuntimeError("Chưa chia dev/test. Chạy: python -m app.cli split")
    sp = json.loads(SPLIT_FILE.read_text(encoding="utf-8"))
    gold = load_gold(GOLD_XLSX)
    if test_hash(sp["test"], gold) != sp["sha256_test"]:
        raise RuntimeError("Tập test hoặc lộ trình vàng của nó đã bị sửa sau khi khoá (SHA-256 không khớp). "
                           "Nếu đây là sửa tập vàng có ghi lý do, hãy ghi lại vào biên bản và chia/khoá lại.")
    return sp


def ids_for(split: str) -> list[str]:
    if split == "all":
        gold = load_gold(GOLD_XLSX)
        return [p for p in gold if (DATA_DIR / f"{p}.txt").exists()]
    return load_split()[split]
