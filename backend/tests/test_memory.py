from pathlib import Path
from app.conversation.memory import SessionMemoryStore


def test_memory_add_get_clear(tmp_path: Path):
    store = SessionMemoryStore(tmp_path, max_turns=2)
    store.add_message('s1', 'user', 'hello')
    store.add_message('s1', 'assistant', 'hi')
    msgs = store.get_messages('s1')
    assert len(msgs) == 2
    assert msgs[0]['role'] == 'user'
    store.clear('s1')
    assert store.get_messages('s1') == []
