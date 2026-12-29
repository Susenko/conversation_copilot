"""Карточки для веб-страницы: хранит последние и рассылает всем открытым вкладкам.

Карточка с уже известным id заменяет прежнюю. Всё живёт только в памяти процесса.
"""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from dataclasses import asdict, dataclass, field

KINDS = {
    "copilot": {"transcript", "partial", "hint", "answer", "status"},
    "practice": {"task", "hint", "check", "debrief", "status"},
}


@dataclass
class Card:
    id: str
    mode: str
    kind: str
    title: str = ""
    lines: list[str] = field(default_factory=list)
    blocks: list[dict] = field(default_factory=list)  # {"kind": heading|text|code|followup, "text"} после lines
    ts: float = field(default_factory=time.time)

    def __post_init__(self) -> None:
        if self.kind not in KINDS.get(self.mode, ()):
            raise ValueError(f"неизвестная карточка: {self.mode}/{self.kind}")

    def message(self) -> dict:
        return {"v": 1, "type": "card", **asdict(self)}


class Hub:
    """Работает в одном event loop. Медленная вкладка не тормозит остальных и источник."""

    def __init__(self, history: int = 200, queue_size: int = 500) -> None:
        self.history = history
        self.queue_size = queue_size
        self._cards: OrderedDict[str, dict] = OrderedDict()
        self._state: dict | None = None
        self._queues: set[asyncio.Queue] = set()

    def publish(self, card: Card) -> None:
        message = card.message()
        self._cards[card.id] = message  # замена сохраняет место карточки
        while len(self._cards) > self.history:
            self._cards.popitem(last=False)
        self._send(message)

    def remove(self, card_id: str) -> None:
        if self._cards.pop(card_id, None):
            self._send({"v": 1, "type": "remove", "id": card_id})

    def set_state(self, state: dict) -> None:
        """Состояние тренировки целиком: новая вкладка получает только последнее."""
        self._state = {"v": 1, "type": "practice", **state}
        self._send(self._state)

    def _send(self, message: dict) -> None:
        for queue in self._queues:
            if queue.full():
                queue.get_nowait()  # отставшая вкладка теряет самое старое
            queue.put_nowait(message)

    def subscribe(self) -> asyncio.Queue:
        """Очередь новой вкладки; уже показанные карточки лежат в ней сразу."""
        queue: asyncio.Queue = asyncio.Queue(max(self.queue_size, self.history + 1))
        if self._state:
            queue.put_nowait(self._state)
        for message in self._cards.values():
            queue.put_nowait(message)
        self._queues.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self._queues.discard(queue)
