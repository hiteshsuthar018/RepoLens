"""FastAPI application factory, using an operator-selected snapshot only."""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .index import SourceIndex, demo_root
from .service import ask

log = logging.getLogger("repolens")


class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=500)


def create_app(index: SourceIndex | None = None) -> FastAPI:
    index = index if index is not None else SourceIndex.build(Path(os.getenv("REPOLENS_ROOT", str(demo_root()))))
    app = FastAPI(title="RepoLens", version="0.1.0",
                  description="Read-only, offline-first repository evidence explorer.")

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def ui() -> str:
        return (Path(__file__).parent / "web.html").read_text(encoding="utf-8")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "files": len(index.sources), "mode": "offline"}

    @app.get("/api/files")
    def files() -> list[dict]:
        return index.inventory()

    @app.get("/api/source")
    def source(path: str = Query(min_length=1, max_length=512), start: int = Query(ge=1),
               end: int = Query(ge=1)) -> dict:
        try:
            return index.read(path, start, end).as_dict()
        except ValueError:
            raise HTTPException(status_code=404, detail="Source span is not available") from None

    @app.post("/api/ask")
    def question(request: AskRequest) -> dict:
        started = time.monotonic()
        request_id = uuid4().hex
        result = ask(index, request.question.strip())
        # Never log repository excerpts or user questions.
        log.info("request_id=%s mode=%s status=%s citations=%d elapsed_ms=%.1f",
                 request_id, result["mode"], result["status"], len(result["citations"]),
                 (time.monotonic() - started) * 1000)
        return {"request_id": request_id, **result}

    return app
