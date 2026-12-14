"""LlmClient gateway. Any OpenAI-compatible provider works: change the URL and model names."""
import asyncio
import json

import httpx

from . import config


class LlmError(Exception):
    pass


class LlmClient:
    def __init__(self, api_key: str = config.LLM_API_KEY, base_url: str = config.LLM_BASE_URL,
                 small_model: str = config.LLM_SMALL_MODEL, main_model: str = config.LLM_MAIN_MODEL):
        self.api_key, self.base_url = api_key, base_url.rstrip("/")
        self.small_model, self.main_model = small_model, main_model

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    async def chat(self, messages: list[dict], *, model: str | None = None, schema: dict | None = None,
                   tools: list[dict] | None = None, max_tokens: int = 1200, timeout: float = 15.0):
        """Returns (assistant message, total tokens)."""
        model = model or self.small_model
        body: dict = {"model": model, "messages": messages, "temperature": 0.2,
                      "max_completion_tokens": max_tokens}
        if "gpt-oss" in model:
            body["reasoning_effort"] = "low"
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "answer", "strict": True, "schema": schema}}
        if tools:
            body["tools"], body["tool_choice"] = tools, "auto"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        async with httpx.AsyncClient(timeout=timeout) as client:
            for attempt in range(3):
                try:
                    res = await client.post(f"{self.base_url}/chat/completions", json=body, headers=headers)
                except httpx.HTTPError as exc:
                    raise LlmError(f"model request failed: {type(exc).__name__}") from exc
                if res.status_code == 429 and attempt < 2:  # free-tier rate limit
                    wait = float(res.headers.get("retry-after") or 2)
                    if wait <= 8:
                        await asyncio.sleep(wait)
                        continue
                if res.status_code >= 400:
                    raise LlmError(f"model returned {res.status_code}: {res.text[:200]}")
                data = res.json()
                return data["choices"][0]["message"], data.get("usage", {}).get("total_tokens", 0)
        raise LlmError("model is rate limited")

    async def chat_json(self, messages: list[dict], schema: dict, **kwargs):
        message, tokens = await self.chat(messages, schema=schema, **kwargs)
        try:
            return json.loads(message.get("content") or ""), tokens
        except json.JSONDecodeError as exc:
            raise LlmError("model did not return valid JSON") from exc
