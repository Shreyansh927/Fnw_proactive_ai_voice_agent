# Setup

## Prerequisites
- Python 3.11+ (3.12 OK)
- Node 20+ / npm
- LiveKit server or LiveKit Cloud project
- ElectronHub API key
- Sarvam API key

## Configure
1. `cp .env.example .env`
2. Fill `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `ELECTRONHUB_API_KEY`, `SARVAM_API_KEY`.
3. Optional: adjust `SARVAM_TTS_SPEAKER`, `SARVAM_TTS_LANGUAGE`, proactive settings.

## Install
```bash
./scripts/setup.sh
```

## Run
```bash
./scripts/start.sh
./scripts/status.sh
```
- Frontend: http://localhost:5173
- Backend: http://localhost:8000/health

## Stop
```bash
./scripts/stop.sh
```

## Windows/WSL
Run inside WSL2 Ubuntu. Install Python/Node in WSL. For microphone in browser, allow mic permissions. Electron desktop can run in Windows with Node/Electron, but backend/agent scripts are bash-oriented; prefer WSL or adapt scripts to PowerShell.

## Notes
- Do not expose API keys in frontend.
- `start.sh` refuses to kill unrelated processes on occupied ports.
