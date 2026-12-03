from app.agents.language_manager import LanguageState, detect_script_language


def test_detect_hindi_devanagari():
    assert detect_script_language("मुझे Python में एक API बनानी है।") == "mixed" or detect_script_language("मुझे एपीआई बनानी है।") == "hi"


def test_detect_english():
    assert detect_script_language("Can you explain how this API works?") == "en"


def test_detect_hinglish_roman():
    assert detect_script_language("Yaar mujhe ye error samjha do, why is this happening?") == "mixed"


def test_language_state_explicit_switch():
    s = LanguageState(default_language="auto", supported_languages={"en", "hi"}, enable_code_switching=True)
    assert s.note_user_utterance("अब English में explain करो।", stt_language="hi") == "en"
    assert s.response_language() == "en"


def test_language_state_hindi_response_default():
    s = LanguageState(default_language="auto", supported_languages={"en", "hi"}, enable_code_switching=True)
    lang = s.note_user_utterance("मुझे Python में एक API बनानी है।", stt_language="hi")
    assert lang in {"hi", "mixed"}
    assert s.tts_language_code() in {"hi-IN", "en-IN"}


def test_language_state_english():
    s = LanguageState(default_language="auto", supported_languages={"en", "hi"}, enable_code_switching=True)
    assert s.note_user_utterance("Can you explain how this API works?", stt_language="en") == "en"
    assert s.tts_language_code() == "en-IN"
