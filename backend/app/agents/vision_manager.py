from __future__ import annotations

import asyncio
import base64
import io
import logging
import time
from dataclasses import dataclass

from livekit import rtc

logger = logging.getLogger(__name__)

try:
    from PIL import Image
except Exception:  # pragma: no cover
    Image = None  # type: ignore


@dataclass
class ScreenFrame:
    b64_jpeg: str
    timestamp: float
    participant_identity: str
    width: int
    height: int


class VisionManager:
    """Captures recent screen-share frames and encodes them for multimodal LLM input.

    Uses LiveKit VideoStream with RGB24 output. SDK v1.2.1 rejects same-format conversions
    (e.g. rgba->Rgba/rgb24->Rgb24), so frames already in RGB24 are read directly.
    """

    TARGET_BUFFER_TYPE = rtc.VideoBufferType.RGB24

    def __init__(self, max_width: int = 1024, max_height: int = 1024, jpeg_quality: int = 70, max_frames: int = 2, min_interval_s: float = 1.0):
        self.max_width = max_width
        self.max_height = max_height
        self.jpeg_quality = jpeg_quality
        self.max_frames = max_frames
        self.min_interval_s = min_interval_s
        self._frames: list[ScreenFrame] = []
        self._lock = asyncio.Lock()
        self._last_capture_at = 0.0
        self._active = False
        self._task: asyncio.Task | None = None
        self._last_encode_error: str | None = None
        self._last_encode_error_at = 0.0

    @property
    def active(self) -> bool:
        return self._active

    def get_latest_frames(self, n: int = 1, max_age_s: float | None = None) -> list[ScreenFrame]:
        frames = list(self._frames[-n:])
        if max_age_s is None:
            return frames
        cutoff = time.time() - max_age_s
        return [f for f in frames if f.timestamp >= cutoff]

    def has_fresh_frame(self, max_age_s: float = 10.0) -> bool:
        return bool(self.get_latest_frames(1, max_age_s=max_age_s))

    async def clear(self) -> None:
        async with self._lock:
            self._frames.clear()
            self._active = False
            self._last_capture_at = 0.0
        logger.info("screen_share.frames_cleared")

    async def stop(self) -> None:
        await self.clear()
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

    async def start_from_track(self, track: rtc.Track, participant_identity: str) -> None:
        await self.stop()
        self._active = True
        self._task = asyncio.create_task(self._consume(track, participant_identity), name=f"vision-{participant_identity}")

    async def _consume(self, track: rtc.Track, participant_identity: str) -> None:
        stream = rtc.VideoStream.from_track(track=track, format=self.TARGET_BUFFER_TYPE)
        logger.info(
            "screen_share.frame_stream_started participant=%s track=%s target_format=%s",
            participant_identity, getattr(track, "sid", None), self.TARGET_BUFFER_TYPE,
        )
        first = True
        try:
            async for event in stream:
                frame = getattr(event, "frame", event)
                if first:
                    logger.info(
                        "screen_share.first_frame_received participant=%s width=%s height=%s type=%s",
                        participant_identity, getattr(frame, "width", None), getattr(frame, "height", None), getattr(frame, "type", None),
                    )
                    logger.info(
                        "screen_share.frame_received participant=%s width=%s height=%s type=%s",
                        participant_identity, getattr(frame, "width", None), getattr(frame, "height", None), getattr(frame, "type", None),
                    )
                    first = False
                now = time.time()
                if now - self._last_capture_at < self.min_interval_s:
                    continue
                encoded = self._encode_frame(frame)
                if not encoded:
                    logger.warning("screen_share.frame_dropped_encode_empty participant=%s", participant_identity)
                    continue
                self._last_capture_at = now
                async with self._lock:
                    self._frames.append(ScreenFrame(encoded["b64"], now, participant_identity, encoded["w"], encoded["h"]))
                    if len(self._frames) > self.max_frames:
                        self._frames = self._frames[-self.max_frames:]
                logger.info("screen_share.frame_encoded participant=%s width=%s height=%s ts=%s bytes=%s", participant_identity, encoded["w"], encoded["h"], int(now * 1000), encoded["bytes"])
                logger.info("screen_share.frame_processed participant=%s width=%s height=%s ts=%s", participant_identity, encoded["w"], encoded["h"], int(now * 1000))
        except asyncio.CancelledError:
            logger.info("screen_share.frame_stream_cancelled participant=%s", participant_identity)
            raise
        except Exception:
            logger.exception("screen_share.frame_stream_error participant=%s", participant_identity)
        finally:
            try:
                await stream.aclose()
            except Exception:
                pass
            logger.info("screen_share.frame_stream_stopped participant=%s", participant_identity)

    def _log_encode_error(self, msg: str, *args: object) -> None:
        now = time.time()
        rendered = msg % args if args else msg
        if rendered == self._last_encode_error and now - self._last_encode_error_at < 10.0:
            return
        self._last_encode_error = rendered
        self._last_encode_error_at = now
        logger.warning(rendered)

    def _frame_to_rgb(self, frame: rtc.VideoFrame) -> Image.Image | None:
        if Image is None:
            self._log_encode_error("screen_share.encode_failed reason=Pillow_not_installed")
            return None
        width = int(getattr(frame, "width", 0) or 0)
        height = int(getattr(frame, "height", 0) or 0)
        if width <= 0 or height <= 0:
            self._log_encode_error("screen_share.encode_failed reason=invalid_dimensions width=%s height=%s", width, height)
            return None

        frame_type = getattr(frame, "type", None)
        try:
            if frame_type == rtc.VideoBufferType.RGB24:
                data = bytes(frame.data)
                expected = width * height * 3
                if len(data) < expected:
                    self._log_encode_error("screen_share.encode_failed reason=short_rgb24_buffer got=%s expected=%s", len(data), expected)
                    return None
                return Image.frombytes("RGB", (width, height), data[:expected])

            if frame_type == rtc.VideoBufferType.RGBA:
                data = bytes(frame.data)
                expected = width * height * 4
                if len(data) < expected:
                    self._log_encode_error("screen_share.encode_failed reason=short_rgba_buffer got=%s expected=%s", len(data), expected)
                    return None
                return Image.frombytes("RGBA", (width, height), data[:expected]).convert("RGB")

            if hasattr(frame, "convert"):
                # Only convert when necessary. LiveKit SDK v1.2.1 rejects same-format conversion.
                if frame_type != rtc.VideoBufferType.RGB24:
                    converted = frame.convert(rtc.VideoBufferType.RGB24)
                    ctype = getattr(converted, "type", None)
                    cw, ch = int(converted.width), int(converted.height)
                    cdata = bytes(converted.data)
                    expected = cw * ch * 3
                    if ctype != rtc.VideoBufferType.RGB24 or len(cdata) < expected:
                        self._log_encode_error("screen_share.encode_failed reason=bad_rgb24_conversion type=%s len=%s expected=%s", ctype, len(cdata), expected)
                        return None
                    return Image.frombytes("RGB", (cw, ch), cdata[:expected])

            if hasattr(frame, "to_ndarray"):
                import numpy as np  # noqa: F401
                arr = frame.to_ndarray(format="rgb24")
                return Image.fromarray(arr)
        except Exception as e:
            self._log_encode_error("screen_share.encode_failed reason=convert_error type=%s err=%s", frame_type, e)
            return None

        self._log_encode_error("screen_share.encode_failed reason=unsupported_frame_type type=%s", frame_type)
        return None

    def _encode_frame(self, frame: rtc.VideoFrame) -> dict | None:
        pil = self._frame_to_rgb(frame)
        if pil is None:
            return None
        try:
            if pil.mode != "RGB":
                pil = pil.convert("RGB")
            w, h = pil.size
            scale = min(self.max_width / max(1, w), self.max_height / max(1, h), 1.0)
            if scale < 1.0:
                pil = pil.resize((max(1, int(w * scale)), max(1, int(h * scale))))
            buf = io.BytesIO()
            pil.save(buf, format="JPEG", quality=self.jpeg_quality)
            data = buf.getvalue()
            if not data or not data.startswith(b"\xff\xd8\xff"):
                self._log_encode_error("screen_share.encode_failed reason=invalid_jpeg bytes=%s", len(data))
                return None
            b64 = base64.b64encode(data).decode("ascii")
            return {"b64": b64, "w": pil.size[0], "h": pil.size[1], "bytes": len(data)}
        except Exception as e:
            self._log_encode_error("screen_share.frame_encode_failed err=%s", e)
            return None
