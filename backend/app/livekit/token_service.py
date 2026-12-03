from __future__ import annotations

import uuid
from dataclasses import dataclass

from livekit import api


@dataclass
class SessionToken:
    session_id: str
    room_name: str
    identity: str
    token: str
    livekit_url: str


class LiveKitTokenService:
    def __init__(self, livekit_url: str, api_key: str, api_secret: str, agent_name: str):
        self.livekit_url = livekit_url
        self.api_key = api_key
        self.api_secret = api_secret
        self.agent_name = agent_name

    def create_session(self, user_identity: str | None = None) -> SessionToken:
        session_id = str(uuid.uuid4())
        room_name = f"voice-{session_id[:8]}"
        identity = user_identity or f"user-{session_id[:8]}"

        token = (
            api.AccessToken(self.api_key, self.api_secret)
            .with_identity(identity)
            .with_name(identity)
            .with_grants(
                api.VideoGrants(
                    room_join=True,
                    room=room_name,
                    can_publish=True,
                    can_subscribe=True,
                    can_publish_data=True,
                )
            )
            .with_room_config(
                api.RoomConfiguration(
                    agents=[api.RoomAgentDispatch(agent_name=self.agent_name)]
                )
            )
            .to_jwt()
        )
        return SessionToken(
            session_id=session_id,
            room_name=room_name,
            identity=identity,
            token=token,
            livekit_url=self.livekit_url,
        )
