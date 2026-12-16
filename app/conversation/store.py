"""Хранилище разговора: финальные реплики обоих каналов в хронологическом порядке."""

from __future__ import annotations

import bisect
from dataclasses import dataclass


@dataclass(frozen=True)
class Utterance:
    channel: str  # "me" | "them"
    item_id: str
    text: str
    started_at: float

    def render(self) -> str:
        return f"{self.channel.upper()}: {self.text}"


class ConversationStore:
    def __init__(self) -> None:
        self._items: list[Utterance] = []
        self._keys: list[tuple[float, int]] = []
        self._seq = 0

    def add(self, utterance: Utterance) -> None:
        """Вставка по времени начала реплики, а не по времени ответа API."""
        self._seq += 1
        key = (utterance.started_at, self._seq)
        index = bisect.bisect(self._keys, key)
        self._keys.insert(index, key)
        self._items.insert(index, utterance)

    def recent(self, limit: int = 12) -> list[Utterance]:
        return self._items[-limit:]

    def pending_them(self, max_items: int = 3) -> list[Utterance]:
        """Реплики THEM после последней реплики ME — то, на что, возможно, надо ответить.

        Несколько подряд идущих реплик THEM объединяются: вопрос мог разорваться паузой.
        """
        tail: list[Utterance] = []
        for item in reversed(self._items):
            if item.channel != "them":
                break
            tail.append(item)
            if len(tail) >= max_items:
                break
        return list(reversed(tail))
