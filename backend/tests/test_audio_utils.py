import wave, io
from app.audio.audio_utils import pcm16_to_wav_bytes


def test_pcm16_to_wav_bytes():
    pcm = b'\x00\x00' * 160
    wav = pcm16_to_wav_bytes(pcm, sample_rate=16000, channels=1)
    with wave.open(io.BytesIO(wav), 'rb') as wf:
        assert wf.getframerate() == 16000
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
