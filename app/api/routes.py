"""Các endpoint HTTP. Mở http://127.0.0.1:8000/docs để dùng qua Swagger."""
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.config import MODELS, OUTPUT_DIR, GOLD_XLSX
from app.schemas import (EstimateRow, ExtractResult, JobRequest, JobStatus, ModelInfo, TextRequest)
from app.services import jobs
from app.services.evaluator import score
from app.services.gold import load_gold
from app.services.preprocess import clean_text
from app.services.runner import estimate, extract_text, list_posts, report_summary

router = APIRouter()
_GOLD: dict | None = None


def _gold() -> dict:
    global _GOLD
    if _GOLD is None:
        _GOLD = load_gold(GOLD_XLSX) if GOLD_XLSX.exists() else {}
    return _GOLD


def _check_model(key: str):
    if key not in MODELS:
        raise HTTPException(400, f"Không có mô hình '{key}'. Chọn trong: {', '.join(MODELS)}")
    if MODELS[key].provider != "fake" and not os.getenv(MODELS[key].api_key_env):
        raise HTTPException(400, f"Chưa có {MODELS[key].api_key_env} trong file .env")


def _to_result(d: dict) -> ExtractResult:
    u = d["usage"]
    g = _gold().get(d["post_id"], {}).get("route")
    s = score(d["route"], d["has_trajectory"], g) if g else {}
    return ExtractResult(
        post_id=d["post_id"], model=d["model_name"], route=d["route"], has_trajectory=d["has_trajectory"],
        nodes=d["nodes"], usage={**u, "total_tokens": u["input_tokens"] + u["output_tokens"]},
        cost_usd=round(d["cost_usd"], 6), calls=d["calls"], latency_s=round(d["latency_s"], 2),
        error=d["error"], gold_route=g,
        f1=s.get("f1", float(s["correct"]) if "correct" in s else None),
        seq_sim=s.get("seq_sim", float(s["correct"]) if "correct" in s else None),
    )


# ------------------------------------------------------------------ thông tin
@router.get("/models", response_model=list[ModelInfo], tags=["1. Thông tin"],
            summary="Danh sách mô hình và đã có API key chưa")
def list_models():
    return [ModelInfo(key=k, name=s.name, model_id=s.model_id,
                      has_api_key=s.provider == "fake" or bool(os.getenv(s.api_key_env or "_")),
                      price_in_per_1m=s.price_in, price_out_per_1m=s.price_out, note=s.note)
            for k, s in MODELS.items()]


@router.get("/estimate", response_model=list[EstimateRow], tags=["1. Thông tin"],
            summary="Ước tính token và chi phí cho bộ 230 bài (không gọi API)")
def estimate_cost(models: str = "gpt,claude,gemini,deepseek,qwen,gemma,kimi",
                  limit: int | None = None, verify: bool = False):
    keys = [m.strip() for m in models.split(",") if m.strip() in MODELS]
    return estimate(keys, limit, verify)


# ------------------------------------------------------------------ trích từng bài
@router.post("/extract/text", response_model=ExtractResult, tags=["2. Trích lộ trình"],
             summary="Dán nội dung một bài, trả về lộ trình + số token")
def extract_from_text(req: TextRequest):
    _check_model(req.model)
    return _to_result(extract_text(req.model, req.post_id, clean_text(req.text), req.verify))


@router.post("/extract/files", response_model=list[ExtractResult], tags=["2. Trích lộ trình"],
             summary="Tải lên MỘT HOẶC NHIỀU file .txt, mỗi file trích riêng (chạy song song)")
async def extract_from_files(files: list[UploadFile] = File(..., description="Chọn nhiều file .txt cùng lúc"),
                             model: str = Form("deepseek"), verify: bool = Form(False),
                             workers: int = Form(4)):
    _check_model(model)
    items = []
    for f in files:
        raw = (await f.read()).decode("utf-8", errors="replace")
        pid = os.path.splitext(os.path.basename(f.filename or "file"))[0]
        items.append((pid, clean_text(raw)))
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        results = list(ex.map(lambda it: extract_text(model, it[0], it[1], verify), items))
    return [_to_result(d) for d in results]


@router.post("/extract/post/{post_id}", response_model=ExtractResult, tags=["2. Trích lộ trình"],
             summary="Trích một bài có sẵn trong data/data-test theo post_id, kèm so sánh với Excel")
def extract_from_dataset(post_id: str, model: str = "deepseek", verify: bool = False):
    _check_model(model)
    path = dict(list_posts()).get(post_id)
    if not path:
        raise HTTPException(404, f"Không có bài {post_id} trong data/data-test")
    from app.services.preprocess import load_post
    return _to_result(extract_text(model, post_id, load_post(path), verify))


