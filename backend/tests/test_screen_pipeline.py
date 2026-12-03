import asyncio
import base64
import io
import time

import pytest
from livekit import rtc

from app.agents.vision_manager import VisionManager
from app.providers.electronhub_qwen import ElectronHubQwenProvider
from livekit.agents.llm import ChatContext, ImageContent
from livekit.agents.llm._provider_format import openai as openai_fmt


class _FakeBufferFrame:
    def __init__(self, buffer_type, width=64, height=32):
        self.type = buffer_type
        self.width = width
        self.height = height
        if buffer_type == rtc.VideoBufferType.RGB24:
            self.data = bytearray([255, 0, 0] * (width * height))
        elif buffer_type == rtc.VideoBufferType.RGBA:
            self.data = bytearray([255, 0, 0, 255] * (width * height))
        elif buffer_type == rtc.VideoBufferType.I420:
            y = bytearray([64] * (width * height))
            uv = bytearray([128] * ((width // 2) * (height // 2)))
            self.data = y + uv + uv
        else:
            self.data = bytearray()

    def convert(self, target_type, flip_y=False):
        # Simulate LiveKit SDK behavior: same-format convert rejected.
        if target_type == self.type:
            raise RuntimeError(f"invalid request: {self.type} to {target_type} is not supported")
        if target_type == rtc.VideoBufferType.RGB24:
            if self.type == rtc.VideoBufferType.RGBA:
                rgb = bytearray()
                for i in range(0, len(self.data), 4):
                    rgb.extend(self.data[i:i+3])
                return _FakeBufferFrame.__from_raw(rtc.VideoBufferType.RGB24, self.width, self.height, rgb)
            if self.type == rtc.VideoBufferType.I420:
                # minimal conversion for test: solid gray rgb
                rgb = bytearray([128, 128, 128] * (self.width * self.height))
                return _FakeBufferFrame.__from_raw(rtc.VideoBufferType.RGB24, self.width, self.height, rgb)
        raise RuntimeError(f"unsupported conversion {self.type}->{target_type}")

    @staticmethod
    def __from_raw(t, w, h, data):
        f = _FakeBufferFrame.__new__(_FakeBufferFrame)
        f.type = t
        f.width = w
        f.height = h
        f.data = bytearray(data)
        return f


@pytest.mark.asyncio
async def test_vision_manager_encodes_rgb24_frame():
    vm = VisionManager(max_width=64, max_height=64, jpeg_quality=70, max_frames=2, min_interval_s=0.0)
    frame = rtc.VideoFrame(64, 32, rtc.VideoBufferType.RGB24, bytearray([10, 20, 30] * (64 * 32)))
    encoded = vm._encode_frame(frame)
    assert encoded and encoded["bytes"] > 0
    b = base64.b64decode(encoded["b64"])
    assert b.startswith(b"\xff\xd8\xff")


@pytest.mark.asyncio
async def test_vision_manager_converts_i420_frame():
    vm = VisionManager(max_width=64, max_height=64, jpeg_quality=70, max_frames=2, min_interval_s=0.0)
    frame = rtc.VideoFrame(64, 32, rtc.VideoBufferType.I420, bytearray([64] * (64 * 32) + [128] * (32 * 16) + [128] * (32 * 16)))
    encoded = vm._encode_frame(frame)
    assert encoded
    b = base64.b64decode(encoded["b64"])
    assert b.startswith(b"\xff\xd8\xff")


@pytest.mark.asyncio
async def test_vision_manager_rejects_invalid_frame():
    vm = VisionManager(max_width=64, max_height=64, jpeg_quality=70, max_frames=2, min_interval_s=0.0)
    class BadFrame:
        width = 0
        height = 0
        type = rtc.VideoBufferType.RGB24
        data = b""
    assert vm._encode_frame(BadFrame()) is None


@pytest.mark.asyncio
async def test_vision_manager_tracks_freshness():
    vm = VisionManager(max_width=64, max_height=64, jpeg_quality=70, max_frames=2, min_interval_s=0.0)
    frame = rtc.VideoFrame(64, 32, rtc.VideoBufferType.RGB24, bytearray([255, 0, 0] * (64 * 32)))
    encoded = vm._encode_frame(frame)
    assert encoded
    old_ts = time.time() - 20
    async with vm._lock:
        vm._frames.append(type("F", (), {"b64_jpeg": encoded["b64"], "timestamp": old_ts, "participant_identity": "u", "width": 64, "height": 32})())
    assert not vm.has_fresh_frame(max_age_s=5)
    assert vm.get_latest_frames(1, max_age_s=30)


def test_openai_image_content_serializes_data_url():
    ctx = ChatContext()
    ctx.add_message(role="user", content=["what is on screen", ImageContent(image="data:image/jpeg;base64,/9j/4AAQ", inference_detail="high")])
    msgs, _ = openai_fmt.to_chat_ctx(ctx)
    assert msgs[0]["role"] == "user"
    parts = msgs[0]["content"]
    assert any(p.get("type") == "image_url" and p["image_url"]["url"].startswith("data:image/jpeg;base64,") for p in parts)
