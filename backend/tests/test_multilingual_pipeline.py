from app.agents.language_manager import LanguageState
from app.agents.sarvam_tts_plugin import SarvamTTS
from livekit.agents.llm import ChatContext, ImageContent
from livekit.agents.llm._provider_format import openai as openai_fmt


def test_tts_language_resolver_selects_hindi():
    tts = SarvamTTS(api_key="k")
    state = LanguageState(default_language="auto", supported_languages={"en", "hi"}, enable_code_switching=True)
    state.note_user_utterance("मुझे मदद चाहिए", stt_language="hi")
    tts.set_language_resolver(lambda _t: (state.tts_language_code(), {}))
    code, _ = tts._language_resolver("hello")
    assert code == "hi-IN"


def test_screen_frame_attachment_preserved_with_multilingual_text():
    ctx = ChatContext()
    ctx.add_message(role="user", content=["स्क्रीन पर क्या दिख रहा है?", ImageContent(image="data:image/jpeg;base64,/9j/4AAQ", inference_detail="high")])
    msgs, _ = openai_fmt.to_chat_ctx(ctx)
    parts = msgs[0]["content"]
    assert any(p.get("type") == "text" and "स्क्रीन" in p.get("text", "") for p in parts)
    assert any(p.get("type") == "image_url" and p["image_url"]["url"].startswith("data:image/jpeg;base64,") for p in parts)
