from __future__ import annotations

from typing import Any

from ..providers.electronhub_qwen import ElectronHubQwenProvider
from .memory import SessionMemoryStore


DEFAULT_SYSTEM_PROMPT = """You are a proactive, helpful voice assistant. 
Be concise and natural for spoken conversation. 
Remember context from the current session and avoid repeating questions. 
When appropriate, offer a brief helpful follow-up suggestion, but do not be pushy."""


class ConversationManager:
    def __init__(self, llm: ElectronHubQwenProvider, memory: SessionMemoryStore):
        self.llm = llm
        self.memory = memory

    def build_messages(self, session_id: str, user_text: str, system_prompt: str = DEFAULT_SYSTEM_PROMPT) -> list[dict[str, Any]]:
        history = self.memory.get_messages(session_id)
        messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        for m in history:
            if m["role"] in {"user", "assistant"}:
                messages.append({"role": m["role"], "content": m["content"]})
        messages.append({"role": "user", "content": user_text})
        return messages

    async def generate_reply(self, session_id: str, user_text: str, **kwargs: Any) -> str:
        messages = self.build_messages(session_id, user_text)
        reply = await self.llm.generate(messages, **kwargs)
        self.memory.add_message(session_id, "user", user_text)
        self.memory.add_message(session_id, "assistant", reply)
        return reply
