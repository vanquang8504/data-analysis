"""Dòng lệnh.

=== QUY TRÌNH V2 (một lần gọi, ứng viên đánh dấu, kiểm tra hậu kỳ) ===
  python -m app.cli stage0                                   # Giai đoạn 0: gắn nhãn loại, kiểm kê dữ liệu
  python -m app.cli split --dev 50 --seed 2026               # chia & KHOÁ dev/test từ 230 bài vàng
  python -m app.cli candidates --post 11850698               # xem lưới ứng viên + văn bản đánh dấu của một bài
  python -m app.cli run2 --name dev_flash --model gemini-flash-paid --split dev
  python -m app.cli evaluate --name dev_flash                # chỉ số + KTC 95% + chi phí, xuất Excel
  python -m app.cli robustness --model gemini-flash-paid     # 3 prompt × 3 lần trên dev
  python -m app.cli run2 --name test_flash --model gemini-flash-paid --split test   # CHẠY MỘT LẦN
  python -m app.cli baseline --split test
  python -m app.cli compare --a test_flash --b baseline_gazetteer
  python -m app.cli review-export --name test_flash          # hàng đợi người duyệt (Excel)
  python -m app.cli review-import --name test_flash          # đọc lại sau khi duyệt
  python -m app.cli agreement --sheet-b PHIEU_nguoi_B        # α, F1, Sim giữa người A và người B
  python -m app.cli cost --name dev_flash --target 10000     # chi phí thật + ngoại suy cho 10.000 bài
  Chạy thử miễn phí toàn bộ quy trình: dùng --model fake

=== QUY TRÌNH CŨ (V1, giữ làm đối chứng "một LLM một lượt, không lưới") ===
  python -m app.cli estimate                           # ước tính token + chi phí, không gọi API
  python -m app.cli run --models deepseek --limit 5    # chạy thử 5 bài với DeepSeek
  python -m app.cli run                                # chạy cả 230 bài với mọi mô hình đã có key
  python -m app.cli report                             # tổng hợp lại từ kết quả đã lưu
"""
import argparse
import os

from dotenv import load_dotenv

from app import config as C
from app.config import DEFAULT_WORKERS, MODELS
from app.services.runner import build_report, estimate, list_posts, run_model


def _models(arg: str | None, need_key: bool) -> list[str]:
    keys = [k.strip() for k in arg.split(",")] if arg else list(MODELS)
    bad = [k for k in keys if k not in MODELS]
    if bad:
        raise SystemExit(f"Không có mô hình: {bad}. Chọn trong: {', '.join(MODELS)}")
    if need_key and not arg:
        skipped = [k for k in keys if MODELS[k].provider != "fake" and not os.getenv(MODELS[k].api_key_env)]
        if skipped:
            print("Bỏ qua (chưa có API key):", ", ".join(MODELS[k].name for k in skipped))
        keys = [k for k in keys if k not in skipped]
    return keys


def _v2(a) -> bool:
    import json as _j
    from pathlib import Path as _P
    show = lambda x: print(_j.dumps(x, ensure_ascii=False, indent=1, default=str))
    if a.cmd == "stage0":
        from app.services.stage0 import run_stage0
        f = run_stage0(_P(a.src) if a.src else C.DATA_DIR, update_stoplist=a.update_stoplist)
        print((C.STAGE0_DIR / "so_do_luong.md").read_text(encoding="utf-8"))
        print(f"Kết quả ở: {C.STAGE0_DIR}")
    elif a.cmd == "split":
        from app.services.split import make_split
        sp = make_split(a.dev, a.seed, a.by, a.force)
        show({k: v for k, v in sp.items() if k not in ("dev", "test")})
    elif a.cmd == "candidates":
        from app.services.candidates import candidate_list_text, find_candidates, mark_text
        from app.services.preprocess import load_doc
        doc = load_doc(C.DATA_DIR / f"{a.post}.txt")
        ms = find_candidates(doc.body)
        print(doc.header_text())
        print(f"\n{len(ms)} lần nhắc, {len({m.name for m in ms})} tên:\n" + candidate_list_text(ms))
        print("\n--- văn bản đánh dấu (1500 ký tự đầu) ---\n" + mark_text(doc.body, ms)[:1500])
    elif a.cmd == "run2":
        from app.services.pipeline import run
        show(run(a.name, a.model, a.split, a.variant, a.workers, a.limit, a.force, not a.no_ner, a.allow_new_test_config))
    elif a.cmd == "evaluate":
        from app.services.pipeline import evaluate
        r = evaluate(a.name, a.after_review, _P(a.corpus) if a.corpus else None, a.target)
        s = r["chi_so"]
        print(f"F1 micro {s['micro_f1']:.4f} {s['ci95']['micro_f1']} | F1 macro {s['macro_f1']:.4f} | "
              f"Sim {s['seq_sim']:.4f} | khớp hoàn toàn {s['khop_hoan_toan']:.3f} | bịa {s['ty_le_bia']:.4f} | "
              f"sót {s['ty_le_sot']:.4f} | cần duyệt {r['ty_le_bai_can_duyet']:.1%}")
        show(r["chi_phi"])
        print("Excel:", r["file_excel"])
    elif a.cmd == "baseline":
        from app.services.pipeline import baseline_gazetteer
        show(baseline_gazetteer(a.name, a.split))
    elif a.cmd == "robustness":
        from app.services.pipeline import robustness
        show(robustness(a.model, a.variants.split(","), a.repeats, a.workers, limit=a.limit))
    elif a.cmd == "compare":
        from app.services.pipeline import compare
        show(compare(a.a, a.b))
    elif a.cmd == "review-export":
        from app.services.pipeline import review_export
        print(review_export(a.name))
    elif a.cmd == "review-import":
        from app.services.pipeline import review_import
        show(review_import(a.name, a.file))
    elif a.cmd == "agreement":
        from app.services.agreement import agreement
        r = agreement(a.sheet_b, a.file_b)
        show({k: v for k, v in r.items() if k != "cac_bai_lech_can_phan_xu"})
        print(f"{len(r['cac_bai_lech_can_phan_xu'])} bài lệch cần phân xử")
    elif a.cmd == "cost":
        from app.services.costing import corpus_lengths, cost_report
        from app.services.pipeline import load_run
        show(cost_report(list(load_run(a.name).values()), corpus_lengths(_P(a.corpus)) if a.corpus else None,
                         a.target, a.usd_vnd))
    elif a.cmd == "ppi":
        from app.services.pipeline import ppi_run
        show(ppi_run(a.gold_run, a.corpus_run, a.kind, tuple(a.pair.split(">")) if a.pair else None))
    elif a.cmd == "runs":
        from app.services.pipeline import list_runs
        show(list_runs())
    else:
        return False
    return True


