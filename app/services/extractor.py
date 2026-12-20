"""Trích lộ trình cho một bài với một mô hình: gọi API, đọc JSON, kiểm tra, thử lại."""
import json
import re
import time
from dataclasses import dataclass, field

from app.clients.base import LLMClient, Usage, is_rate_limit
from app.config import MAX_OUTPUT_TOKENS, MAX_RETRIES, RATE_LIMIT_WAIT_S
from app.services.normalizer import nodes_to_route
from app.services.prompt import SYSTEM_PROMPT, USER_TEMPLATE, VERIFY_PROMPT


@dataclass
class ExtractionResult:
    post_id: str
    model: str
    route: str = ""                  # chuỗi lộ trình cuối cùng, dạng giống file Excel
    has_trajectory: bool | None = None
    nodes: list = field(default_factory=list)
    comment: str = ""
    raw_text: str = ""
    usage: Usage = field(default_factory=Usage)
    calls: int = 0
    latency_s: float = 0.0
    error: str = ""

    def to_dict(self) -> dict:
        d = self.__dict__.copy()
        d["usage"] = self.usage.to_dict()
        return d


def parse_json(text: str) -> dict:
    """Đọc JSON kể cả khi mô hình bọc trong ```json ... ``` hoặc thêm chữ thừa."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise
        return json.loads(m.group(0))


def validate(d: dict) -> dict:
    """Kiểm tra đúng khuôn mẫu; sai thì báo lỗi để thử lại."""
    if not isinstance(d.get("has_trajectory"), bool):
        raise ValueError("thiếu has_trajectory")
    nodes = d.get("nodes") or []
    if not isinstance(nodes, list):
        raise ValueError("nodes không phải danh sách")
    for n in nodes:
        if not isinstance(n, dict) or not (n.get("name_vi") or n.get("name_zh")):
            raise ValueError("điểm thiếu tên")
    d["nodes"] = nodes
    d["comment"] = str(d.get("comment") or "")
    return d


def _call_with_retry(client: LLMClient, messages: list[dict], res: ExtractionResult):
    last_err = None
    for attempt in range(MAX_RETRIES):
        res.calls += 1                            # đếm MỌI lần gọi, kể cả lần lỗi
        try:
            r = client.chat(SYSTEM_PROMPT, messages, MAX_OUTPUT_TOKENS)
            res.usage = res.usage + r.usage      # tính cả token của lượt hỏng
            res.latency_s += r.latency_s
            return r.text, validate(parse_json(r.text))
        except Exception as e:                    # lỗi mạng, giới hạn tần suất, JSON hỏng
            last_err = e
            if attempt < MAX_RETRIES - 1:
                time.sleep(RATE_LIMIT_WAIT_S if is_rate_limit(e) else 5 * 2 ** attempt)
    raise RuntimeError(f"Thất bại sau {MAX_RETRIES} lần: {last_err}")


def extract(client: LLMClient, post_id: str, text: str, verify: bool = False) -> ExtractionResult:
    res = ExtractionResult(post_id=post_id, model=client.spec.key)
    messages = [{"role": "user", "content": USER_TEMPLATE.format(text=text)}]
    try:
        raw, d = _call_with_retry(client, messages, res)
        if verify:
            # Lượt 2 trong cùng hội thoại: mô hình tự kiểm tra lại (ChatExtract, Polak & Morgan 2024)
            messages += [{"role": "assistant", "content": raw}, {"role": "user", "content": VERIFY_PROMPT}]
            raw, d = _call_with_retry(client, messages, res)
        res.raw_text = raw
        res.has_trajectory = d["has_trajectory"]
        res.nodes = d["nodes"]
        res.comment = d["comment"]
        res.route = nodes_to_route(d["nodes"]) if d["has_trajectory"] else d["comment"]
    except Exception as e:
        res.error = str(e)[:500]
    return res
