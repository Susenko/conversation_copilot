"""Клиент OpenAI Realtime API в режиме транскрибации (intent=transcription).

Один экземпляр — один канал (ME или THEM), отдельное WebSocket-соединение.
Документация: https://developers.openai.com/api/docs/guides/realtime-transcription
"""

from __future__ import annotations

import asyncio
import base64
import json
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import websockets

from app.audio.capture import SAMPLE_RATE

REALTIME_URL = "wss://api.openai.com/v1/realtime?intent=transcription"


@dataclass
class TranscriptEvent:
    channel: str
    item_id: str
    text: str
    is_final: bool
    started_at: float | None  # время начала реплики (локальные часы), если известно


EventHandler = Callable[[TranscriptEvent], Awaitable[None] | None]
StatusHandler = Callable[[str, str], None]


class RealtimeTranscriber:
    def __init__(
        self,
        channel: str,
        api_key: str,
        model: str,
        on_event: EventHandler,
        on_status: StatusHandler,
        languages: list[str] | None = None,
        queue_size: int = 600,  # ~60 с аудио по 100 мс
    ) -> None:
        self.channel = channel
        self.api_key = api_key
        self.model = model
        self.languages = languages or []
        self.on_event = on_event
        self.on_status = on_status
        # Элементы: ("append", bytes, t) | ("commit", None, t_начала_реплики)
        self.queue: asyncio.Queue[tuple[str, bytes | None, float]] = asyncio.Queue(queue_size)
        self.dropped = 0
        self._partials: dict[str, str] = {}
        self._pending_turn_starts: deque[float] = deque()
        self._item_started: dict[str, float] = {}

    # --- вход от сегментатора -------------------------------------------------
    def append(self, chunk: bytes) -> None:
        self._put(("append", chunk, time.time()))

    def commit(self, turn_started_at: float) -> None:
        self._put(("commit", None, turn_started_at))

    def _put(self, item: tuple[str, bytes | None, float]) -> None:
        try:
            self.queue.put_nowait(item)
        except asyncio.QueueFull:
            self.dropped += 1

    # --- соединение ----------------------------------------------------------
    def _session_update(self) -> dict:
        transcription: dict = {"model": self.model}
        if self.languages:
            transcription["languages"] = self.languages
        return {
            "type": "session.update",
            "session": {
                "type": "transcription",
                "audio": {
                    "input": {
                        "format": {"type": "audio/pcm", "rate": SAMPLE_RATE},
                        "transcription": transcription,
                        "turn_detection": None,
                    }
                },
            },
        }

    async def run(self) -> None:
        backoff = 1.0
        while True:
            try:
                self.on_status(self.channel, "connecting")
                async with websockets.connect(
                    REALTIME_URL,
                    additional_headers={"Authorization": f"Bearer {self.api_key}"},
                    max_size=None,
                    close_timeout=0.5,
                ) as ws:
                    await ws.send(json.dumps(self._session_update()))
                    await self._wait_session_updated(ws)
                    self.on_status(self.channel, "connected")
                    backoff = 1.0
                    await self._pump(ws)
            except asyncio.CancelledError:
                raise
            except Exception as error:  # noqa: BLE001 — показываем и переподключаемся
                self.on_status(self.channel, f"disconnected: {error}")
                self._pending_turn_starts.clear()
                self._item_started.clear()
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 30.0)

    async def _wait_session_updated(self, ws) -> None:
        async with asyncio.timeout(15):
            async for raw in ws:
                event = json.loads(raw)
                if event.get("type") == "session.updated":
                    return
                if event.get("type") == "error":
                    raise RuntimeError(event.get("error", {}).get("message", event))
        raise RuntimeError("соединение закрыто до session.updated")

    async def _pump(self, ws) -> None:
        sender = asyncio.create_task(self._send_loop(ws))
        receiver = asyncio.create_task(self._recv_loop(ws))
        try:
            done, _ = await asyncio.wait({sender, receiver}, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in (sender, receiver):
                task.cancel()
            await asyncio.gather(sender, receiver, return_exceptions=True)

    @property
    def idle(self) -> bool:
        """Всё отправлено, и на каждую закрытую реплику пришёл финальный текст."""
        return self.queue.empty() and not self._pending_turn_starts and not self._item_started

    async def _send_loop(self, ws) -> None:
        while True:
            kind, payload, t = await self.queue.get()
            if kind == "append":
                await ws.send(json.dumps({
                    "type": "input_audio_buffer.append",
                    "audio": base64.b64encode(payload).decode("ascii"),
                }))
            else:
                self._pending_turn_starts.append(t)
                await ws.send(json.dumps({"type": "input_audio_buffer.commit"}))

    async def _recv_loop(self, ws) -> None:
        async for raw in ws:
            event = json.loads(raw)
            kind = event.get("type", "")
            if kind == "input_audio_buffer.committed":
                if self._pending_turn_starts:
                    self._item_started[event["item_id"]] = self._pending_turn_starts.popleft()
            elif kind == "conversation.item.input_audio_transcription.delta":
                item_id = event["item_id"]
                text = self._partials.get(item_id, "") + event.get("delta", "")
                self._partials[item_id] = text
                await self._emit(item_id, text, is_final=False)
            elif kind == "conversation.item.input_audio_transcription.completed":
                item_id = event["item_id"]
                self._partials.pop(item_id, None)
                await self._emit(item_id, event.get("transcript", "").strip(), is_final=True)
                self._item_started.pop(item_id, None)
            elif kind == "conversation.item.input_audio_transcription.failed":
                self.on_status(self.channel, f"transcription failed: {event.get('error')}")
            elif kind == "error":
                message = event.get("error", {}).get("message", str(event))
                # Пустой буфер при commit — не критично (реплика без звука)
                self.on_status(self.channel, f"error: {message}")
        raise RuntimeError("сервер закрыл соединение")

    async def _emit(self, item_id: str, text: str, is_final: bool) -> None:
        result = self.on_event(TranscriptEvent(
            channel=self.channel,
            item_id=item_id,
            text=text,
            is_final=is_final,
            started_at=self._item_started.get(item_id),
        ))
        if asyncio.iscoroutine(result):
            await result
