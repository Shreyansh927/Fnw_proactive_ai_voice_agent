from fastapi import APIRouter, HTTPException

from ..config import settings
from ..conversation.memory import SessionMemoryStore

router = APIRouter(prefix="/api", tags=["conversations"])
memory_store = SessionMemoryStore(settings.data_path / "conversations", max_turns=settings.session_memory_max_turns)


@router.get("/conversation/{session_id}")
async def get_conversation(session_id: str) -> dict:
    msgs = memory_store.get_messages(session_id)
    if not msgs:
        # Return empty list rather than 404 to simplify UI; session may be fresh
        return {"session_id": session_id, "messages": []}
    return {"session_id": session_id, "messages": msgs}
