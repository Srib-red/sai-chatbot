"""Speech-to-text (faster-whisper) and text-to-speech (Piper).

Both models are loaded lazily on first use, so the server starts instantly and
the chat keeps working even if voice is not installed.

Settings can be changed with environment variables, no code edit needed:
    SAI_WHISPER_MODEL   tiny.en | base.en (default) | small.en   (bigger = more accurate, slower)
    SAI_PIPER_VOICE     path to a Piper .onnx voice file
"""
import importlib.util
import io
import os
import re
import tempfile
import threading
import wave
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
WHISPER_MODEL = os.environ.get("SAI_WHISPER_MODEL", "base.en")
WHISPER_COMPUTE = os.environ.get("SAI_WHISPER_COMPUTE", "int8")      # int8 = fast on CPU
PIPER_VOICE = Path(os.environ.get("SAI_PIPER_VOICE", BASE_DIR / "voices" / "en_US-lessac-medium.onnx"))

# Hint words so Whisper spells university vocabulary correctly.
WHISPER_PROMPT = ("Sai University campus questions: SCDS, SOL, SOB, SAS, SOT, SOAI, semester, "
                  "end semester exam timetable, hostel, bonafide certificate, scholarship, dean.")

MAX_SPEECH_CHARS = 700            # long answers are shortened when spoken (full text stays on screen)
ALLOWED_SUFFIXES = {".webm", ".wav", ".ogg", ".mp3", ".m4a", ".mp4"}

_lock = threading.Lock()
_whisper = None
_piper = None


class VoiceUnavailable(Exception):
    """Voice feature is not installed / model missing. The message is shown to the user."""


def status() -> dict:
    """Cheap check (does not load any model)."""
    return {
        "stt": importlib.util.find_spec("faster_whisper") is not None,
        "tts": importlib.util.find_spec("piper") is not None and PIPER_VOICE.exists(),
        "whisper_model": WHISPER_MODEL,
        "piper_voice": PIPER_VOICE.name,
    }


# --------------------------------------------------------------- speech -> text
def _get_whisper():
    global _whisper
    if _whisper is None:
        if importlib.util.find_spec("faster_whisper") is None:
            raise VoiceUnavailable("faster-whisper is not installed. Run: pip install faster-whisper python-multipart")
        from faster_whisper import WhisperModel
        try:
            _whisper = WhisperModel(WHISPER_MODEL, device="cpu", compute_type=WHISPER_COMPUTE)
        except Exception as e:
            raise VoiceUnavailable(
                f"Could not load the Whisper model '{WHISPER_MODEL}'. The first run needs internet to "
                f"download it (about 150 MB). Details: {e}")
    return _whisper


def transcribe(audio: bytes, suffix: str = ".webm") -> str:
    """Return the text spoken in `audio` (bytes of a webm/wav/mp3... recording)."""
    suffix = suffix.lower() if suffix.lower() in ALLOWED_SUFFIXES else ".webm"
    with _lock:
        model = _get_whisper()
        # write to a closed temp file first: Windows cannot reopen a still-open temp file
        fd, path = tempfile.mkstemp(suffix=suffix)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(audio)
            segments, _info = model.transcribe(
                path, language="en", beam_size=1, vad_filter=True, initial_prompt=WHISPER_PROMPT)
            text = " ".join(seg.text.strip() for seg in segments).strip()
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
    return text


# --------------------------------------------------------------- text -> speech
def _get_piper():
    global _piper
    if _piper is None:
        if importlib.util.find_spec("piper") is None:
            raise VoiceUnavailable("Piper is not installed. Run: pip install piper-tts")
        if not PIPER_VOICE.exists():
            raise VoiceUnavailable(
                f"Piper voice file not found: {PIPER_VOICE}. "
                "Run: python -m piper.download_voices en_US-lessac-medium --download-dir voices")
        from piper import PiperVoice
        try:
            _piper = PiperVoice.load(str(PIPER_VOICE))
        except Exception as e:
            raise VoiceUnavailable(f"Could not load the Piper voice: {e}")
    return _piper


def clean_for_speech(text: str) -> str:
    """Make an on-screen answer pleasant to hear: no bullets, no subject codes, not too long."""
    t = text
    t = re.sub(r"\((?=[^)]*\d)[A-Z0-9 /]{3,}\)", "", t)       # subject codes like (CDS301), (05BBA303 / 05COA303)
    t = re.sub(r"^\s*[-•*]\s*", "", t, flags=re.M)             # bullet markers
    t = re.sub(r"[*_`#>]", "", t)                              # markdown characters
    t = t.replace("&", " and ").replace(";", ".").replace("\n", ". ")
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"(\.\s*){2,}", ". ", t).replace(" .", ".").strip()
    if len(t) > MAX_SPEECH_CHARS:
        cut = t[:MAX_SPEECH_CHARS]
        end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
        t = (cut[:end + 1] if end > 200 else cut) + " The rest is on screen."
    return t


def speak(text: str) -> bytes:
    """Return WAV audio (bytes) of `text` spoken by Piper."""
    spoken = clean_for_speech(text)
    if not spoken:
        raise ValueError("Nothing to speak")
    with _lock:
        voice = _get_piper()
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            if hasattr(voice, "synthesize_wav"):       # piper-tts 1.3 and newer
                voice.synthesize_wav(spoken, wf)
            else:                                      # piper-tts 1.2
                voice.synthesize(spoken, wf)
    return buf.getvalue()
