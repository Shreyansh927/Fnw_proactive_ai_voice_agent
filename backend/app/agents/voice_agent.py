from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import sys
import time
import uuid
from pathlib import Path
from typing import AsyncIterable

# Allow running as script: python backend/app/agents/voice_agent.py dev
ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv
from livekit import agents, rtc
from livekit.agents import Agent, AgentServer, AgentSession, ModelSettings, room_io
from livekit.agents._exceptions import APIConnectionError, APIStatusError
from livekit.agents.llm import ChatChunk, ChatContext, ImageContent
from livekit.plugins import openai, silero
from livekit.plugins.turn_detector.multilingual import MultilingualModel

from backend.app.agents.agent_instructions import VOICE_AGENT_INSTRUCTIONS
from backend.app.agents.language_manager import LanguageState
from backend.app.agents.proactive_manager import ProactiveManager
from backend.app.agents.sarvam_tts_plugin import SarvamTTS
from backend.app.agents.stream_events import now_ms, publish_data
from backend.app.agents.vision_manager import VisionManager
from backend.app.config import settings
from backend.app.conversation.memory import SessionMemoryStore
from backend.app.utils.logging import setup_logging

load_dotenv(ROOT / ".env")
load_dotenv()
setup_logging(settings.log_level)
logger = logging.getLogger(__name__)

server = AgentServer()
memory = SessionMemoryStore(settings.data_path / "conversations", max_turns=settings.session_memory_max_turns)


def _extract_retry_after(exc: Exception) -> float | None:
    """Best-effort extraction of provider Retry-After from exception/body/message."""
    candidates: list[Exception | BaseException | None] = [exc, getattr(exc, "__cause__", None), getattr(exc, "__context__", None)]
    for e in candidates:
        if e is None:
            continue
        body = getattr(e, "body", None)
        if isinstance(body, dict):
            msg = str(body.get("message") or body.get("error") or "")
            m = re.search(r"try again in\s*([0-9]+(?:\.[0-9]+)?)\s*(s|sec|secs|seconds)?", msg, re.I)
            if m:
                try:
                    return float(m.group(1))
                except Exception:
                    pass
        msg = str(e)
        m = re.search(r"retry[- ]after[:=\s]+([0-9]+(?:\.[0-9]+)?)", msg, re.I)
        if m:
            try:
                return float(m.group(1))
            except Exception:
                pass
        m = re.search(r"try again in\s*([0-9]+(?:\.[0-9]+)?)\s*(s|sec|secs|seconds)?", msg, re.I)
        if m:
            try:
                return float(m.group(1))
            except Exception:
                pass
    return None


def _is_rate_limit_error(exc: Exception) -> bool:
    if isinstance(exc, APIStatusError):
        return getattr(exc, "status_code", None) == 429
    if isinstance(exc, APIConnectionError):
        cause = getattr(exc, "__cause__", None)
        if isinstance(cause, APIStatusError):
            return getattr(cause, "status_code", None) == 429
        msg = str(exc)
        if "429" in msg or "rate limit" in msg.lower():
            return True
    msg = str(exc).lower()
    return "429" in msg or "rate limit" in msg


def _status_code_from_exc(exc: Exception) -> int | None:
    if isinstance(exc, APIStatusError):
        return getattr(exc, "status_code", None)
    cause = getattr(exc, "__cause__", None)
    if isinstance(cause, APIStatusError):
        return getattr(cause, "status_code", None)
    m = re.search(r"\b(4\d\d|5\d\d)\b", str(exc))
    if m:
        try:
            return int(m.group(1))
        except Exception:
            return None
    return None


