from __future__ import annotations

import logging
from typing import Any, AsyncIterator

import httpx

from .base import TTSProvider

logger = logging.getLogger(__name__)


class SarvamTTSProvider(TTSProvider):
    def __init__(
        self,
        api_key: str,
        base_url: str = "https://api.sarvam.ai",
        model: str = "bulbul:v4-flash",
        speaker: str = "shubh_enhi_ads",
        language_code: str = "en-IN",
        sample_rate: int = 22050,
        codec: str = "wav",
        bitrate: str = "128k",
        timeout: float = 60.0,
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.speaker = speaker
        self.language_code = language_code
        self.sample_rate = sample_rate
        self.codec = codec
        self.bitrate = bitrate
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {"api-subscription-key": self.api_key, "Content-Type": "application/json"}

    def build_payload(self, text: str, **kwargs: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "text": text,
            "language_code": kwargs.get("language_code", self.language_code),
            "model": kwargs.get("model", self.model),
            "speaker": kwargs.get("speaker", self.speaker),
            "speech_sample_rate": kwargs.get("sample_rate", self.sample_rate),
            "output_audio_codec": kwargs.get("codec", self.codec),
        }
        bitrate = kwargs.get("bitrate", self.bitrate)
        if bitrate and payload["output_audio_codec"] != "wav":
            payload["output_audio_bitrate"] = bitrate
        # pass-through optional prosody controls if provided
        for k in ["pitch", "pace", "loudness", "temperature", "enable_preprocessing"]:
            v = kwargs.get(k)
            if v is not None:
                payload[k] = v
        return payload

    async def synthesize(self, text: str, **kwargs: Any) -> bytes:
        if not text or not text.strip():
            return b""
        chunks = bytearray()
        async for chunk in self.synthesize_stream(text, **kwargs):
            chunks.extend(chunk)
        return bytes(chunks)

    async def synthesize_stream(self, text: str, **kwargs: Any) -> AsyncIterator[bytes]:
        if not text or not text.strip():
            return
        payload = self.build_payload(text, **kwargs)
        url = f"{self.base_url}/text-to-speech/stream"
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            async with client.stream("POST", url, headers=self._headers(), json=payload) as resp:
                if resp.status_code >= 400:
                    body = await resp.aread()
                    raise RuntimeError(f"Sarvam TTS {resp.status_code}: {body[:500]!r}")
                async for chunk in resp.aiter_bytes():
                    if chunk:
                        yield chunk

    async def check_connection(self) -> dict[str, Any]:
        # Lightweight auth/endpoint check with tiny request; failures still informative.
        try:
            payload = self.build_payload("Hi", codec="mp3", bitrate="32k", sample_rate=22050)
            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.post(f"{self.base_url}/text-to-speech/stream", headers=self._headers(), json=payload)
            ok = resp.status_code < 400
            return {"ok": ok, "status": resp.status_code}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": str(e)}
