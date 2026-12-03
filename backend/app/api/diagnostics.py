import time

from fastapi import APIRouter

from ..config import settings
from ..providers.electronhub_qwen import ElectronHubQwenProvider
from ..providers.sarvam_tts import SarvamTTSProvider

router = APIRouter(prefix="/api", tags=["diagnostics"])


@router.get("/diagnostics")
async def diagnostics() -> dict:
    out = {"timestamp": time.time(), "providers": {}}
    if settings.electronhub_api_key:
        q = ElectronHubQwenProvider(settings.electronhub_api_key, settings.electronhub_base_url, settings.electronhub_model)
        out["providers"]["electronhub"] = await q.check_connection()
    else:
        out["providers"]["electronhub"] = {"ok": False, "error": "ELECTRONHUB_API_KEY not configured"}

    if settings.sarvam_api_key:
        s = SarvamTTSProvider(settings.sarvam_api_key, settings.sarvam_base_url, settings.sarvam_tts_model, settings.sarvam_tts_speaker, settings.sarvam_tts_language, settings.sarvam_tts_sample_rate, settings.sarvam_tts_codec, settings.sarvam_tts_bitrate)
        out["providers"]["sarvam"] = await s.check_connection()
    else:
        out["providers"]["sarvam"] = {"ok": False, "error": "SARVAM_API_KEY not configured"}

    out["providers"]["livekit"] = {
        "ok": bool(settings.livekit_url and settings.livekit_api_key and settings.livekit_api_secret),
        "url_configured": bool(settings.livekit_url),
    }
    return out
