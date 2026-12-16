"""Оркестрация T2/T3: финальные реплики → хранилище → советник → вывод подсказки.

Запуск анализа — только на финальной реплике THEM. Реплики ME попадают в контекст,
но анализ не запускают. Новая реплика THEM отменяет незавершённый анализ предыдущей:
устаревший ответ не перезапишет более новый.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable

from app.conversation.store import ConversationStore, Utterance
from app.detection.advisor import Advice, Advisor
from app.stt.realtime import TranscriptEvent


class HintEngine:
    def __init__(self, advisor: Advisor, on_advice: Callable[[Advice], None],
                 on_status: Callable[[str], None], history_size: int = 12) -> None:
        self.advisor = advisor
        self.on_advice = on_advice
        self.on_status = on_status
        self.history_size = history_size
        self.store = ConversationStore()
        self.handled_questions: list[str] = []
        self._task: asyncio.Task | None = None

    def on_final(self, event: TranscriptEvent) -> None:
        if not event.is_final or not event.text:
            return
        self.store.add(Utterance(
            channel=event.channel,
            item_id=event.item_id,
            text=event.text,
            started_at=event.started_at or time.time(),
        ))
        if event.channel != "them":
            return
        if self._task and not self._task.done():
            self._task.cancel()
        self._task = asyncio.create_task(self._analyse())

    async def _analyse(self) -> None:
        pending = self.store.pending_them()
        if not pending:
            return
        started = time.monotonic()
        try:
            advice = await self.advisor.advise(
                self.store.recent(self.history_size), pending, self.handled_questions)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 — показываем, разговор продолжается
            self.on_status(f"анализ не удался: {error}")
            return
        advice.latency_s = time.monotonic() - started
        if advice.event == "needs_response" and advice.addressed_to == "candidate":
            self.handled_questions.append(advice.question)
        self.on_advice(advice)

    async def close(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
