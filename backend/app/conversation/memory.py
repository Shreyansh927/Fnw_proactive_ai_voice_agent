from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock


@dataclass
class MemoryMessage:
    role: str
    content: str
    timestamp: str


class SessionMemoryStore:
    def __init__(self, data_dir: Path, max_turns: int = 20):
        self.data_dir = data_dir
        self.max_turns = max_turns
        self._lock = Lock()
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, session_id: str) -> Path:
        safe = "".join(c for c in session_id if c.isalnum() or c in "-_")
        return self.data_dir / f"session_{safe}.json"

    def _load(self, session_id: str) -> list[MemoryMessage]:
        path = self._path(session_id)
        if not path.exists():
            return []
        data = json.loads(path.read_text())
        return [MemoryMessage(**m) for m in data.get("messages", [])]

    def _save(self, session_id: str, messages: list[MemoryMessage]) -> None:
        path = self._path(session_id)
        path.write_text(json.dumps({"session_id": session_id, "messages": [asdict(m) for m in messages]}, indent=2))

    def get_messages(self, session_id: str) -> list[dict]:
        with self._lock:
            msgs = self._load(session_id)
            return [asdict(m) for m in msgs]

    def add_message(self, session_id: str, role: str, content: str) -> None:
        with self._lock:
            msgs = self._load(session_id)
            msgs.append(MemoryMessage(role=role, content=content, timestamp=datetime.now(timezone.utc).isoformat()))
            # keep last N turns (user+assistant pairs roughly = 2N messages, plus system)
            if len(msgs) > self.max_turns * 2:
                msgs = msgs[-self.max_turns * 2 :]
            self._save(session_id, msgs)

    def clear(self, session_id: str) -> None:
        with self._lock:
            path = self._path(session_id)
            if path.exists():
                path.unlink()
