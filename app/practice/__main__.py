"""Тренажёр:  .venv/bin/python -m app.practice [--port 8765]

Условие задачи берётся из practice_workspace/task.md при каждом сохранении.
"""

from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from app.practice.workspace import FileWatcher
from app.web.hub import Card, Hub
from app.web.server import HOST, PORT, create_server

WORKSPACE = Path(__file__).resolve().parents[2] / "practice_workspace"


def show_task(hub: Hub, text: str) -> None:
    hub.publish(Card("task", "practice", "task", "Задача", text.splitlines()))
    hub.publish(Card("status", "practice", "status", "Статус", ["Задача загружена."]))


def show_status(hub: Hub, text: str) -> None:
    hub.publish(Card("status", "practice", "status", "Статус", [text]))


async def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.practice", description="Тренажёр задач на PHP")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    task_file = WORKSPACE / "task.md"
    WORKSPACE.mkdir(exist_ok=True)
    task_file.touch(exist_ok=True)

    hub = Hub()
    show_status(hub, "Жду условие: вставьте его в practice_workspace/task.md и сохраните.")
    watcher = FileWatcher(task_file, on_text=lambda text: show_task(hub, text),
                          on_error=lambda text: show_status(hub, text))
    watching = asyncio.create_task(watcher.run())
    print(f"Условие: {task_file}\nОткройте http://{HOST}:{args.port}  (Ctrl+C — остановить)", flush=True)
    try:
        await create_server(hub, args.port).serve()
    finally:
        watching.cancel()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except KeyboardInterrupt:
        pass
