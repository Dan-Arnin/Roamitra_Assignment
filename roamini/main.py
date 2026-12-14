"""Web server. In production PHP stays the front door; here FastAPI plays that part.

Run: python -m uvicorn roamini.main:app --port 8000
"""
import time
from collections import defaultdict, deque

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config
from .pipeline import Pipeline

WEB = config.ROOT / "web"
PER_MINUTE = 20

app = FastAPI(title="Roamini prototype", docs_url=None, redoc_url=None)
bot = Pipeline()
recent: dict[str, deque] = defaultdict(deque)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=config.MAX_MESSAGE_CHARS)
    session_id: str | None = Field(default=None, max_length=64)
    client_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9-]{16,64}$")
    remember: bool = False


@app.post("/api/chat")
async def chat(body: ChatIn, request: Request):
    hits, now = recent[request.client.host if request.client else "?"], time.monotonic()
    while hits and now - hits[0] > 60:
        hits.popleft()
    if len(hits) >= PER_MINUTE:
        raise HTTPException(429, "Too many messages. Please wait a minute.")
    hits.append(now)
    return await bot.handle(body.message, body.session_id, body.client_id, body.remember)


@app.get("/api/health")
def health():
    return {"ok": True, "model": bot.llm.small_model if bot.llm.available else "rules (no API key)"}


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


app.mount("/static", StaticFiles(directory=WEB), name="static")
