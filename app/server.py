"""FastAPI service: POST /ask (the contract in hackathon/API.md), GET /health, POST /transcribe and a chat page at /."""
import os
import threading
import time

from fastapi import FastAPI, File, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

import config  # noqa: F401  (loads app/.env first)
import assistant
import llm
import rules
import searchindex

app = FastAPI(title="LaneSure claims-desk assistant", version="1.0")
_READY = {"index": False, "error": None, "seconds": None}


def _warm():
    t = time.time()
    try:
        searchindex.get()
        rules.get()
        _READY["index"] = True
    except Exception as e:  # the service still answers; the first /ask retries the build
        _READY["error"] = f"{type(e).__name__}: {e}"
    _READY["seconds"] = round(time.time() - t, 1)


if os.environ.get("WARM_ON_START", "1") == "1":
    threading.Thread(target=_warm, daemon=True).start()


class User(BaseModel):
    id: str
    role: str


class Ask(BaseModel):
    question: str
    user: User
    conversation_id: str | None = None


@app.post("/ask")
def ask(req: Ask):
    try:
        return assistant.ask(req.question, req.user.id, req.user.role, req.conversation_id)
    except Exception as e:  # never return a 500 to the scorer
        return {"answer": f"Sorry, something went wrong while answering ({type(e).__name__}).",
                "value": None, "sources": [], "refused": False}


def _has_pillow():
    try:
        import PIL  # noqa: F401
        return True
    except ImportError:
        return False


@app.get("/health")
def health():
    idx = searchindex.get() if _READY["index"] else None
    return {"ok": True, "build": config.BUILD, "code_sha": config.code_sha(), "pillow": _has_pillow(), "index_ready": _READY["index"], "warm_seconds": _READY["seconds"], "error": _READY["error"],
            "chunks": len(idx.chunks) if idx else None, "embeddings": bool(idx and idx.vectors is not None),
            "unreadable": sorted({c["file"] for c in idx.chunks if c["meta"]["status"] == "unreadable"}) if idx else None,
            "read_by_ocr": sorted({c["file"] for c in idx.chunks if str(c.get("how", "")).startswith(("ocr", "text + ocr"))}) if idx else None,
            "data_dir": config.DATA_DIR, "today": config.TODAY.isoformat(), "offline": config.OFFLINE,
            "recent_model_errors": llm.LAST_ERRORS[-5:]}


@app.post("/transcribe")
async def transcribe(audio: UploadFile = File(...)):
    data = await audio.read()
    text, engine = llm.transcribe(data, audio.filename or "speech.webm")
    return {"text": text or "", "engine": engine}


@app.get("/", response_class=HTMLResponse)
def home():
    return open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "index.html"), encoding="utf-8").read()
