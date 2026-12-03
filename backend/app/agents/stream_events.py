from __future__ import annotations

import json
import time
from typing import Any

async def publish_data(room, payload: dict[str, Any], *, topic: str = "agent-events") -> None:
    try:
        await room.local_participant.publish_data(json.dumps(payload).encode("utf-8"), reliable=True, topic=topic)
    except Exception:
        # Caller logs context; keep helper small.
        raise


def now_ms() -> int:
    return int(time.time() * 1000)
