"""API duy nhất hiện trên Swagger: POST /runs (chạy mọi bài trong thư mục chỉ định)."""
from fastapi import APIRouter, HTTPException

from app.api.routes import _check_model, _task
from app.schemas import RunAllRequest

router = APIRouter()


@router.post("/runs", tags=["Chạy"], summary="Trích lộ trình cho mọi bài .txt trong thư mục chỉ định (chạy nền)")
def runs(req: RunAllRequest):
    """Chạy nền. Tiến độ hiện trong cửa sổ chạy uvicorn (`[tên] 12/230 <mã bài>: <lộ trình>`).
    Xong sẽ có `outputs/runs/<name>/ket_qua.xlsx` (lộ trình từng bài; nếu bài có trong file Excel vàng thì kèm F1).
    Chạy lại cùng `name` thì chỉ chạy tiếp các bài chưa có / bị lỗi (trừ khi force = true)."""
    _check_model(req.model)
    from app.services.pipeline import _resolve_input, run_all
    try:
        _, ids = _resolve_input(req.data_path)
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    job = _task("run", [req.model], run_all, req.name, req.model, req.data_path, req.workers, req.force)
    return {"job_id": job.get("id") or job.get("job_id"), "ten": req.name, "so_bai": len(ids),
            "trang_thai": job.get("status") or job.get("trang_thai"),
            "ket_qua": f"outputs/runs/{req.name}/ket_qua.xlsx (có khi chạy xong)"}