class ProactiveVoiceAgent(Agent):
    def __init__(self, proactive: ProactiveManager, session_id: str, room: rtc.Room, vision: VisionManager, language: LanguageState):
        super().__init__(instructions=VOICE_AGENT_INSTRUCTIONS)
        self.proactive = proactive
        self.session_id = session_id
        self.room = room
        self.vision = vision
        self.language = language
        self._current_response_id: str | None = None
        self._response_seq = 0
        self._llm_lock = asyncio.Lock()
        self._active_llm_utterance: str | None = None

    async def on_enter(self) -> None:
        if self.proactive.state.enabled:
            self.session.generate_reply(instructions="Greet the user warmly and briefly ask how you can help.")
        else:
            self.session.generate_reply(instructions="Greet the user briefly and ask how you can help.")

    def _new_response_id(self) -> str:
        self._current_response_id = f"resp-{uuid.uuid4().hex[:12]}"
        self._response_seq = 0
        return self._current_response_id

    async def _publish(self, payload: dict) -> None:
        payload.setdefault("conversation_id", self.session_id)
        payload.setdefault("timestamp", now_ms())
        try:
            await publish_data(self.room, payload, topic="agent-events")
        except Exception:
            logger.exception("failed_to_publish_event type=%s session_id=%s", payload.get("type"), self.session_id)

    def _is_screen_question(self, text: str) -> bool:
        t = (text or "").lower()
        if not t:
            return False
        keywords = ("screen", "see my screen", "on my screen", "what do you see", "looking at my screen", "error", "window", "tab", "button", "code", "ui", "page", "स्क्रीन", "देखो", "दिख")
        return any(k in t for k in keywords)

    def _last_user_utterance(self, chat_ctx: ChatContext) -> tuple[str, str | None]:
        for item in reversed(chat_ctx.items):
            if getattr(item, "role", None) == "user":
                content = getattr(item, "content", None)
                if isinstance(content, list):
                    text = " ".join(x for x in content if isinstance(x, str)).strip()
                elif isinstance(content, str):
                    text = content.strip()
                else:
                    text = str(content or "").strip()
                item_id = getattr(item, "id", None)
                return text, str(item_id) if item_id else None
        return "", None

    async def llm_node(self, chat_ctx: ChatContext, tools: list, model_settings: ModelSettings):
        """Custom LLM node: streams deltas to frontend, injects fresh screen frames when active."""
        last_user_text, utterance_id = self._last_user_utterance(chat_ctx)
        # Prevent duplicate concurrent LLM generations for the same utterance.
        if utterance_id and self._active_llm_utterance == utterance_id and self._llm_lock.locked():
            logger.info("[LLM] Duplicate request suppressed session_id=%s utterance_id=%s", self.session_id, utterance_id)
            return

        async with self._llm_lock:
            self._active_llm_utterance = utterance_id
            response_id = self._new_response_id()
            logger.info(
                "[LLM] Request started session_id=%s utterance_id=%s response_id=%s chars=%s",
                self.session_id, utterance_id, response_id, len(last_user_text),
            )
            await self._publish({"type": "assistant_response_started", "response_id": response_id, "event_type": "assistant_response_started", "is_final": False, "utterance_id": utterance_id})

            req_ctx = chat_ctx.copy()
            full_text = []
            first = True
            status_code: int | None = None
            try:
                frames = self.vision.get_latest_frames(1, max_age_s=10.0)
                asks_screen = self._is_screen_question(last_user_text)
                target_lang = self.language.response_language()
                req_ctx.add_message(
                    role="system",
                    content=(
                        f"Response language preference: {target_lang}. "
                        "Reply in the same language as the user's latest message by default; "
                        "support Hindi, English, and natural Hinglish. Preserve technical terms in English when useful. "
                        "Do not translate unnecessarily."
                    ),
                )
                frame_attached = False
                if frames and last_user_text and (asks_screen or self.vision.active):
                    frame = frames[0]
                    img = ImageContent(image=f"data:image/jpeg;base64,{frame.b64_jpeg}", inference_detail="high")
                    req_ctx.add_message(
                        role="user",
                        content=[
                            "[Current screen frame attached from active screen share. Use it only for visible screen content; if unclear, say so.] "
                            f"User question: {last_user_text}",
                            img,
                        ],
                    )
                    frame_attached = True
                    logger.info(
                        "[LLM] Screen frame attached session_id=%s response_id=%s age_ms=%s size=%sx%s",
                        self.session_id, response_id, int((time.time() - frame.timestamp) * 1000), frame.width, frame.height,
                    )
                elif asks_screen and not frames:
                    logger.warning("[LLM] Screen frame missing session_id=%s response_id=%s vision_active=%s", self.session_id, response_id, self.vision.active)
                    req_ctx.add_message(
                        role="system",
                        content="Screen sharing is not active or no fresh screen frame is available. If the user asks about screen content, clearly say you cannot see their screen right now and ask them to share/re-share it. Do not fabricate screen details.",
                    )

                llm = self.llm or self.session.llm
                if llm is None:
                    raise RuntimeError("No LLM configured")
                logger.info(
                    "[LLM] Dispatch session_id=%s utterance_id=%s response_id=%s asks_screen=%s frame_attached=%s lang=%s",
                    self.session_id, utterance_id, response_id, asks_screen, frame_attached, target_lang,
                )

                max_attempts = max(1, int(settings.llm_rate_limit_max_retries))
                base_delay = max(0.5, float(settings.llm_rate_limit_base_delay_seconds))
                max_delay = max(base_delay, float(settings.llm_rate_limit_max_delay_seconds))
                attempt = 0
                yielded_any = False
                while True:
                    attempt += 1
                    try:
                        logger.info(
                            "[LLM] Request initiated session_id=%s utterance_id=%s response_id=%s attempt=%s/%s",
                            self.session_id, utterance_id, response_id, attempt, max_attempts,
                        )
                        stream = llm.chat(chat_ctx=req_ctx, tools=tools)
                        async for chunk in stream:
                            delta = getattr(chunk, "delta", None)
                            content = getattr(delta, "content", None) if delta else None
                            if content:
                                if first:
                                    logger.info("[LLM] First text delta session_id=%s response_id=%s attempt=%s", self.session_id, response_id, attempt)
                                    first = False
                                yielded_any = True
                                self._response_seq += 1
                                full_text.append(content)
                                await self._publish({
                                    "type": "assistant_text_delta",
                                    "event_type": "assistant_text_delta",
                                    "response_id": response_id,
                                    "sequence_number": self._response_seq,
                                    "text_delta": content,
                                    "is_final": False,
                                })
                                yield content
                        break
                    except Exception as e:
                        status = _status_code_from_exc(e)
                        retryable = _is_rate_limit_error(e)
                        retry_after = _extract_retry_after(e) if retryable else None
                        logger.warning(
                            "[LLM] Request failed session_id=%s utterance_id=%s response_id=%s attempt=%s/%s status=%s retryable=%s retry_after=%s yielded_any=%s err=%s",
                            self.session_id, utterance_id, response_id, attempt, max_attempts, status, retryable, retry_after, yielded_any, e,
                        )
                        # Only retry if no partial content was emitted to avoid duplicate assistant text.
                        if (not retryable) or attempt >= max_attempts or yielded_any:
                            raise
                        delay = retry_after if retry_after is not None else min(max_delay, base_delay * (2 ** (attempt - 1)))
                        delay = min(max_delay, max(0.5, float(delay)))
                        delay = delay * (0.8 + random.random() * 0.4)
                        await self._publish({
                            "type": "assistant_response_error",
                            "event_type": "assistant_response_error",
                            "response_id": response_id,
                            "is_final": False,
                            "retrying": True,
                            "status_code": status,
                            "retry_after_s": round(delay, 2),
                            "text": f"Rate limited by provider (429). Retrying in {int(round(delay))}s...",
                        })
                        logger.info(
                            "[LLM] Retrying session_id=%s utterance_id=%s response_id=%s in %.2fs status=%s",
                            self.session_id, utterance_id, response_id, delay, status,
                        )
                        await asyncio.sleep(delay)
                final_text = "".join(full_text).strip()
                logger.info(
                    "[LLM] Response completed session_id=%s utterance_id=%s response_id=%s chunks=%s chars=%s lang=%s",
                    self.session_id, utterance_id, response_id, self._response_seq, len(final_text), target_lang,
                )
                await self._publish({
                    "type": "assistant_response_completed",
                    "event_type": "assistant_response_completed",
                    "response_id": response_id,
                    "sequence_number": self._response_seq,
                    "text_delta": "",
                    "text": final_text,
                    "is_final": True,
                })
                try:
                    memory.add_message(self.session_id, "assistant", final_text)
                except Exception:
                    logger.exception("[LLM] Failed to persist assistant message session_id=%s response_id=%s", self.session_id, response_id)
            except asyncio.CancelledError:
                logger.info("[LLM] Response cancelled session_id=%s response_id=%s", self.session_id, response_id)
                await self._publish({"type": "assistant_response_error", "response_id": response_id, "text": "[cancelled]", "is_final": True})
                raise
            except Exception as e:
                status_code = _status_code_from_exc(e)
                retry_after = _extract_retry_after(e)
                logger.exception(
                    "[LLM] Request failed session_id=%s utterance_id=%s response_id=%s status=%s retry_after=%s",
                    self.session_id, utterance_id, response_id, status_code, retry_after,
                )
                if status_code == 429:
                    msg = "The speech service is rate limited (429). Please wait and try again; your last message was preserved."
                    if retry_after:
                        msg = f"The speech service is rate limited (429). Try again in about {int(round(retry_after))} seconds. Your last message was preserved."
                else:
                    msg = "Sorry, I had trouble generating a response. Your last message was preserved."
                await self._publish({
                    "type": "assistant_response_error",
                    "response_id": response_id,
                    "text": msg,
                    "is_final": True,
                    "status_code": status_code,
                    "retry_after_s": retry_after,
                })
                yield msg
            finally:
                if self._active_llm_utterance == utterance_id:
                    self._active_llm_utterance = None


