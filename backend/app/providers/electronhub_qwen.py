from __future__ import annotations

import asyncio
import json
import logging
import random
import re
from typing import Any, AsyncIterator

import httpx

from .base import LLMProvider

logger = logging.getLogger(__name__)


class ElectronHubQwenProvider(LLMProvider):
    def __init__(self, api_key: str, base_url: str, model: str, timeout: float = 60.0, max_retries: int = 2):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.max_retries = max_retries

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def build_chat_payload(self, messages: list[dict[str, Any]], stream: bool = False, **kwargs: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": kwargs.get("model", self.model),
            "messages": messages,
            "stream": stream,
        }
        for k in ["temperature", "max_tokens", "top_p", "reasoning_effort"]:
            if k in kwargs and kwargs[k] is not None:
                payload[k] = kwargs[k]
        return payload

    @staticmethod
    def _parse_retry_after(resp: httpx.Response | None, err: Exception | None = None) -> float | None:
        if resp is not None:
            ra = resp.headers.get("retry-after")
            if ra:
                try:
                    return float(ra)
                except Exception:
                    pass
            try:
                body = resp.json()
                if isinstance(body, dict):
                    msg = str(body.get("message") or body.get("error") or "")
                    m = re.search(r"try again in\s*([0-9]+(?:\.[0-9]+)?)", msg, re.I)
                    if m:
                        return float(m.group(1))
            except Exception:
                pass
            text = (resp.text or "")[:500]
            m = re.search(r"try again in\s*([0-9]+(?:\.[0-9]+)?)", text, re.I)
            if m:
                return float(m.group(1))
        if err is not None:
            m = re.search(r"try again in\s*([0-9]+(?:\.[0-9]+)?)", str(err), re.I)
            if m:
                return float(m.group(1))
        return None

    @staticmethod
    def _is_retryable_status(status: int) -> bool:
        return status == 429 or 500 <= status < 600

    async def generate(self, messages: list[dict[str, Any]], **kwargs: Any) -> str:
        payload = self.build_chat_payload(messages, stream=False, **kwargs)
        url = f"{self.base_url}/chat/completions"
        last_err: Exception | None = None
        max_attempts = max(1, self.max_retries + 1)
        for attempt in range(1, max_attempts + 1):
            resp: httpx.Response | None = None
            try:
                logger.info("[LLM] ElectronHub generate request attempt=%s/%s model=%s", attempt, max_attempts, payload.get("model"))
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    resp = await client.post(url, headers=self._headers(), json=payload)
                if resp.status_code >= 400:
                    retry_after = self._parse_retry_after(resp)
                    body_preview = resp.text[:500]
                    err = RuntimeError(f"ElectronHub {resp.status_code}: {body_preview}")
                    if attempt < max_attempts and self._is_retryable_status(resp.status_code):
                        delay = retry_after if retry_after is not None else min(60.0, 1.5 * (2 ** (attempt - 1)))
                        delay = delay * (0.8 + random.random() * 0.4)
                        logger.warning("[LLM] ElectronHub retryable status=%s attempt=%s/%s retry_after=%.2fs", resp.status_code, attempt, max_attempts, delay)
                        await asyncio.sleep(max(0.5, delay))
                        last_err = err
                        continue
                    raise err
                data = resp.json()
                logger.info("[LLM] ElectronHub generate completed attempt=%s status=%s", attempt, resp.status_code)
                return self.extract_text(data)
            except Exception as e:  # noqa: BLE001
                last_err = e
                status = resp.status_code if resp is not None else None
                retry_after = self._parse_retry_after(resp, e)
                retryable = bool(status and self._is_retryable_status(status))
                logger.warning(
                    "[LLM] ElectronHub generate failed attempt=%s/%s status=%s retryable=%s retry_after=%s err=%s",
                    attempt, max_attempts, status, retryable, retry_after, e,
                )
                if attempt < max_attempts and retryable:
                    delay = retry_after if retry_after is not None else min(60.0, 1.5 * (2 ** (attempt - 1)))
                    delay = delay * (0.8 + random.random() * 0.4)
                    await asyncio.sleep(max(0.5, delay))
                    continue
                break
        raise RuntimeError(f"ElectronHub generate failed: {last_err}")

    async def stream(self, messages: list[dict[str, Any]], **kwargs: Any) -> AsyncIterator[str]:
        payload = self.build_chat_payload(messages, stream=True, **kwargs)
        url = f"{self.base_url}/chat/completions"
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            async with client.stream("POST", url, headers=self._headers(), json=payload) as resp:
                if resp.status_code >= 400:
                    body = await resp.aread()
                    raise RuntimeError(f"ElectronHub stream {resp.status_code}: {body[:500]!r}")
                async for line in resp.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    delta = (((chunk.get("choices") or [{}])[0]).get("delta") or {})
                    text = delta.get("content")
                    if text:
                        yield text

    @staticmethod
    def extract_text(response_json: dict[str, Any]) -> str:
        choices = response_json.get("choices") or []
        if not choices:
            return ""
        msg = choices[0].get("message") or {}
        content = msg.get("content")
        if isinstance(content, str):
            return content.strip()
        if isinstance(content, list):
            parts = []
            for p in content:
                if isinstance(p, dict) and p.get("type") == "text":
                    parts.append(p.get("text", ""))
            return "\n".join(parts).strip()
        return str(content or "").strip()

    async def check_connection(self) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(f"{self.base_url}/models", headers=self._headers())
            ok = resp.status_code < 400
            model_found = False
            if ok:
                data = resp.json()
                model_found = any(m.get("id") == self.model for m in data.get("data", []))
            return {"ok": ok, "status": resp.status_code, "model_found": model_found}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": str(e)}

    @staticmethod
    def build_audio_input_message(text: str, audio_base64: str, audio_format: str = "wav") -> dict[str, Any]:
        """Best-effort multimodal message. Audio support depends on model/provider."""
        return {
            "role": "user",
            "content": [
                {"type": "text", "text": text},
                {"type": "input_audio", "input_audio": {"data": audio_base64, "format": audio_format}},
            ],
        }
