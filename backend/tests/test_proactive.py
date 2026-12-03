from app.agents.proactive_manager import ProactiveManager


def test_proactive_cooldown_and_limits():
    pm = ProactiveManager(enabled=True, silence_seconds=1, cooldown_seconds=10, max_messages=1)
    now = 100.0
    pm.state.last_user_activity = 98.0
    pm.state.user_speaking = False
    pm.state.assistant_speaking = False
    assert pm.can_speak(now=now) is True
    pm.mark_spoken(now=now)
    assert pm.can_speak(now=101.0) is False  # max reached


def test_proactive_blocks_when_user_speaking():
    pm = ProactiveManager(True, 0, 0, 5)
    pm.note_user_activity()
    assert pm.can_speak() is False
