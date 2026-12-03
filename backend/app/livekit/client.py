from __future__ import annotations

import logging
from typing import Any

from livekit import api

logger = logging.getLogger(__name__)


class LiveKitAdminClient:
    def __init__(self, url: str, api_key: str, api_secret: str):
        self.url = url
        self.api_key = api_key
        self.api_secret = api_secret

    async def list_rooms(self) -> list[dict[str, Any]]:
        lkapi = api.LiveKitAPI(self.url, self.api_key, self.api_secret)
        try:
            rooms = await lkapi.room.list_rooms(api.ListRoomsRequest())
            return [{"name": r.name, "num_participants": r.num_participants} for r in rooms.rooms]
        finally:
            await lkapi.aclose()

    async def delete_room(self, room_name: str) -> None:
        lkapi = api.LiveKitAPI(self.url, self.api_key, self.api_secret)
        try:
            await lkapi.room.delete_room(api.DeleteRoomRequest(room=room_name))
        finally:
            await lkapi.aclose()
