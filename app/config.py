"""Cấu hình chung và danh sách mô hình.

Giá (USD / 1 triệu token) và mã mô hình được tra cứu tháng 12/2026.
Giá thay đổi thường xuyên: kiểm tra lại trang giá của từng hãng trước khi chạy thật.
"""
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data" / "data-test"          # 230 file <post_id>.txt
GOLD_XLSX = ROOT / "data" / "Phieu_trich_230_bai.xlsx"
OUTPUT_DIR = ROOT / "outputs"

MAX_RETRIES = 3            # số lần gọi tối đa cho MỘT lượt (1 lần đầu + 2 lần thử lại kỹ thuật)
DEFAULT_WORKERS = 4        # số bài chạy song song cho mỗi mô hình
MAX_OUTPUT_TOKENS = 4000   # đủ cho JSON lộ trình + phần suy luận ngắn

# ---- Quy trình V2 (một lần gọi có ứng viên đánh dấu, kiểm tra hậu kỳ) ----
RATE_LIMIT_WAIT_S = 65        # gặp lỗi 429: chờ hơn 1 phút rồi mới thử lại
MAX_CALLS_PER_POST = 8        # trần cứng số request cho một bài thường (bài dài: cộng thêm số đoạn)
MIN_HAN = 50                  # bài có ít hơn số chữ Hán này (sau làm sạch) bị loại, không gọi AI
CHUNK_THRESHOLD_HAN = 100000  # bản 8.6: gần như không chia đoạn (ghép đoạn từng làm lặp lộ trình)
CHUNK_SIZE_CHARS = 15000      # độ dài mỗi đoạn (ký tự)
CHUNK_OVERLAP_CHARS = 500     # phần chồng lấn giữa hai đoạn liền nhau
REPAIR_MISSING_RATIO = 0.20   # thiếu nhãn > 20% số địa danh ứng viên thì gọi 1 lần sửa
EVIDENCE_MIN_SIM = 0.90       # câu trích không khớp nguyên văn thì cần độ giống >= 0,9
V2_MAX_OUTPUT_TOKENS = 48000  # trần token đầu ra cho một lần gọi V2, GỒM CẢ token suy luận của mô hình reasoning (tự tăng 1,5 lần nếu bị cắt cụt); chỉ tính tiền phần thật sự sinh ra
RUNS_DIR = OUTPUT_DIR / "runs"
STAGE0_DIR = OUTPUT_DIR / "stage0"
SPLIT_FILE = OUTPUT_DIR / "split" / "split.json"


@dataclass
class ModelSpec:
    key: str                      # tên ngắn dùng trên dòng lệnh
    name: str                     # tên hiển thị
    provider: str                 # "openai_compat" hoặc "anthropic"
    model_id: str                 # mã mô hình gửi lên API
    api_key_env: str              # tên biến môi trường chứa API key
    base_url: str | None = None   # endpoint tương thích OpenAI
    price_in: float = 0.0         # USD / 1M token đầu vào (không trúng cache)
    price_out: float = 0.0        # USD / 1M token đầu ra (gồm token suy luận)
    price_cached: float | None = None  # USD / 1M token đầu vào trúng cache (None = tính như giá thường)
    tokens_per_char: float = 0.8  # ước tính token / chữ Hán, chỉ dùng cho lệnh `estimate`
    json_mode: bool = True        # gửi response_format={"type": "json_object"}
    structured: bool | None = None  # Structured Outputs (json_schema chặt); None = tự bật khi endpoint là api.openai.com
    use_temperature: bool = True  # một số mô hình suy luận không nhận temperature
    max_tokens_param: str = "max_tokens"
    extra_body: dict = field(default_factory=dict)  # tham số riêng của từng hãng
    peak_price: tuple[float, float] | None = None   # giá giờ cao điểm (vào, ra) nếu có
    min_interval_s: float = 0.0   # khoảng cách tối thiểu giữa 2 lượt gọi (giây), dùng cho gói miễn phí giới hạn RPM
    note: str = ""


