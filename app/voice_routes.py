"""Voice API routes. Kept in their own file so main.py only needs two extra lines."""
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel

from . import voice

router = APIRouter()
MAX_AUDIO_BYTES = 10 * 1024 * 1024      # 10 MB is minutes of speech


@router.get("/voice/status")
def voice_status():
    """Tells the page whether speech-to-text / text-to-speech are available."""
    return voice.status()


@router.post("/stt")
async def speech_to_text(file: UploadFile = File(...)):
    """Upload a recording, get back {"text": "..."}."""
    data = await file.read()
    if not data:
        raise HTTPException(400, "Empty recording")
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "Recording too long (max 10 MB)")
    suffix = Path(file.filename or "speech.webm").suffix or ".webm"
    try:
        text = await run_in_threadpool(voice.transcribe, data, suffix)
    except voice.VoiceUnavailable as e:
        raise HTTPException(503, str(e))
    except Exception as e:
        raise HTTPException(500, f"Could not transcribe the recording: {e}")
    return {"text": text}


class TTSRequest(BaseModel):
    text: str


@router.post("/tts")
def text_to_speech(req: TTSRequest):
    """Send text, get back WAV audio. The page falls back to the browser's voice on 503."""
    if not req.text.strip():
        raise HTTPException(400, "Empty text")
    if len(req.text) > 5000:
        raise HTTPException(400, "Text too long")
    try:
        wav = voice.speak(req.text)
    except voice.VoiceUnavailable as e:
        raise HTTPException(503, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(500, f"Could not generate speech: {e}")
    return Response(content=wav, media_type="audio/wav")
