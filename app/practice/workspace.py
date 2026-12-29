"""Рабочая папка тренировки: следит за текстовым файлом и отдаёт его текст после сохранения."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from pathlib import Path

MAX_BYTES = 100_000


class FileWatcher:
    """Опрос вместо inotify: без зависимостей и переживает замену файла редактором."""

    def __init__(self, path: Path, on_text: Callable[[str], None],
                 on_error: Callable[[str], None], interval: float = 0.5) -> None:
        self.path = path
        self.on_text = on_text
        self.on_error = on_error
        self.interval = interval
        self._signature: tuple | None = None
        self._text = ""

    def check(self) -> None:
        try:
            stat = self.path.stat()
            signature = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
            if signature == self._signature:
                return
            self._signature = signature
            if stat.st_size > MAX_BYTES:
                self.on_error(f"{self.path.name}: файл больше {MAX_BYTES // 1000} КБ, не читаю")
                return
            text = self.path.read_text(encoding="utf-8").strip()
        except FileNotFoundError:  # редактор мог на мгновение убрать файл при сохранении
            return
        except (OSError, UnicodeDecodeError) as error:
            self.on_error(f"{self.path.name}: не удалось прочитать ({error})")
            return
        if text and text != self._text:
            self._text = text
            self.on_text(text)

    async def run(self) -> None:
        while True:
            self.check()
            await asyncio.sleep(self.interval)
