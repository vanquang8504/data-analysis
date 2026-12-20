import os

from app.clients.base import LLMClient
from app.config import ModelSpec


def make_client(spec: ModelSpec) -> LLMClient:
    if spec.provider == "fake":
        from app.clients.fake_client import FakeClient
        return FakeClient(spec, "")
    key = os.getenv(spec.api_key_env)
    if not key:
        raise RuntimeError(f"Thiếu biến môi trường {spec.api_key_env} cho {spec.name} (điền vào file .env)")
    if spec.provider == "anthropic":
        from app.clients.anthropic_client import AnthropicClient
        return AnthropicClient(spec, key)
    from app.clients.openai_compat import OpenAICompatClient
    return OpenAICompatClient(spec, key)
