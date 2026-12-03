from fastapi.testclient import TestClient

from app.main import app
from app.api import sessions as sessions_api


class FakeToken:
    session_id = 'sid123'
    room_name = 'room123'
    identity = 'user123'
    token = 'jwt'
    livekit_url = 'ws://localhost:7880'


class FakeSvc:
    def __init__(self, *args, **kwargs):
        pass

    def create_session(self, user_identity=None):
        return FakeToken()


def test_create_session(monkeypatch):
    monkeypatch.setattr(sessions_api.settings, 'livekit_url', 'ws://localhost:7880')
    monkeypatch.setattr(sessions_api.settings, 'livekit_api_key', 'test')
    monkeypatch.setattr(sessions_api.settings, 'livekit_api_secret', 'secret')
    monkeypatch.setattr(sessions_api, 'LiveKitTokenService', FakeSvc)
    client = TestClient(app)
    r = client.post('/api/session', json={})
    assert r.status_code == 200
    data = r.json()
    assert data['session_id'] == 'sid123'
    assert data['token'] == 'jwt'
