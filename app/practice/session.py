"""Тренировка: текущая задача и подсказки строго по порядку, каждая — только по запросу."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path

from app.practice.coach import LEVELS, Coach
from app.web.hub import Card, Hub

MAX_TASK_CHARS = 20_000
MAX_QUESTION_CHARS = 1_000


class PracticeSession:
    def __init__(self, hub: Hub, coach: Coach | None, task_file: Path) -> None:
        self.hub = hub
        self.coach = coach
        self.task_file = task_file
        self.task = ""
        self.hints: list[list[dict]] = []
        self._running: asyncio.Task | None = None
        self._publish("Вставьте условие и сохраните задачу.")

    def on_command(self, message: dict) -> None:
        if message.get("type") == "set_task" and isinstance(message.get("text"), str):
            self.save_task(message["text"])
        elif message.get("type") == "next_hint":
            self.next_hint()
        elif message.get("type") == "simpler":
            self.follow_up(message.get("level"))
        elif message.get("type") == "ask" and isinstance(message.get("text"), str):
            question = message["text"].strip()
            if question:
                self.follow_up(message.get("level"), question)

    def save_task(self, text: str) -> None:
        """Задача из поля на странице: записать в task.md и сделать текущей."""
        text = text.strip()
        if not self._acceptable(text):
            return
        try:
            self.task_file.write_text(text + "\n", encoding="utf-8")
        except (OSError, UnicodeEncodeError) as error:
            self._publish(f"Не удалось сохранить {self.task_file.name}: {error}")
            return
        self.set_task(text)

    def set_task(self, text: str) -> None:
        """Новая задача начинает подсказки заново; тот же текст ничего не сбрасывает."""
        text = text.strip()
        if not self._acceptable(text):
            return
        if text != self.task:
            if self._running:
                self._running.cancel()  # подсказка к прежней задаче больше не нужна
                self._running = None
            for number in range(len(self.hints)):
                self.hub.remove(f"hint-{number + 1}")
            self.hints = []
            self.task = text
        self._publish("Задача сохранена. Подумайте, потом берите подсказку.")

    def next_hint(self) -> None:
        level = len(self.hints)
        if self.task and level < len(LEVELS):
            self._start(lambda: self._load_hint(level), "Готовлю объяснение, это может занять до полуминуты…")

    def follow_up(self, level: object, question: str = "") -> None:
        """Проще или ответ на вопрос: дописывается в карточку уже открытого урока."""
        if type(level) is not int or not 0 <= level < len(self.hints):
            return
        if len(question) > MAX_QUESTION_CHARS:
            self._publish(f"Вопрос длиннее {MAX_QUESTION_CHARS} символов, сократите его.")
            return
        self._start(lambda: self._load_follow_up(level, question),
                    "Отвечаю на вопрос…" if question else "Объясняю проще…")

    def _start(self, load: Callable[[], Awaitable[str]], message: str) -> None:
        """Одновременно готовится только один ответ: двойной клик не даёт второго запроса."""
        if self._running:
            return
        if self.coach is None:
            self._publish("Для подсказок нужен OPENAI_API_KEY в .env.")
            return
        self._running = asyncio.create_task(self._run(load))
        self._publish(message)

    async def _run(self, load: Callable[[], Awaitable[str]]) -> None:
        try:
            message = await load()
        except Exception as error:  # noqa: BLE001 — показываем, можно нажать ещё раз
            message = f"Ответ не получен: {error}"
        self._running = None
        self._publish(message)

    async def _load_hint(self, level: int) -> str:
        self.hints.append(await self.coach.hint(self.task, level, self.hints))
        self._show(level)
        return ("Это была последняя подсказка." if len(self.hints) == len(LEVELS)
                else "Подумайте, потом берите следующую.")

    async def _load_follow_up(self, level: int, question: str) -> str:
        blocks = await self.coach.follow_up(self.task, level, self.hints, question)
        title = f"Вопрос: {question}" if question else "Объясняю проще"
        self.hints[level] = [*self.hints[level], {"kind": "followup", "text": title}, *blocks]
        self._show(level)
        return "Ответ добавлен в урок."

    def _show(self, level: int) -> None:
        self.hub.publish(Card(f"hint-{level + 1}", "practice", "hint",
                              f"{level + 1} из {len(LEVELS)} · {LEVELS[level].title}", blocks=self.hints[level]))

    def report(self, text: str) -> None:
        self._publish(text)

    def _acceptable(self, text: str) -> bool:
        if not text:
            self._publish("Условие пустое: вставьте текст задачи.")
        elif len(text) > MAX_TASK_CHARS:
            self._publish(f"Условие длиннее {MAX_TASK_CHARS} символов, сократите его.")
        else:
            return True
        return False

    def _publish(self, message: str) -> None:
        done = len(self.hints)
        self.hub.set_state({
            "task": self.task, "busy": self._running is not None, "message": message,
            "next": LEVELS[done].title if done < len(LEVELS) else None,
        })

    async def close(self) -> None:
        if self._running:
            self._running.cancel()
            await asyncio.gather(self._running, return_exceptions=True)
