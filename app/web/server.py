"""Локальный веб-сервер: одна статическая страница и WebSocket с карточками.

Слушает только 127.0.0.1. Host и Origin проверяются: на странице бывает текст разговора,
и чужой сайт, открытый в том же браузере, не должен к нему подключиться.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.web.hub import Hub

HOST = "127.0.0.1"
PORT = 8765
STATIC = Path(__file__).parent / "static"


def handle_command(raw: str, on_command: Callable[[dict], None] | None) -> None:
    """Команды тренировки; непонятные сообщения игнорируются."""
    try:
        message = json.loads(raw)
    except ValueError:
        return
    if on_command and isinstance(message, dict) and message.get("v") == 1:
        on_command(message)


def create_app(hub: Hub, port: int = PORT,
               on_command: Callable[[dict], None] | None = None) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[HOST, "localhost"])
    origins = {f"http://{HOST}:{port}", f"http://localhost:{port}"}

    @app.websocket("/ws")
    async def cards(ws: WebSocket) -> None:
        if ws.headers.get("origin") not in origins:
            await ws.close(code=1008)
            return
        await ws.accept()
        queue = hub.subscribe()

        async def send() -> None:
            while True:
                await ws.send_json(await queue.get())

        async def receive() -> None:
            while True:
                handle_command(await ws.receive_text(), on_command)

        tasks = [asyncio.create_task(send()), asyncio.create_task(receive())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            hub.unsubscribe(queue)
            for task in tasks:
                task.cancel()
            results = await asyncio.gather(*tasks, return_exceptions=True)
        for error in results:
            if isinstance(error, Exception) and not isinstance(error, (WebSocketDisconnect, RuntimeError)):
                raise error

    app.mount("/", StaticFiles(directory=STATIC, html=True))
    return app


def create_server(hub: Hub, port: int = PORT,
                 on_command: Callable[[dict], None] | None = None) -> uvicorn.Server:
    config = uvicorn.Config(create_app(hub, port, on_command=on_command), host=HOST, port=port,
                            log_level="warning", timeout_graceful_shutdown=1)
    return uvicorn.Server(config)
