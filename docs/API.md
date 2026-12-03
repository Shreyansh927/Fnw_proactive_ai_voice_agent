# API

## GET /health
Returns backend health.

## GET /api/config
Returns safe frontend config (no secrets).

## POST /api/session
Creates session, LiveKit token, room, agent dispatch.
Body: `{ "user_identity?": string, "proactive_mode?": boolean }`

## GET /api/session/{session_id}
Returns session status.

## POST /api/session/{session_id}/end
Ends session and clears session memory.

## GET /api/conversation/{session_id}
Returns session conversation messages.

## GET /api/diagnostics
Checks ElectronHub/Sarvam/LiveKit configuration/connectivity.
