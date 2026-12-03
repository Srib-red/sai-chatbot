"""FastAPI app. Run with:  uvicorn app.main:app --reload"""
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config, db, rag, voice_routes

app = FastAPI(title="Sai Assist")
db.init_db()
app.include_router(voice_routes.router)
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class Profile(BaseModel):
    role: str = ""          # student / faculty / parent / visitor
    department: str = ""    # e.g. CSE
    year: str = ""          # e.g. 1


class ChatRequest(BaseModel):
    session_id: str
    message: str
    profile: Profile = Profile()


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health():
    try:
        n = rag._get_collection().count()
        return {"status": "ok", "records": n, "chat_model": config.CHAT_MODEL}
    except Exception as e:
        return {"status": "error", "detail": f"{e}. Did you run 'python ingest.py'?"}


@app.post("/chat")
def chat(req: ChatRequest):
    message = req.message.strip()
    if not message:
        raise HTTPException(400, "Empty message")
    if len(message) > 500:
        raise HTTPException(400, "Message too long (max 500 characters)")
    try:
        return rag.answer_question(message, req.profile.model_dump(), req.session_id)
    except Exception as e:
        raise HTTPException(500, f"Backend error: {e}")


@app.get("/history/{session_id}")
def history(session_id: str):
    return db.get_recent(session_id, 50)


@app.post("/clear/{session_id}")
def clear(session_id: str):
    db.clear_session(session_id)
    return {"cleared": True}


@app.post("/reload")
def reload_data():
    """Call after running ingest.py so the running server picks up new data."""
    rag.reset_cache()
    return {"reloaded": True}
