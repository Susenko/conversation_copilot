"""Тренажёр:  .venv/bin/python -m app.practice [--port 8765]

Условие вставляется в поле на странице или в practice_workspace/task.md.
Каждая подсказка запрашивается кнопкой; только тогда текст задачи уходит в OpenAI.
"""

from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv

from app.practice.coach import Coach
from app.practice.session import PracticeSession
from app.practice.workspace import FileWatcher
from app.web.hub import Hub
from app.web.server import HOST, PORT, create_server

WORKSPACE = Path(__file__).resolve().parents[2] / "practice_workspace"


def create_coach() -> Coach | None:
    if os.environ.get("OPENAI_API_KEY", "") in ("", "sk-..."):
        return None
    model = os.environ.get("PRACTICE_MODEL") or os.environ.get("HINT_MODEL") or "gpt-6-luna"
    return Coach(model, os.environ.get("PRACTICE_LANGUAGE") or "русский")


async def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(prog="python -m app.practice", description="Тренажёр задач на PHP")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    task_file = WORKSPACE / "task.md"
    WORKSPACE.mkdir(exist_ok=True)
    task_file.touch(exist_ok=True)

    hub = Hub()
    session = PracticeSession(hub, create_coach(), task_file)
    watcher = FileWatcher(task_file, on_text=session.set_task, on_error=session.report)
    watching = asyncio.create_task(watcher.run())
    print(f"Условие: {task_file}\nОткройте http://{HOST}:{args.port}  (Ctrl+C — остановить)", flush=True)
    try:
        await create_server(hub, args.port, on_command=session.on_command).serve()
    finally:
        watching.cancel()
        await session.close()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except KeyboardInterrupt:
        pass
