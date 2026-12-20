"""Client cho Claude (Anthropic Messages API)."""
import time

import anthropic

from app.clients.base import LLMClient, LLMResponse, Usage


class AnthropicClient(LLMClient):
    def __init__(self, spec, api_key):
        super().__init__(spec, api_key)
        self.client = anthropic.Anthropic(api_key=api_key, timeout=300, max_retries=0)

    def chat(self, system, messages, max_tokens, schema=None):
        self.throttle()
        t0 = time.time()
        r = self.client.messages.create(
            model=self.spec.model_id,
            max_tokens=max_tokens,
            temperature=0,
            # cache_control: phần hướng dẫn cố định được lưu cache, các bài sau tính giá rẻ hơn
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=messages,
        )
        latency = time.time() - t0
        u = r.usage
        cache_read = getattr(u, "cache_read_input_tokens", 0) or 0
        cache_write = getattr(u, "cache_creation_input_tokens", 0) or 0
        usage = Usage(
            # Anthropic tách input_tokens khỏi phần cache; cộng lại để có tổng đầu vào
            input_tokens=(u.input_tokens or 0) + cache_read + cache_write,
            cached_tokens=cache_read,
            output_tokens=u.output_tokens or 0,
        )
        text = "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
        fr = "length" if r.stop_reason == "max_tokens" else (r.stop_reason or "")
        return LLMResponse(text=text, usage=usage, latency_s=latency, raw_model=r.model, finish_reason=fr)
