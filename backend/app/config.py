from __future__ import annotations

from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    backend_host: str = "0.0.0.0"
    backend_port: int = 8000
    frontend_origin: str = "http://localhost:5173"
    log_level: str = "INFO"
    data_dir: str = "./data"

    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    livekit_agent_name: str = "proactive-voice-agent"

    electronhub_api_key: str = ""
    electronhub_base_url: str = "https://api.electronhub.ai/v1"
    electronhub_model: str = "qwen3.8-omni-flash"
    electronhub_timeout_seconds: float = 60.0
    electronhub_max_retries: int = 2

    sarvam_api_key: str = ""
    sarvam_base_url: str = "https://api.sarvam.ai"
    sarvam_tts_model: str = "bulbul:v4-flash"
    sarvam_tts_speaker: str = "shubh_enhi_ads"
    sarvam_tts_language: str = "en-IN"
    sarvam_tts_sample_rate: int = 22050
    sarvam_tts_codec: str = "wav"
    sarvam_tts_bitrate: str = "128k"

    proactive_mode: bool = True
    proactive_silence_seconds: float = 8.0
    proactive_cooldown_seconds: float = 30.0
    max_proactive_messages: int = 5
    user_interrupt_enabled: bool = True
    session_memory_max_turns: int = 20

    # STT: default to a multilingual model that supports Hindi/English auto-detection.
    # assemblyai/universal-streaming-multilingual does NOT include Hindi.
    stt_model: str = "assemblyai/universal-3-6-pro"
    stt_language: str = "auto"  # auto|en|hi|... passed to STT provider when supported
    default_language: str = "auto"
    supported_languages: str = "en,hi,mr"
    enable_code_switching: bool = True
    default_tts_language: str = "auto"
    tts_language_map: str = "en:en-IN,hi:hi-IN,mixed:hi-IN,mr:mr-IN"

    # LLM rate-limit handling
    llm_rate_limit_max_retries: int = 4
    llm_rate_limit_base_delay_seconds: float = 2.0
    llm_rate_limit_max_delay_seconds: float = 180.0

    # Optional streaming/vision settings (safe defaults)
    llm_streaming_enabled: bool = True
    tts_streaming_enabled: bool = True
    screen_frame_max_width: int = 1024
    screen_frame_max_height: int = 1024
    screen_frame_jpeg_quality: int = 70
    screen_frame_min_interval_s: float = 1.0
    screen_frame_max_frames: int = 2

    @property
    def data_path(self) -> Path:
        p = Path(self.data_dir)
        if not p.is_absolute():
            p = Path(__file__).resolve().parents[2] / p
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def supported_language_set(self) -> set[str]:
        return {s.strip().lower() for s in self.supported_languages.split(",") if s.strip()}

    @property
    def tts_language_map_dict(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for part in self.tts_language_map.split(","):
            if ":" in part:
                k, v = part.split(":", 1)
                k, v = k.strip().lower(), v.strip()
                if k and v:
                    out[k] = v
        return out

    def safe_dict(self) -> dict:
        return {
            "app_env": self.app_env,
            "backend_port": self.backend_port,
            "livekit_configured": bool(self.livekit_url and self.livekit_api_key and self.livekit_api_secret),
            "electronhub_configured": bool(self.electronhub_api_key),
            "electronhub_model": self.electronhub_model,
            "sarvam_configured": bool(self.sarvam_api_key),
            "sarvam_tts_model": self.sarvam_tts_model,
            "sarvam_tts_speaker": self.sarvam_tts_speaker,
            "sarvam_tts_language": self.sarvam_tts_language,
            "proactive_mode": self.proactive_mode,
            "proactive_silence_seconds": self.proactive_silence_seconds,
            "proactive_cooldown_seconds": self.proactive_cooldown_seconds,
            "max_proactive_messages": self.max_proactive_messages,
            "user_interrupt_enabled": self.user_interrupt_enabled,
            "stt_model": self.stt_model,
            "stt_language": self.stt_language,
            "default_language": self.default_language,
            "supported_languages": sorted(self.supported_language_set),
            "enable_code_switching": self.enable_code_switching,
            "default_tts_language": self.default_tts_language,
            "llm_rate_limit_max_retries": self.llm_rate_limit_max_retries,
            "llm_streaming_enabled": self.llm_streaming_enabled,
            "tts_streaming_enabled": self.tts_streaming_enabled,
            "screen_share_enabled": True,
        }


settings = Settings()
