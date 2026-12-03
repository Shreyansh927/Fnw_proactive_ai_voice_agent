from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..config import settings
from ..conversation.memory import SessionMemoryStore
from ..livekit.token_service import LiveKitTokenService

router = APIRouter(prefix="/api", tags=["sessions"])

SESSIONS: dict[str, dict[str, Any]] = {}
memory_store = SessionMemoryStore(settings.data_path / "conversations", max_turns=settings.session_memory_max_turns)


class CreateSessionRequest(BaseModel):
    user_identity: str | None = None
    proactive_mode: bool | None = None


class SessionResponse(BaseModel):
    session_id: str
    room_name: str
    identity: str
    token: str
    livekit_url: str
    proactive_mode: bool


@router.post("/session", response_model=SessionResponse)
async def create_session(req: CreateSessionRequest) -> SessionResponse:
    if not (settings.livekit_url and settings.livekit_api_key and settings.livekit_api_secret):
        raise HTTPException(status_code=503, detail="LiveKit is not configured")
    svc = LiveKitTokenService(settings.livekit_url, settings.livekit_api_key, settings.livekit_api_secret, settings.livekit_agent_name)
    sess = svc.create_session(req.user_identity)
    proactive = settings.proactive_mode if req.proactive_mode is None else req.proactive_mode
    SESSIONS[sess.session_id] = {
        "session_id": sess.session_id,
        "room_name": sess.room_name,
        "identity": sess.identity,
        "livekit_url": sess.livekit_url,
        "created_at": time.time(),
        "ended_at": None,
        "status": "active",
        "proactive_mode": proactive,
    }
    memory_store.add_message(sess.session_id, "system", "Session started")
    return SessionResponse(
        session_id=sess.session_id,
        room_name=sess.room_name,
        identity=sess.identity,
        token=sess.token,
        livekit_url=sess.livekit_url,
        proactive_mode=proactive,
    )


@router.get("/session/{session_id}")
async def get_session(session_id: str) -> dict[str, Any]:
    sess = SESSIONS.get(session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    return sess


@router.post("/session/{session_id}/end")
async def end_session(session_id: str) -> dict[str, Any]:
    sess = SESSIONS.get(session_id)
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    sess["status"] = "ended"
    sess["ended_at"] = time.time()
    # Keep memory by default; can be cleared explicitly by policy. We clear on end for privacy.
    memory_store.clear(session_id)
    return {"ok": True, "session_id": session_id, "status": "ended"}
