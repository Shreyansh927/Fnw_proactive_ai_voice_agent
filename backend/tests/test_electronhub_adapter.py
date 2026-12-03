import pytest
from app.providers.electronhub_qwen import ElectronHubQwenProvider


@pytest.mark.asyncio
async def test_build_payload_and_extract(monkeypatch):
    p = ElectronHubQwenProvider('k', 'https://api.electronhub.ai/v1', 'qwen3.8-omni-flash')
    payload = p.build_chat_payload([{'role':'user','content':'hi'}], stream=False, temperature=0.2)
    assert payload['model'] == 'qwen3.8-omni-flash'
    assert payload['stream'] is False
    assert payload['temperature'] == 0.2

    text = p.extract_text({'choices':[{'message':{'content':'hello'}}]})
    assert text == 'hello'
