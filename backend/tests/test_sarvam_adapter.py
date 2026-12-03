import pytest
from app.providers.sarvam_tts import SarvamTTSProvider


def test_sarvam_payload():
    p = SarvamTTSProvider('k', model='bulbul:v4-flash', speaker='shubh_enhi_ads', language_code='en-IN', sample_rate=22050, codec='mp3', bitrate='64k')
    payload = p.build_payload('Hello')
    assert payload['text'] == 'Hello'
    assert payload['model'] == 'bulbul:v4-flash'
    assert payload['output_audio_codec'] == 'mp3'
    assert payload['output_audio_bitrate'] == '64k'


@pytest.mark.asyncio
async def test_sarvam_synthesize_stream(monkeypatch):
    p = SarvamTTSProvider('k')

    class FakeResp:
        status_code = 200
        async def aread(self): return b''
        async def aiter_bytes(self):
            for c in [b'a', b'b']:
                yield c
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False

    class FakeClient:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        def stream(self, *a, **k): return FakeResp()

    import app.providers.sarvam_tts as mod
    monkeypatch.setattr(mod.httpx, 'AsyncClient', FakeClient)
    out = await p.synthesize('hi')
    assert out == b'ab'
