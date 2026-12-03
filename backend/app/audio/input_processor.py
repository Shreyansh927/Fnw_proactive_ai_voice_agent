"""Audio input helpers. LiveKit Agents handles frame ingestion; this module provides utility hooks."""
from .audio_utils import pcm16_to_wav_bytes

__all__ = ["pcm16_to_wav_bytes"]
