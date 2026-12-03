# Architecture

## Logical Pipeline

User mic -> LiveKit room -> LiveKit Agent worker -> Qwen3 Omni Flash (ElectronHub, reasoning) -> response text -> Sarvam Bulbul TTS -> audio -> LiveKit room -> user.

## Components

- `backend/app/main.py`: FastAPI app and CORS.
- `backend/app/api/*`: session, config, health, diagnostics, conversation endpoints.
- `backend/app/livekit/token_service.py`: LiveKit access token + room/agent dispatch.
- `backend/app/agents/voice_agent.py`: LiveKit AgentServer worker; STT-LLM-TTS pipeline, transcript/memory hooks, proactive loop.
- `backend/app/providers/electronhub_qwen.py`: ElectronHub adapter (OpenAI-compatible chat completions, retries, stream parsing).
- `backend/app/providers/sarvam_tts.py`: Sarvam streaming TTS adapter (`/text-to-speech/stream`).
- `backend/app/agents/sarvam_tts_plugin.py`: LiveKit TTS plugin wrapper over Sarvam adapter.
- `backend/app/agents/proactive_manager.py`: silence/cooldown/max-message rules.
- `backend/app/conversation/memory.py`: session-scoped JSON memory store.
- `frontend/src/App.tsx`: LiveKit client UI, real connection state, transcript, settings.

## Provider Notes / Limitations

- **Qwen3 Omni Flash via ElectronHub**: verified model `qwen3.8-omni-flash` exists in ElectronHub catalog. ElectronHub exposes OpenAI-compatible chat completions; audio-input schema is not explicitly documented there. This implementation uses Qwen for reasoning/context via ElectronHub and uses LiveKit STT for robust microphone transcription. A `QwenSTT` buffered adapter is included as experimental fallback if provider accepts `input_audio` parts.
- **Sarvam TTS**: uses official `POST /text-to-speech/stream` with `api-subscription-key`; default `bulbul:v4-flash`.
- **LiveKit**: requires LiveKit server/cloud credentials; agent dispatch configured via token room configuration.