def main():
    load_dotenv()
    ap = argparse.ArgumentParser(description="Thử nghiệm trích lộ trình du ký với nhiều LLM")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("stage0", help="Giai đoạn 0")
    p.add_argument("--src", help="thư mục .txt (mặc định data/data-test)")
    p.add_argument("--update-stoplist", action="store_true", help="ghi thêm từ NER chung chung vào data/ner_stoplist.json")
    p = sub.add_parser("split", help="chia & khoá dev/test")
    p.add_argument("--dev", type=int, default=50)
    p.add_argument("--seed", type=int, default=2026)
    p.add_argument("--by", choices=["tang", "length"], default="tang")
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("candidates")
    p.add_argument("--post", required=True)
    p = sub.add_parser("run2", help="chạy quy trình V2")
    p.add_argument("--name", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--split", choices=["dev", "test", "all"], default="dev")
    p.add_argument("--variant", choices=["a", "b", "c"], default="a")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--limit", type=int)
    p.add_argument("--force", action="store_true")
    p.add_argument("--no-ner", action="store_true")
    p.add_argument("--allow-new-test-config", action="store_true")
    p = sub.add_parser("evaluate")
    p.add_argument("--name", required=True)
    p.add_argument("--after-review", action="store_true")
    p.add_argument("--corpus", help="thư mục kho lớn để ngoại suy chi phí")
    p.add_argument("--target", type=int, default=10000)
    p = sub.add_parser("baseline")
    p.add_argument("--name", default="baseline_gazetteer")
    p.add_argument("--split", choices=["dev", "test", "all"], default="test")
    p = sub.add_parser("robustness")
    p.add_argument("--model", required=True)
    p.add_argument("--variants", default="a,b,c")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--limit", type=int)
    p = sub.add_parser("compare")
    p.add_argument("--a", required=True)
    p.add_argument("--b", required=True)
    for n in ("review-export", "review-import"):
        p = sub.add_parser(n)
        p.add_argument("--name", required=True)
        if n == "review-import":
            p.add_argument("--file")
    p = sub.add_parser("agreement")
    p.add_argument("--sheet-b", default="PHIEU_nguoi_B")
    p.add_argument("--file-b")
    p = sub.add_parser("cost")
    p.add_argument("--name", required=True)
    p.add_argument("--corpus")
    p.add_argument("--target", type=int, default=10000)
    p.add_argument("--usd-vnd", type=float, default=27000)
    p = sub.add_parser("ppi")
    p.add_argument("--gold-run", required=True)
    p.add_argument("--corpus-run", required=True)
    p.add_argument("--kind", choices=["so_diem", "cap"], default="so_diem")
    p.add_argument("--pair", help='ví dụ "Đà Nẵng>Hội An (Quảng Nam)"')
    sub.add_parser("runs")
    for name in ("estimate", "run", "report"):
        p = sub.add_parser(name)
        p.add_argument("--models", help=f"danh sách cách nhau dấu phẩy: {','.join(MODELS)}")
        p.add_argument("--limit", type=int, help="chỉ lấy N bài đầu tiên")
        p.add_argument("--verify", action="store_true", help="thêm lượt tự kiểm tra (gấp khoảng 2 lần token)")
        if name == "run":
            p.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
            p.add_argument("--force", action="store_true", help="chạy lại cả bài đã có kết quả")
    a = ap.parse_args()
    if _v2(a):
        return

    posts = list_posts(a.limit)
    if a.cmd == "estimate":
        print(f"Ước tính cho {len(posts)} bài (đếm token xấp xỉ theo tỉ lệ chữ Hán; số thật xem sau khi chạy):\n")
        for r in estimate(_models(a.models, False), a.limit, a.verify):
            print(f"{r['model']:18s} vào {r['input_tokens']:>10,}  ra {r['output_tokens']:>8,}  "
                  f"tổng {r['total_tokens']:>10,}  ≈ ${r['cost_usd']:.3f}")
        return

    if a.cmd == "report":
        from app.config import OUTPUT_DIR
        keys = _models(a.models, False) if a.models else \
            [k for k in MODELS if (OUTPUT_DIR / "raw" / k).exists()]
        build_report(keys, posts)
        return

    keys = _models(a.models, need_key=True)
    if a.cmd == "run":
        for k in keys:
            run_model(k, posts, a.workers, a.verify, a.force)
    build_report(keys, posts)


if __name__ == "__main__":
    main()