@server.rtc_session(agent_name=settings.livekit_agent_name)
async def entrypoint(ctx: agents.JobContext):
    ctx.log_context_fields = {"room": ctx.room.name}
    session_id = ctx.room.name
    proactive = ProactiveManager(
        enabled=settings.proactive_mode,
        silence_seconds=settings.proactive_silence_seconds,
        cooldown_seconds=settings.proactive_cooldown_seconds,
        max_messages=settings.max_proactive_messages,
    )
    vision = VisionManager(
        max_width=settings.screen_frame_max_width,
        max_height=settings.screen_frame_max_height,
        jpeg_quality=settings.screen_frame_jpeg_quality,
        max_frames=settings.screen_frame_max_frames,
        min_interval_s=settings.screen_frame_min_interval_s,
    )

    if not settings.electronhub_api_key:
        logger.warning("ELECTRONHUB_API_KEY not set; Qwen reasoning will fail.")
    if not settings.sarvam_api_key:
        logger.warning("SARVAM_API_KEY not set; TTS will fail.")

    llm = openai.LLM(
        model=settings.electronhub_model,
        base_url=settings.electronhub_base_url,
        api_key=settings.electronhub_api_key or "missing",
        temperature=0.7,
        max_retries=0,  # app-level retry handles 429 with Retry-After awareness
    )

    language_state = LanguageState(
        default_language=settings.default_language,
        supported_languages=settings.supported_language_set,
        enable_code_switching=settings.enable_code_switching,
    )

    def _resolve_tts_language(_text: str):
        lang = language_state.response_language()
        mapping = settings.tts_language_map_dict
        code = mapping.get(lang) or language_state.tts_language_code() or settings.sarvam_tts_language
        # If user explicitly selected auto default_tts_language, keep resolved code; config map still applies.
        if settings.default_tts_language and settings.default_tts_language.lower() not in {"auto", ""}:
            code = settings.default_tts_language
        logger.info("tts.language_selected session_id=%s lang=%s code=%s", session_id, lang, code)
        return code, {}

    tts = SarvamTTS(
        api_key=settings.sarvam_api_key or "missing",
        base_url=settings.sarvam_base_url,
        model=settings.sarvam_tts_model,
        speaker=settings.sarvam_tts_speaker,
        language_code=settings.sarvam_tts_language,
        sample_rate=settings.sarvam_tts_sample_rate,
        codec=settings.sarvam_tts_codec,
        bitrate=settings.sarvam_tts_bitrate,
    )
    tts.set_language_resolver(_resolve_tts_language)

    # STT: enable multilingual auto-detection by default; preserve env override.
    stt_model = settings.stt_model
    stt_language = settings.stt_language
    if stt_language and stt_language.lower() != "auto":
        stt = stt_model
        try:
            from livekit.agents import inference
            stt = inference.STT(model=stt_model, language=stt_language)
        except Exception:
            logger.warning("stt.language_override_failed model=%s language=%s", stt_model, stt_language)
    else:
        stt = stt_model

    logger.info(
        "[STT] Session STT configured session_id=%s model=%s language=%s default_language=%s supported=%s",
        session_id, stt_model, stt_language, settings.default_language, sorted(settings.supported_language_set),
    )

    session = AgentSession(
        stt=stt,
        llm=llm,
        tts=tts,
        vad=silero.VAD.load(),
        turn_detection=MultilingualModel(),
    )

    def _is_screen_share_track(track: rtc.Track, publication: rtc.TrackPublication | None) -> bool:
        kind = getattr(track, "kind", None)
        source = getattr(publication, "source", None) if publication else None
        name = (getattr(publication, "name", "") or "").lower() if publication else ""
        is_video = kind == rtc.TrackKind.KIND_VIDEO
        is_screen = source == rtc.TrackSource.SOURCE_SCREENSHARE or "screen" in name
        return bool(is_video and is_screen)

    async def _subscribe_screen_share(track: rtc.Track, publication: rtc.TrackPublication | None, participant: rtc.RemoteParticipant) -> None:
        kind = getattr(track, "kind", None)
        source = getattr(publication, "source", None) if publication else None
        logger.info(
            "screen_share.track_subscribed participant=%s kind=%s source=%s track_sid=%s pub_name=%s",
            participant.identity, kind, source, getattr(track, "sid", None), getattr(publication, "name", None) if publication else None,
        )
        if not _is_screen_share_track(track, publication):
            return
        await vision.start_from_track(track, participant.identity)
        logger.info("screen_share.subscribed participant=%s track_sid=%s", participant.identity, getattr(track, "sid", None))
        await publish_data(ctx.room, {"type": "screen_share_status", "text": "agent subscribed to screen share", "timestamp": now_ms(), "conversation_id": session_id}, topic="agent-events")

    # Screen share subscription
    @ctx.room.on("track_subscribed")
    def _on_track_subscribed(track: rtc.Track, publication: rtc.TrackPublication, participant: rtc.RemoteParticipant):
        try:
            asyncio.create_task(_subscribe_screen_share(track, publication, participant))
        except Exception:
            logger.exception("screen_share.track_subscribe_handler_failed")

    @ctx.room.on("track_published")
    def _on_track_published(publication: rtc.RemoteTrackPublication, participant: rtc.RemoteParticipant):
        try:
            source = getattr(publication, "source", None)
            name = (getattr(publication, "name", "") or "").lower()
            is_screen = source == rtc.TrackSource.SOURCE_SCREENSHARE or "screen" in name
            logger.info("screen_share.track_published participant=%s source=%s subscribed=%s track_sid=%s", participant.identity, source, getattr(publication, "subscribed", None), getattr(publication, "sid", None))
            if not is_screen:
                return
            if not getattr(publication, "subscribed", False):
                publication.set_subscribed(True)
                logger.info("screen_share.requested_subscription participant=%s track_sid=%s", participant.identity, getattr(publication, "sid", None))
            track = getattr(publication, "track", None)
            if track is not None:
                asyncio.create_task(_subscribe_screen_share(track, publication, participant))
        except Exception:
            logger.exception("screen_share.track_publish_handler_failed")

    @ctx.room.on("track_unsubscribed")
    def _on_track_unsubscribed(track: rtc.Track, publication: rtc.TrackPublication, participant: rtc.RemoteParticipant):
        try:
            source = getattr(publication, "source", None)
            if source == rtc.TrackSource.SOURCE_SCREENSHARE or "screen" in (publication.name or "").lower():
                logger.info("screen_share.track_unsubscribed participant=%s track_sid=%s", participant.identity, getattr(track, "sid", None))
                asyncio.create_task(vision.clear())
                asyncio.create_task(publish_data(ctx.room, {"type": "screen_share_status", "text": "screen share stopped", "timestamp": now_ms(), "conversation_id": session_id}, topic="agent-events"))
        except Exception:
            logger.exception("screen_share.track_unsubscribe_handler_failed")

    @ctx.room.on("track_unpublished")
    def _on_track_unpublished(publication: rtc.RemoteTrackPublication, participant: rtc.RemoteParticipant):
        try:
            source = getattr(publication, "source", None)
            if source == rtc.TrackSource.SOURCE_SCREENSHARE or "screen" in (getattr(publication, "name", "") or "").lower():
                logger.info("screen_share.track_unpublished participant=%s track_sid=%s", participant.identity, getattr(publication, "sid", None))
                asyncio.create_task(vision.clear())
                asyncio.create_task(publish_data(ctx.room, {"type": "screen_share_status", "text": "screen share unpublished", "timestamp": now_ms(), "conversation_id": session_id}, topic="agent-events"))
        except Exception:
            logger.exception("screen_share.track_unpublish_handler_failed")

    seen_user_finals: set[str] = set()
    committed_user_finals: set[str] = set()  # utterance-id dedupe for reconnect/repeat delivery
    interim_seen: dict[str, float] = {}
    active_user_utt: dict[str, str | float | None] = {"id": None, "last_ts": 0.0}

    @session.on("user_input_transcribed")
    def _on_user_transcript(ev):
        transcript = (getattr(ev, "transcript", "") or "").strip()
        is_final = bool(getattr(ev, "is_final", False))
        raw_utt_id = getattr(ev, "item_id", None)
        stt_language = getattr(ev, "language", None)
        if not transcript:
            return

        now = time.time()
        last_ts = float(active_user_utt.get("last_ts") or 0.0)
        # Reuse active utterance id for continuity when STT emits unstable/missing item_ids.
        # If there has been a long gap, treat as new utterance.
        if raw_utt_id:
            utterance_id = str(raw_utt_id)
        elif active_user_utt.get("id") and (now - last_ts) < 8.0:
            utterance_id = str(active_user_utt["id"])
        else:
            utterance_id = f"utt-{int(now * 1000)}"

        if utterance_id in committed_user_finals:
            logger.info("[STT] Ignoring event for already committed utterance session_id=%s utterance_id=%s final=%s", session_id, utterance_id, is_final)
            return

        if not is_final:
            active_user_utt["id"] = utterance_id
            active_user_utt["last_ts"] = now
            key = f"{utterance_id}:{transcript}"
            if interim_seen.get(key) and now - interim_seen[key] < 0.5:
                return
            interim_seen[key] = now
            if len(interim_seen) > 500:
                cutoff = now - 30.0
                for k, ts in list(interim_seen.items()):
                    if ts < cutoff:
                        interim_seen.pop(k, None)
            logger.info(
                "[STT] Interim transcript received session_id=%s utterance_id=%s stt_lang=%s chars=%s text=%r",
                session_id, utterance_id, stt_language, len(transcript), transcript[:120],
            )
        else:
            if active_user_utt.get("id") and (now - last_ts) < 8.0 and str(active_user_utt.get("id")).startswith('utt-') and str(utterance_id).startswith('item_'):
                pass  # keep active stable id if we generated utt-*
            if active_user_utt.get("id") and (now - last_ts) < 8.0 and utterance_id != str(active_user_utt.get("id")):
                # prefer active id to avoid split duplicates
                utterance_id = str(active_user_utt["id"])
            active_user_utt["id"] = None
            active_user_utt["last_ts"] = 0.0

        resolved_lang = language_state.note_user_utterance(transcript, stt_language=str(stt_language) if stt_language else None)
        if is_final:
            fin_key = f"{utterance_id}:{transcript}"
            if utterance_id in committed_user_finals or fin_key in seen_user_finals:
                logger.info("[STT] Duplicate final transcript ignored session_id=%s utterance_id=%s", session_id, utterance_id)
                return
            committed_user_finals.add(utterance_id)
            seen_user_finals.add(fin_key)
            memory.add_message(session_id, "user", transcript)
            proactive.note_user_activity()
            logger.info(
                "[STT] Final transcript received session_id=%s utterance_id=%s stt_lang=%s detected_lang=%s chars=%s text=%r",
                session_id, utterance_id, stt_language, resolved_lang, len(transcript), transcript[:200],
            )
            logger.info("[STT] Final utterance committed session_id=%s utterance_id=%s", session_id, utterance_id)

        payload = {
            "type": "transcript",
            "event_type": "user_transcript",
            "role": "user",
            "text": transcript,
            "is_final": is_final,
            "utterance_id": utterance_id,
            "language": resolved_lang,
            "stt_language": str(stt_language) if stt_language else None,
            "conversation_id": session_id,
            "timestamp": now_ms(),
        }
        try:
            asyncio.create_task(publish_data(ctx.room, payload, topic="agent-events"))
            logger.info("[STT] Transcript published role=user final=%s session_id=%s utterance_id=%s lang=%s", is_final, session_id, utterance_id, resolved_lang)
        except Exception:
            logger.exception("[STT] Transcript publish failed session_id=%s utterance_id=%s", session_id, utterance_id)

    @session.on("agent_state_changed")
    def _on_agent_state(ev):
        new_state = str(getattr(ev, "new_state", "")).lower()
        proactive.note_assistant_speaking(new_state == "speaking")
        logger.info("agent.state_changed old=%s new=%s session_id=%s", getattr(ev, "old_state", None), getattr(ev, "new_state", None), session_id)

    @session.on("user_state_changed")
    def _on_user_state(ev):
        state = str(getattr(ev, "new_state", "")).lower()
        if state == "speaking":
            proactive.note_user_activity()
        elif state in {"listening", "away"}:
            proactive.note_user_idle()

    @session.on("speech_created")
    def _on_speech_created(ev):
        logger.info("tts.speech_created handle=%s session_id=%s", getattr(ev, "speech_handle", None), session_id)

    stop_event = asyncio.Event()

    @ctx.room.on("disconnected")
    def _on_room_disconnected(*_args):
        stop_event.set()

    async def proactive_loop() -> None:
        try:
            while not stop_event.is_set() and ctx.room.isconnected():
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=1.0)
                    break
                except asyncio.TimeoutError:
                    pass
                if stop_event.is_set() or not ctx.room.isconnected():
                    break
                if proactive.can_speak():
                    try:
                        proactive.mark_spoken()
                        session.generate_reply(instructions=proactive.build_prompt())
                    except Exception:
                        logger.exception("Proactive speak failed")
        except asyncio.CancelledError:
            logger.info("Proactive loop cancelled for room %s", ctx.room.name)
            raise
        except Exception:
            logger.exception("Unhandled error in proactive loop for room %s", ctx.room.name)

    agent = ProactiveVoiceAgent(proactive, session_id, ctx.room, vision, language_state)

    await session.start(
        agent=agent,
        room=ctx.room,
        room_options=room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(),
            video_input=True,
            audio_output=room_io.AudioOutputOptions(),
            text_output=False,  # avoid duplicate transcript pathways; we publish canonical agent-events
        ),
    )

    proactive_task = asyncio.create_task(proactive_loop(), name=f"proactive-loop-{ctx.room.name}")

    def _on_proactive_done(task: asyncio.Task) -> None:
        if task.cancelled():
            return
        exc = task.exception()
        if exc:
            logger.error("Proactive task crashed for room %s: %s", ctx.room.name, exc, exc_info=exc)

    proactive_task.add_done_callback(_on_proactive_done)

    async def _shutdown(_reason: str = "") -> None:
        stop_event.set()
        if not proactive_task.done():
            proactive_task.cancel()
            try:
                await proactive_task
            except asyncio.CancelledError:
                pass
            except Exception:
                logger.exception("Error awaiting proactive task shutdown for room %s", ctx.room.name)
        try:
            await vision.stop()
        except Exception:
            logger.exception("vision shutdown failed")

    ctx.add_shutdown_callback(_shutdown)

    try:
        await ctx.connect()
    finally:
        await _shutdown("job_finished")


if __name__ == "__main__":
    agents.cli.run_app(server)
