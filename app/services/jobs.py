"""Chạy cả bộ 230 bài ở nền (không chặn Swagger), theo dõi tiến độ bằng job_id."""
import threading
import traceback
import uuid
from datetime import datetime

from app.services.runner import list_posts, report_summary, run_model

JOBS: dict[str, dict] = {}
_lock = threading.Lock()


def _busy_models() -> set[str]:
    return {m for j in JOBS.values() if j["status"] in ("queued", "running") for m in j.get("models", [])}


def start_task(kind: str, models: list[str], fn, *args, **kw) -> str:
    """Chạy một tác vụ V2 ở nền. Không cho hai tác vụ dùng chung một mô hình chạy cùng lúc."""
    with _lock:
        clash = _busy_models() & set(models)
        if clash:
            raise RuntimeError(f"Mô hình {sorted(clash)} đang chạy ở tác vụ khác")
        job_id = uuid.uuid4().hex[:8]
        JOBS[job_id] = {"job_id": job_id, "kind": kind, "status": "running", "models": models,
                        "progress": {}, "started_at": datetime.now().isoformat(timespec="seconds"),
                        "finished_at": None, "error": "", "summary": [], "result": None, "report_file": None}

    def prog(done, total, _r):
        JOBS[job_id]["progress"] = {"da_xong": done, "tong": total}

    def _go():
        job = JOBS[job_id]
        try:
            if "on_progress" in fn.__code__.co_varnames:
                kw["on_progress"] = prog
            job["result"] = fn(*args, **kw)
            job["status"] = "done"
        except Exception as e:
            job["status"], job["error"] = "failed", f"{e}\n{traceback.format_exc()[-1500:]}"
        job["finished_at"] = datetime.now().isoformat(timespec="seconds")

    threading.Thread(target=_go, daemon=True).start()
    return job_id


def start_job(models: list[str], limit: int | None, workers: int, verify: bool, force: bool) -> str:
    with _lock:
        clash = _busy_models() & set(models)
        if clash:
            raise RuntimeError(f"Mô hình {sorted(clash)} đang chạy ở tác vụ khác")
    job_id = uuid.uuid4().hex[:8]
    with _lock:
        JOBS[job_id] = {"job_id": job_id, "status": "queued", "models": models,
                        "progress": {m: "0/?" for m in models}, "started_at": None,
                        "finished_at": None, "error": "", "summary": [], "report_file": None}
    threading.Thread(target=_run, args=(job_id, models, limit, workers, verify, force), daemon=True).start()
    return job_id


def _run(job_id, models, limit, workers, verify, force):
    job = JOBS[job_id]
    job["status"], job["started_at"] = "running", datetime.now().isoformat(timespec="seconds")

    def progress(model_key, done, total, _d):
        job["progress"][model_key] = f"{done}/{total}"

    try:
        posts = list_posts(limit)
        for m in models:
            run_model(m, posts, workers, verify, force, on_progress=progress)
            if job["progress"][m] == "0/?":
                job["progress"][m] = "đã có sẵn kết quả"
        path, summary = report_summary(models, posts)
        job["summary"], job["report_file"] = summary, path.name
        job["status"] = "done"
    except Exception as e:
        job["status"], job["error"] = "failed", f"{e}\n{traceback.format_exc()[-1500:]}"
    job["finished_at"] = datetime.now().isoformat(timespec="seconds")
