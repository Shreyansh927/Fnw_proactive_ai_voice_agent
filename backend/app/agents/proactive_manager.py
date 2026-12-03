from __future__ import annotations

import time
from dataclasses import dataclass


@dataclass
class ProactiveState:
    enabled: bool
    silence_seconds: float
    cooldown_seconds: float
    max_messages: int
    messages_sent: int = 0
    last_user_activity: float = 0.0
    last_proactive_at: float = 0.0
    user_speaking: bool = False
    assistant_speaking: bool = False


class ProactiveManager:
    def __init__(self, enabled: bool, silence_seconds: float, cooldown_seconds: float, max_messages: int):
        now = time.monotonic()
        self.state = ProactiveState(
            enabled=enabled,
            silence_seconds=silence_seconds,
            cooldown_seconds=cooldown_seconds,
            max_messages=max_messages,
            last_user_activity=now,
        )

    def note_user_activity(self) -> None:
        self.state.last_user_activity = time.monotonic()
        self.state.user_speaking = True

    def note_user_idle(self) -> None:
        self.state.user_speaking = False
        self.state.last_user_activity = time.monotonic()

    def note_assistant_speaking(self, speaking: bool) -> None:
        self.state.assistant_speaking = speaking

    def set_enabled(self, enabled: bool) -> None:
        self.state.enabled = enabled

    def can_speak(self, now: float | None = None) -> bool:
        now = now if now is not None else time.monotonic()
        s = self.state
        if not s.enabled or s.user_speaking or s.assistant_speaking:
            return False
        if s.messages_sent >= s.max_messages:
            return False
        if now - s.last_user_activity < s.silence_seconds:
            return False
        if now - s.last_proactive_at < s.cooldown_seconds:
            return False
        return True

    def mark_spoken(self, now: float | None = None) -> None:
        now = now if now is not None else time.monotonic()
        self.state.messages_sent += 1
        self.state.last_proactive_at = now

    def build_prompt(self) -> str:
        return (
            "The user has been quiet. Offer one brief, natural follow-up or helpful suggestion based on the conversation so far. "
            "If there is no useful follow-up, ask a short open-ended question. Keep it under 20 words."
        )
