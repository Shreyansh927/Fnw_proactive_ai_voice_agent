# Proactive AI Voice Agent

End-to-end proactive multilingual voice assistant using LiveKit, ElectronHub (Qwen3 Omni Flash), and Sarvam Bulbul TTS.

## Architecture

- **Frontend**: React + TypeScript + Vite + LiveKit Client SDK
- **Backend**: FastAPI control plane (sessions, tokens, history, diagnostics)
- **Agent Worker**: LiveKit Agents Python SDK voice pipeline
- **STT**: LiveKit Inference STT (default `assemblyai/universal-3-6-pro`, auto language) for multilingual Hindi/English/Hinglish/Marathi support
- **LLM/Reasoning**: Qwen3 Omni Flash via ElectronHub OpenAI-compatible API
- **TTS**: Sarvam Bulbul TTS streaming API (`/text-to-speech/stream`)
- **Realtime Transport**: LiveKit rooms

## Multilingual Voice

- **Supported by implementation config**: Hindi (`hi`), English (`en`), Hinglish/code-switching (`mixed`), Marathi (`mr`) via language manager.
- **STT auto language detection**: LiveKit Inference STT receives multilingual model; detected `SpeechData.language` is captured from `user_input_transcribed` events and fed into `LanguageState`. Default model changed to `assemblyai/universal-3-6-pro` because `universal-streaming-multilingual` does not include Hindi.
- **Hinglish/code-switching**: script/marker heuristic preserves mixed utterances; LLM prompt explicitly allows natural Hindi-English mixing and technical-term preservation.
- **LLM**: Qwen system prompt enforces same-language response, explicit language switching, no unnecessary translation.
- **TTS**: Sarvam `language_code` selected per turn from `TTS_LANGUAGE_MAP` (`en:en-IN,hi:hi-IN,mixed:hi-IN,mr:mr-IN` by default). Voice is configurable; no hardcoded voice assumption beyond env.

## Provider Notes (verified from installed SDK/docs)

### LiveKit STT (installed SDK)
- `livekit.agents.inference.STT` supports `language` and multilingual models.
- `assemblyai/universal-streaming-multilingual` does not include Hindi in installed model docs; `assemblyai/universal-3-6-pro` includes Hindi and is used as default. `SpeechData.language` is exposed by STT events.

### ElectronHub
- Base URL: `https://api.electronhub.ai/v1`, OpenAI-compatible chat completions.
- Model: `qwen3.8-omni-flash` (existing integration preserved; vision screen-frame attachment preserved).

### Sarvam AI (docs)
- Streaming TTS: `POST https://api.sarvam.ai/text-to-speech/stream`, `api-subscription-key` auth.
- `bulbul:v4-flash`/`bulbul:v3` support BCP-47 `language_code` including `en-IN`, `hi-IN`, `bn-IN`, `gu-IN`, `kn-IN`, `ml-IN`, `mr-IN`, `od-IN`, `pa-IN`, `ta-IN`, `te-IN`.
- Current integration uses configurable speaker/model/language; Hindi naturalness depends on selected Sarvam voice.

## Quick Start

1. Copy env: `cp .env.example .env` and fill keys.
2. Install: `./scripts/setup.sh`
3. Start: `./scripts/start.sh`
4. Open: `http://localhost:5173`
5. Stop: `./scripts/stop.sh`

See `docs/SETUP.md` and `docs/ARCHITECTURE.md`.
# Fnw_proactive_ai_voice_agent
