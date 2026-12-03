from __future__ import annotations

import asyncio
import base64
import io
import logging
import wave
from dataclasses import dataclass

from livekit import rtc
from livekit.agents import stt, utils, APIConnectOptions, DEFAULT_API_CONNECT_OPTIONS
from livekit.agents.types import NOT_GIVEN, NotGivenOr

from ..providers.electronhub_qwen import ElectronHubQwenProvider

logger = logging.getLogger(__name__)


@dataclass
class QwenSTTOptions:
    model: str
    language: str = "auto"
    prompt: str = (
        "Transcribe the user's speech exactly as spoken. "
        "Preserve the original language and script. "
        "Support Hindi, English, Hinglish/code-switching, Marathi, and other spoken languages. "
        "Do not translate. Return only the transcript text."
    )


class QwenSTT(stt.STT):
    """Buffered STT fallback using ElectronHub Qwen audio-capable chat completions.

    NOTE: This is a best-effort fallback only. It sends audio as input_audio to
    /chat/completions and depends on provider/model multimodal support. It is NOT the
    primary production STT path for this project.
    """

    def __init__(self, *, api_key: str, base_url: str, model: str, sample_rate: int = 16000, language: str = "auto"):
        super().__init__(capabilities=stt.STTCapabilities(streaming=True, interim_results=False))
        self._opts = QwenSTTOptions(model=model, language=language)
        self._provider = ElectronHubQwenProvider(api_key=api_key, base_url=base_url, model=model)
        self._sample_rate = sample_rate

    @property
    def model(self) -> str:
        return self._opts.model

    @property
    def provider(self) -> str:
        return "electronhub-qwen"

    def stream(self, *, language: NotGivenOr[str] = NOT_GIVEN, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS) -> "QwenRecognizeStream":
        lang = language if isinstance(language, str) and language else self._opts.language
        return QwenRecognizeStream(stt=self, conn_options=conn_options, language=lang)


class QwenRecognizeStream(stt.RecognizeStream):
    def __init__(self, *, stt: QwenSTT, conn_options: APIConnectOptions, language: str = "auto"):
        super().__init__(stt=stt, conn_options=conn_options)
        self._stt = stt
        self._buffer = bytearray()
        self._sample_rate = stt._sample_rate
        self._language = language

    async def _run(self) -> None:
        async for data in self._input_ch:
            if isinstance(data, rtc.AudioFrame):
                frame = data
                if frame.sample_rate != self._sample_rate or frame.num_channels != 1:
                    resampler = rtc.AudioResampler(frame.sample_rate, self._sample_rate, num_channels=1)
                    for f in resampler.push(frame):
                        self._buffer.extend(f.data.tobytes())
                else:
                    self._buffer.extend(frame.data.tobytes())
            elif isinstance(data, self._FlushSentinel):
                await self._transcribe_buffer()

        await self._transcribe_buffer()

    async def _transcribe_buffer(self) -> None:
        if not self._buffer:
            return
        pcm = bytes(self._buffer)
        self._buffer.clear()
        wav = self._pcm16_to_wav(pcm, self._sample_rate)
        b64 = base64.b64encode(wav).decode()
        prompt = self._stt._opts.prompt
        if self._language and self._language != "auto":
            prompt += f" The expected language hint is {self._language}, but preserve the actual spoken language."
        logger.info("[STT] QwenSTT audio received bytes=%s sample_rate=%s language_hint=%s", len(pcm), self._sample_rate, self._language)
        messages = [
            {"role": "system", "content": prompt},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Transcribe this audio."},
                    {"type": "input_audio", "input_audio": {"data": b64, "format": "wav"}},
                ],
            },
        ]
        try:
            text = await self._stt._provider.generate(messages, temperature=0)
        except Exception as e:
            logger.warning("[STT] Qwen STT transcription failed: %s", e)
            return
        text = (text or "").strip()
        if not text:
            return
        logger.info("[STT] QwenSTT final transcript received chars=%s lang_hint=%s", len(text), self._language)
        event = stt.SpeechEvent(
            type=stt.SpeechEventType.FINAL_TRANSCRIPT,
            alternatives=[stt.SpeechData(text=text, language=self._language or "auto")],
        )
        self._event_ch.send_nowait(event)

    @staticmethod
    def _pcm16_to_wav(pcm: bytes, sample_rate: int) -> bytes:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm)
        return buf.getvalue()
