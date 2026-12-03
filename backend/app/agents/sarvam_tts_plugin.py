from __future__ import annotations

import logging
import wave
import io
from dataclasses import dataclass

from livekit.agents import tts, utils, APIConnectOptions, DEFAULT_API_CONNECT_OPTIONS

from ..providers.sarvam_tts import SarvamTTSProvider

logger = logging.getLogger(__name__)


@dataclass
class _TTSOptions:
    model: str
    speaker: str
    language_code: str
    sample_rate: int
    codec: str
    bitrate: str


class SarvamTTS(tts.TTS):
    def __init__(
        self,
        *,
        api_key: str,
        base_url: str = "https://api.sarvam.ai",
        model: str = "bulbul:v4-flash",
        speaker: str = "shubh_enhi_ads",
        language_code: str = "en-IN",
        sample_rate: int = 22050,
        codec: str = "wav",
        bitrate: str = "128k",
    ) -> None:
        super().__init__(capabilities=tts.TTSCapabilities(streaming=False), sample_rate=sample_rate, num_channels=1)
        self._opts = _TTSOptions(model=model, speaker=speaker, language_code=language_code, sample_rate=sample_rate, codec=codec, bitrate=bitrate)
        self._provider = SarvamTTSProvider(api_key=api_key, base_url=base_url, model=model, speaker=speaker, language_code=language_code, sample_rate=sample_rate, codec=codec, bitrate=bitrate)
        self._language_resolver = None

    def set_language_resolver(self, resolver) -> None:
        """Resolver returns (language_code, extra_kwargs_dict) for current utterance."""
        self._language_resolver = resolver

    @property
    def model(self) -> str:
        return self._opts.model

    @property
    def provider(self) -> str:
        return "sarvam"

    def synthesize(self, text: str, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS) -> "ChunkedStream":
        return ChunkedStream(tts=self, input_text=text, conn_options=conn_options)


class ChunkedStream(tts.ChunkedStream):
    def __init__(self, *, tts: SarvamTTS, input_text: str, conn_options: APIConnectOptions) -> None:
        super().__init__(tts=tts, input_text=input_text, conn_options=conn_options)
        self._tts = tts

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        request_id = utils.shortuuid()
        language_code = self._tts._opts.language_code
        extra: dict = {}
        resolver = getattr(self._tts, "_language_resolver", None)
        if callable(resolver):
            try:
                resolved = resolver(self._input_text)
                if isinstance(resolved, tuple) and len(resolved) == 2:
                    language_code, extra = resolved[0] or language_code, resolved[1] or {}
                elif isinstance(resolved, str) and resolved:
                    language_code = resolved
            except Exception:
                logger.exception("tts.language_resolve_failed")
        logger.info("tts.request language=%s model=%s speaker=%s chars=%s", language_code, self._tts._opts.model, self._tts._opts.speaker, len(self._input_text or ""))

        audio_bytes = await self._tts._provider.synthesize(self._input_text, language_code=language_code, **extra)
        if not audio_bytes:
            return

        codec = self._tts._opts.codec.lower()
        if codec == "wav":
            try:
                with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
                    sr = wf.getframerate()
                    channels = wf.getnchannels()
                    pcm = wf.readframes(wf.getnframes())
                output_emitter.initialize(request_id=request_id, sample_rate=sr, num_channels=channels, mime_type="audio/pcm")
                output_emitter.push(pcm)
                output_emitter.flush()
                return
            except wave.Error:
                logger.warning("Failed to parse WAV from Sarvam, falling back to raw push")

        output_emitter.initialize(request_id=request_id, sample_rate=self._tts._opts.sample_rate, num_channels=1, mime_type=f"audio/{codec}")
        output_emitter.push(audio_bytes)
        output_emitter.flush()
