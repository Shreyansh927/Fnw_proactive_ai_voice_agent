"""Audio output helpers for provider/LK format bridging."""
from __future__ import annotations

def normalize_text_for_tts(text: str) -> str:
    return " ".join((text or "").split()).strip()