# ------------------------------------------------------------------ chạy cả bộ
@router.post("/jobs", response_model=JobStatus, tags=["3. Chạy cả bộ 230 bài"],
             summary="Bắt đầu chạy nền nhiều mô hình trên cả bộ dữ liệu")
def create_job(req: JobRequest):
    for m in req.models:
        _check_model(m)
    try:
        job_id = jobs.start_job(req.models, req.limit, req.workers, req.verify, req.force)
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    return jobs.JOBS[job_id]


@router.get("/jobs/{job_id}", response_model=JobStatus, tags=["3. Chạy cả bộ 230 bài"],
            summary="Xem tiến độ; khi xong có bảng tổng hợp token, chi phí, F1")
def get_job(job_id: str):
    if job_id not in jobs.JOBS:
        raise HTTPException(404, "Không có job này")
    return jobs.JOBS[job_id]


@router.get("/report", tags=["3. Chạy cả bộ 230 bài"],
            summary="Tổng hợp lại từ kết quả đã lưu (không gọi API)")
def get_report(models: str | None = None, limit: int | None = None):
    keys = [m.strip() for m in models.split(",")] if models else \
        [k for k in MODELS if (OUTPUT_DIR / "raw" / k).exists()]
    if not keys:
        raise HTTPException(404, "Chưa có kết quả nào trong outputs/raw")
    path, summary = report_summary(keys, list_posts(limit))
    return {"report_file": path.name, "summary": summary}


@router.get("/report/download/{file_name}", tags=["3. Chạy cả bộ 230 bài"],
            summary="Tải file Excel kết quả")
def download_report(file_name: str):
    path = (OUTPUT_DIR / file_name).resolve()
    if path.parent != OUTPUT_DIR.resolve() or not path.exists() or path.suffix != ".xlsx":
        raise HTTPException(404, "Không có file này")
    return FileResponse(path, filename=file_name)



# ======================================================================= QUY TRÌNH V2
from app.config import DATA_DIR, RUNS_DIR, STAGE0_DIR  # noqa: E402
from app.schemas import RobustnessRequest, RunRequest, SplitRequest, TextRequestV2  # noqa: E402

V2 = "V2 – Quy trình mới (1 lần gọi + kiểm tra hậu kỳ)"


def _v2_result(model: str, doc, variant: str) -> dict:
    from datetime import datetime, timezone
    from app.clients.factory import make_client
    from app.services.cost import cost_usd
    from app.services.extract_v2 import extract_post
    spec = MODELS[model]
    res = extract_post(make_client(spec), doc, variant)
    d = res.to_dict()
    d["cost_usd"] = round(cost_usd(spec, res.usage, datetime.now(timezone.utc)), 6)
    g = _gold().get(doc.post_id, {}).get("route")
    if g:
        from app.services.metrics import score_post
        d["gold_route"], d["diem"] = g, score_post(res.route, res.has_trajectory, g, doc.body, res.nodes)
    return d


@router.post("/v2/extract/text", tags=[V2], summary="Dán một bài, trích lộ trình theo quy trình V2")
def v2_extract_text(req: TextRequestV2):
    _check_model(req.model)
    from app.services.preprocess import prepare
    return _v2_result(req.model, prepare(req.text, req.post_id), req.variant)


@router.post("/v2/extract/post/{post_id}", tags=[V2], summary="Trích một bài có sẵn trong data/data-test (kèm điểm so với tập vàng)")
def v2_extract_post(post_id: str, model: str = "fake", variant: str = "a"):
    _check_model(model)
    from app.services.preprocess import load_doc
    p = DATA_DIR / f"{post_id}.txt"
    if not p.exists():
        raise HTTPException(404, f"Không có bài {post_id}")
    return _v2_result(model, load_doc(p), variant)


@router.get("/v2/candidates/{post_id}", tags=[V2], summary="Xem lưới ứng viên và văn bản đã đánh dấu ⟦Cn⟧ của một bài")
def v2_candidates(post_id: str, preview_chars: int = 3000):
    from app.services.candidates import candidate_list_text, find_candidates, mark_text
    from app.services.preprocess import load_doc
    p = DATA_DIR / f"{post_id}.txt"
    if not p.exists():
        raise HTTPException(404, f"Không có bài {post_id}")
    doc = load_doc(p)
    ms = find_candidates(doc.body)
    return {"post_id": post_id, "header": doc.header_text(), "chu_han": doc.han, "so_lan_nhac": len(ms),
            "danh_sach": candidate_list_text(ms).split("\n"), "van_ban_danh_dau": mark_text(doc.body, ms)[:preview_chars]}


def _task(kind, models, fn, *a, **kw):
    try:
        jid = jobs.start_task(kind, models, fn, *a, **kw)
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    return jobs.JOBS[jid]


@router.post("/v2/stage0", tags=[V2], summary="Giai đoạn 0: gắn nhãn loại bài, kiểm kê dữ liệu (chạy nền)")
def v2_stage0(update_stoplist: bool = False):
    from app.services.stage0 import run_stage0
    return _task("stage0", [], run_stage0, update_stoplist=update_stoplist)


