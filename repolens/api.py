"""FastAPI application factory, using an operator-selected snapshot only."""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, StringConstraints
from starlette.types import ASGIApp, Receive, Scope, Send

from .index import SourceIndex, demo_root
from .service import ask

log = logging.getLogger("repolens")
MAX_ASK_BODY_BYTES = 8192


class AskBodyLimitMiddleware:
    """Bound POST request bytes before JSON or schema parsing.

    Do not trust Content-Length alone: ASGI can deliver chunked requests or
    requests without a declared length. The replayed body is at most 8 KiB.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # The MVP's only body-consuming endpoint uses POST. Limit all POSTs,
        # including when the app is mounted under a path prefix.
        if scope["type"] != "http" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return

        async def reject(status: int, detail: str) -> None:
            await JSONResponse({"detail": detail}, status_code=status)(scope, receive, send)

        lengths = [value for name, value in scope.get("headers", [])
                   if name.lower() == b"content-length"]
        declared = None
        if lengths:
            if len(lengths) != 1 or not lengths[0].isdigit():
                await reject(400, "Invalid Content-Length")
                return
            digits = lengths[0].lstrip(b"0") or b"0"
            if (len(digits) > len(str(MAX_ASK_BODY_BYTES)) or
                    int(digits) > MAX_ASK_BODY_BYTES):
                await reject(413, "Request body exceeds 8192 bytes")
                return
            declared = int(digits)

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return  # No downstream processing on an incomplete request.
            chunk = message.get("body", b"")
            if len(chunk) > MAX_ASK_BODY_BYTES - len(body):
                await reject(413, "Request body exceeds 8192 bytes")
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break

        if declared is not None and declared != len(body):
            await reject(400, "Content-Length does not match body size")
            return

        buffered = bytes(body)
        pending = True

        async def receive_buffered():
            nonlocal pending
            if pending:
                pending = False
                return {"type": "http.request", "body": buffered, "more_body": False}
            return await receive()

        await self.app(scope, receive_buffered, send)


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=500)]


def create_app(index: SourceIndex | None = None) -> FastAPI:
    index = index if index is not None else SourceIndex.build(Path(os.getenv("REPOLENS_ROOT", str(demo_root()))))
    app = FastAPI(title="RepoLens", version="0.1.0",
                  description="Read-only, offline-first repository evidence explorer.")
    app.add_middleware(AskBodyLimitMiddleware)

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
        result = ask(index, request.question)
        # Never log repository excerpts or user questions.
        log.info("request_id=%s mode=%s status=%s citations=%d elapsed_ms=%.1f",
                 request_id, result["mode"], result["status"], len(result["citations"]),
                 (time.monotonic() - started) * 1000)
        return {"request_id": request_id, **result}

    return app
