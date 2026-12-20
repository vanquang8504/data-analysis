"""Ứng dụng FastAPI.

Chạy:   uvicorn app.main:app --reload
Mở:     http://127.0.0.1:8000/docs   (Swagger)
"""
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import RedirectResponse

load_dotenv()

from app.api.routes import router  # noqa: E402  (đọc .env trước khi nạp cấu hình)
from app.api.runs import router as runs_router  # noqa: E402

app = FastAPI(
    title="Trích lộ trình du ký Mafengwo bằng LLM",
    description=(
        "**POST /runs**: chạy mọi bài .txt trong thư mục chỉ định (mặc định data/data-test).\n\n"
        "Quy trình: làm sạch nội dung → gán địa danh ứng viên ⟦C1⟧, ⟦C2⟧… (gazetteer + jieba, bỏ từ trong danh sách "
        "chặn) → gọi AI một lần cho cả bài → kiểm tra chống bịa, gộp điểm tham quan về thành phố → lộ trình.\n\n"
        "Tiến độ hiện trong cửa sổ chạy uvicorn; kết quả: outputs/runs/<name>/ket_qua.xlsx."
    ),
    version="2.0",
)
app.include_router(runs_router)
app.include_router(router, include_in_schema=False)  # các API cũ vẫn gọi được nhưng ẩn khỏi Swagger


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse("/docs")