@router.post("/v2/split", tags=[V2], summary="Chia & khoá dev/test từ 230 bài vàng")
def v2_split(req: SplitRequest):
    from app.services.split import make_split
    try:
        sp = make_split(req.n_dev, req.seed, req.by, req.force)
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    return {k: v for k, v in sp.items() if k not in ("dev", "test")} | {"dev": sp["dev"]}


@router.post("/v2/runs", tags=[V2], summary="Chạy quy trình V2 trên dev / test / all (chạy nền, theo dõi bằng /v2/jobs)")
def v2_run(req: RunRequest):
    _check_model(req.model)
    from app.services.pipeline import run
    return _task("run", [req.model], run, req.name, req.model, req.split, req.variant, req.workers, req.limit,
                 req.force, req.use_ner, req.allow_new_test_config)


@router.post("/v2/robustness", tags=[V2], summary="Kiểm định độ bền vững trên dev: 3 prompt × N lần (chạy nền)")
def v2_robust(req: RobustnessRequest):
    _check_model(req.model)
    from app.services.pipeline import robustness
    return _task("robustness", [req.model], robustness, req.model, req.variants, req.repeats, req.workers, limit=req.limit)


@router.get("/v2/jobs/{job_id}", tags=[V2], summary="Tiến độ / kết quả tác vụ nền")
def v2_job(job_id: str):
    if job_id not in jobs.JOBS:
        raise HTTPException(404, "Không có tác vụ này")
    return jobs.JOBS[job_id]


@router.get("/v2/runs", tags=[V2], summary="Danh sách các lần chạy")
def v2_runs():
    from app.services.pipeline import list_runs
    return list_runs()


@router.get("/v2/runs/{name}/evaluate", tags=[V2], summary="Đánh giá một lần chạy: chỉ số + KTC 95% + chi phí + Excel")
def v2_evaluate(name: str, after_review: bool = False, target_n: int = 10000):
    from app.services.pipeline import evaluate
    try:
        r = evaluate(name, after_review, None, target_n)
    except RuntimeError as e:
        raise HTTPException(404, str(e))
    r["file_excel"] = str(Path(r["file_excel"]).relative_to(OUTPUT_DIR))
    return r


@router.post("/v2/baseline", tags=[V2], summary="Tạo kết quả đối chứng 'chỉ dùng gazetteer'")
def v2_baseline(name: str = "baseline_gazetteer", split: str = "test"):
    from app.services.pipeline import baseline_gazetteer
    return baseline_gazetteer(name, split)


@router.get("/v2/compare", tags=[V2], summary="So hai lần chạy (McNemar + F1)")
def v2_compare(a: str, b: str):
    from app.services.pipeline import compare
    return compare(a, b)


@router.get("/v2/agreement", tags=[V2], summary="Đồng thuận người A – người B (α, F1, Sim, KTC 95%)")
def v2_agreement(sheet_b: str = "PHIEU_nguoi_B"):
    from app.services.agreement import agreement
    try:
        return agreement(sheet_b)
    except RuntimeError as e:
        raise HTTPException(400, str(e))


@router.post("/v2/runs/{name}/review/export", tags=[V2], summary="Xuất hàng đợi người duyệt ra Excel")
def v2_review_export(name: str):
    from app.services.pipeline import review_export
    return {"file": str(Path(review_export(name)).relative_to(OUTPUT_DIR))}


@router.post("/v2/runs/{name}/review/import", tags=[V2], summary="Đọc lại file duyệt (cột LỘ TRÌNH ĐÚNG)")
def v2_review_import(name: str, file: UploadFile | None = File(None)):
    from app.services.pipeline import review_import
    path = None
    if file is not None:
        path = RUNS_DIR / name / "hang_doi_duyet_da_duyet.xlsx"
        path.write_bytes(file.file.read())
    return review_import(name, path)


@router.get("/v2/runs/{name}/cost", tags=[V2], summary="Chi phí thật + ngoại suy cho N bài")
def v2_cost(name: str, target_n: int = 10000, usd_vnd: float = 27000):
    from app.services.costing import cost_report
    from app.services.pipeline import load_run
    return cost_report(list(load_run(name).values()), None, target_n, usd_vnd)


@router.get("/v2/files/{path:path}", tags=[V2], summary="Tải tệp kết quả (Excel, CSV, JSON) trong thư mục outputs")
def v2_file(path: str):
    p = (OUTPUT_DIR / path).resolve()
    if OUTPUT_DIR.resolve() not in p.parents or not p.is_file() or p.suffix not in (".xlsx", ".csv", ".json", ".md"):
        raise HTTPException(404, "Không có tệp này")
    return FileResponse(p, filename=p.name)
