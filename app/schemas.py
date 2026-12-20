"""Khuôn dữ liệu vào / ra của API (hiện trên Swagger)."""
from pydantic import BaseModel, Field


class ModelInfo(BaseModel):
    key: str
    name: str
    model_id: str
    has_api_key: bool
    price_in_per_1m: float
    price_out_per_1m: float
    note: str = ""


class TokenUsage(BaseModel):
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    total_tokens: int = 0


class ExtractResult(BaseModel):
    post_id: str
    model: str
    route: str = Field(..., description="Lộ trình, dạng 'A - B - C' giống cột I file Excel")
    has_trajectory: bool | None = None
    nodes: list = []
    usage: TokenUsage
    cost_usd: float
    calls: int
    latency_s: float
    error: str = ""
    gold_route: str | None = Field(None, description="Lộ trình người gán (nếu post_id có trong Excel)")
    f1: float | None = None
    seq_sim: float | None = None


class TextRequest(BaseModel):
    model: str = Field("deepseek", description="gpt, claude, gemini, gemini-flash, deepseek, qwen, gemma, kimi")
    text: str = Field(..., description="Nội dung bài du ký")
    post_id: str = Field("van-ban-dan", description="Mã bài (tùy chọn)")
    verify: bool = Field(False, description="Thêm lượt tự kiểm tra (gấp khoảng 2 lần token)")


class EstimateRow(BaseModel):
    model: str
    posts: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    cost_usd: float


class JobRequest(BaseModel):
    models: list[str] = Field(["deepseek"], description="Danh sách mô hình")
    limit: int | None = Field(None, description="Chỉ chạy N bài đầu; để trống = cả 230 bài")
    workers: int = Field(4, ge=1, le=32)
    verify: bool = False
    force: bool = Field(False, description="Chạy lại cả bài đã có kết quả")


class JobStatus(BaseModel):
    job_id: str
    kind: str = "v1"
    result: dict | list | None = None
    status: str                     # queued / running / done / failed
    models: list[str]
    progress: dict                  # {model: "đã xong / tổng"}
    started_at: str | None = None
    finished_at: str | None = None
    error: str = ""
    summary: list[dict] = []        # bảng tổng hợp token, chi phí, điểm khi xong
    report_file: str | None = None


# ----------------------------------------------------------------- V2
class TextRequestV2(BaseModel):
    model: str = Field("fake", description="fake (giả lập, miễn phí), gemini-flash-paid, deepseek, qwen, ...")
    text: str = Field(..., description="Nội dung bài du ký (dán nguyên văn tệp .txt)")
    post_id: str = Field("van-ban-dan", description="Mã bài")
    variant: str = Field("a", description="Biến thể prompt: a, b, c")


class RunRequest(BaseModel):
    name: str = Field(..., description="Tên lần chạy, ví dụ dev_flash")
    model: str = Field("gpt-luna", description="mã mô hình, xem GET /models (vd gpt-luna, gpt-mini, fake)")
    split: str = Field("dev", description="dev / test / all")
    variant: str = Field("a")
    workers: int = Field(5, ge=1, le=32, description="số luồng gọi AI song song (5 = mỗi lúc 5 bài)")
    limit: int | None = None
    force: bool = False
    use_ner: bool = True
    allow_new_test_config: bool = Field(False, description="Chỉ bật khi có lý do chạy lại tập test bằng cấu hình khác")


class SplitRequest(BaseModel):
    n_dev: int = 50
    seed: int = 2026
    by: str = Field("tang", description="tang (cột Tầng trong Excel) hoặc length")
    force: bool = False


class RobustnessRequest(BaseModel):
    model: str = "fake"
    variants: list[str] = ["a", "b", "c"]
    repeats: int = 3
    workers: int = 4
    limit: int | None = None


class RunAllRequest(BaseModel):
    name: str = Field(..., description="Tên lần chạy; kết quả nằm ở outputs/runs/<name>/")
    data_path: str = Field("data/data-test", description="Thư mục chứa các bài .txt (chạy HẾT các bài trong đó) "
                                                         "hoặc đường dẫn một file .txt; tính từ thư mục dự án")
    model: str = Field("gpt-luna", description="mã mô hình (vd gpt-luna; fake = chạy thử miễn phí)")
    workers: int = Field(15, ge=1, le=32, description="số bài gọi AI song song")
    force: bool = Field(False, description="True = chạy lại cả bài đã có kết quả; False = chỉ chạy bài chưa có hoặc bị lỗi")