MODELS: dict[str, ModelSpec] = {
    "gpt": ModelSpec(
        key="gpt", name="GPT-6.3 Astra", provider="openai_compat",
        model_id="gpt-6.3-astra", api_key_env="OPENAI_API_KEY",
        base_url="https://api.openai.com/v1",
        price_in=8.0, price_out=40.0, price_cached=0.40, tokens_per_char=0.9,
        use_temperature=False, max_tokens_param="max_completion_tokens",
        extra_body={"reasoning_effort": "low"},
    ),
    "gpt-mini": ModelSpec(
        key="gpt-mini", name="GPT-5.4 mini", provider="openai_compat",
        model_id="gpt-5.4-mini", api_key_env="OPENAI_API_KEY",
        base_url="https://api.openai.com/v1",
        price_in=0.75, price_out=4.50, price_cached=0.075, tokens_per_char=0.9,
        use_temperature=False, max_tokens_param="max_completion_tokens",
        extra_body={"reasoning_effort": "low"},
        note="Bản rẻ của OpenAI (0,75 / 4,50 USD mỗi 1 triệu token theo bảng giá OpenAI).",
    ),
    "gpt-luna": ModelSpec(
        key="gpt-luna", name="GPT-6 Luna", provider="openai_compat",
        model_id="gpt-6-luna", api_key_env="OPENAI_API_KEY",
        base_url="https://api.openai.com/v1",
        price_in=0.10, price_out=0.50, price_cached=0.01, tokens_per_char=0.9,
        use_temperature=False, max_tokens_param="max_completion_tokens",
        extra_body={"reasoning_effort": "medium"},
        note="Mô hình rẻ nhất của OpenAI cho việc khối lượng lớn (0,10 / 0,50 USD mỗi 1 triệu token). "
             "reasoning_effort = medium là mặc định của OpenAI (giống Playground). Giá cache 0,01 là giả định (10% giá vào).",
    ),
    "claude": ModelSpec(
        key="claude", name="Claude Fable 5.2", provider="anthropic",
        model_id="claude-fable-5-2", api_key_env="ANTHROPIC_API_KEY",
        price_in=8.0, price_out=40.0, price_cached=0.80, tokens_per_char=1.14,
        json_mode=False,
        note="Chạy qua Batch API sẽ rẻ 50%; bản này gọi trực tiếp để đo token.",
    ),
    "gemini": ModelSpec(
        key="gemini", name="Gemini 4 Neon", provider="openai_compat",
        model_id="gemini-4-neon", api_key_env="GEMINI_API_KEY",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        price_in=3.0, price_out=15.0, price_cached=0.30, tokens_per_char=0.8,
        extra_body={"reasoning_effort": "low"},
        note="Không có gói miễn phí; cần dự án Gemini API trả phí.",
    ),
    "gemini-flash": ModelSpec(
        key="gemini-flash", name="Gemini 3.8 Flash (free)", provider="openai_compat",
        model_id="gemini-3.8-flash", api_key_env="GEMINI_API_KEY",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        price_in=0.0, price_out=0.0,          # gói miễn phí; gói trả phí: 0,75 / 3,75 USD (giá khuyến mãi đến 31/12/2026)
        tokens_per_char=1.0,                  # đo thực tế: ~1,0 token / chữ Hán
        use_temperature=False,                # Google khuyên bỏ các tham số lấy mẫu cũ khi chuyển sang 3.8 Flash
        extra_body={"reasoning_effort": "low"},
        min_interval_s=40,                    # gói miễn phí: giãn cách 40 giây để tránh lỗi 429
        note="Gói miễn phí giới hạn khoảng 5 lượt/phút và 20 lượt/ngày; dữ liệu có thể được Google dùng để cải thiện sản phẩm.",
    ),
    "gemini-flash-paid": ModelSpec(
        key="gemini-flash-paid", name="Gemini 3.8 Flash (trả phí)", provider="openai_compat",
        model_id="gemini-3.8-flash", api_key_env="GEMINI_API_KEY",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        price_in=0.75, price_out=3.75, tokens_per_char=1.0,
        use_temperature=False, extra_body={"reasoning_effort": "low"},
        note="Giá khuyến mãi đến 31/12/2026; hệ số 1,0 token/chữ Hán đo từ lần chạy thử 10 bài.",
    ),
    "fake": ModelSpec(
        key="fake", name="Giả lập (không gọi API)", provider="fake",
        model_id="fake-gold-sim", api_key_env="",
        price_in=0.75, price_out=3.75, tokens_per_char=1.0,
        note="Mô hình giả lập dựa trên tập vàng, dùng để chạy thử toàn bộ quy trình không tốn tiền. "
             "Giá tính theo Gemini 3.8 Flash để ước lượng chi phí.",
    ),
    "deepseek": ModelSpec(
        key="deepseek", name="DeepSeek V4-Pro", provider="openai_compat",
        model_id="deepseek-v4-pro", api_key_env="DEEPSEEK_API_KEY",
        base_url="https://api.deepseek.com",
        price_in=0.66, price_out=1.98, price_cached=0.022, tokens_per_char=0.6,
        peak_price=(1.32, 3.96),
        note="Giờ cao điểm: 01–04 và 06–10 UTC, thứ Hai–thứ Sáu (giá gấp đôi).",
    ),
    "qwen": ModelSpec(
        key="qwen", name="Qwen3.8-Max", provider="openai_compat",
        model_id="qwen3.8-max", api_key_env="DASHSCOPE_API_KEY",
        base_url="https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        price_in=2.0, price_out=6.0, tokens_per_char=0.65,
        note="Tài khoản mới (vùng Singapore) có 1 triệu token miễn phí / 90 ngày.",
    ),
    "gemma": ModelSpec(
        key="gemma", name="Gemma 4 31B", provider="openai_compat",
        model_id="gemma-4-31b-it", api_key_env="GEMINI_API_KEY",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        price_in=0.0, price_out=0.0, tokens_per_char=0.8,
        note="Miễn phí qua Gemini API (có giới hạn tần suất; gói miễn phí có thể dùng dữ liệu để cải thiện sản phẩm).",
    ),
    "kimi": ModelSpec(
        key="kimi", name="Kimi K3.1 Pro", provider="openai_compat",
        model_id="kimi-k3.1-pro", api_key_env="MOONSHOT_API_KEY",
        base_url="https://api.moonshot.ai/v1",
        price_in=2.0, price_out=10.0, price_cached=0.20, tokens_per_char=0.6,
        use_temperature=False,
        note="Suy luận ẩn tính vào token đầu ra.",
    ),
}
