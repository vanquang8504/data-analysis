"""Client cho các endpoint tương thích OpenAI Chat Completions:
OpenAI (GPT), DeepSeek, Qwen (DashScope), Kimi (Moonshot), Gemini / Gemma (Google)."""
import time

from openai import OpenAI

from app.clients.base import LLMClient, LLMResponse, Usage


def _get(obj, *names, default=0):
    """Đọc trường lồng nhau, chấp nhận cả object lẫn dict, trả default nếu thiếu."""
    for n in names:
        if obj is None:
            return default
        obj = obj.get(n) if isinstance(obj, dict) else getattr(obj, n, None)
    return obj if obj is not None else default


class OpenAICompatClient(LLMClient):
    def __init__(self, spec, api_key):
        super().__init__(spec, api_key)
        self.client = OpenAI(api_key=api_key, base_url=spec.base_url, timeout=300,
                             max_retries=0)  # tắt thử lại ngầm của SDK: mọi lần gọi do code tự đếm

    def chat(self, system, messages, max_tokens, schema=None):
        params = {
            "model": self.spec.model_id,
            "messages": [{"role": "system", "content": system}, *messages],
            self.spec.max_tokens_param: max_tokens,
        }
        if self.spec.use_temperature:
            params["temperature"] = 0
        structured = self.spec.structured if self.spec.structured is not None else "api.openai.com" in (self.spec.base_url or "")
        if schema and structured:
            params["response_format"] = {"type": "json_schema", "json_schema": schema}
        elif self.spec.json_mode:
            params["response_format"] = {"type": "json_object"}
        if self.spec.extra_body:
            params["extra_body"] = dict(self.spec.extra_body)

        self.throttle()
        t0 = time.time()
        r = self.client.chat.completions.create(**params)
        latency = time.time() - t0

        u = r.usage
        # DeepSeek báo cache qua prompt_cache_hit_tokens; OpenAI/Qwen/Kimi qua prompt_tokens_details.cached_tokens
        cached = _get(u, "prompt_cache_hit_tokens") or _get(u, "prompt_tokens_details", "cached_tokens")
        usage = Usage(
            input_tokens=_get(u, "prompt_tokens"),
            cached_tokens=cached,
            output_tokens=_get(u, "completion_tokens"),
            reasoning_tokens=_get(u, "completion_tokens_details", "reasoning_tokens"),
        )
        text = r.choices[0].message.content or ""
        fr = r.choices[0].finish_reason or ""
        return LLMResponse(text=text, usage=usage, latency_s=latency, raw_model=r.model, finish_reason=fr)
