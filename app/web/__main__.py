"""Страница с синтетическими карточками:  .venv/bin/python -m app.web --demo [--port 8765]"""

from __future__ import annotations

import argparse
import asyncio

from app.web.hub import Card, Hub
from app.web.server import HOST, PORT, create_server

DEMO = [
    Card("c1", "copilot", "transcript", "THEM", ["How do you prevent duplicate job execution?"]),
    Card("c2", "copilot", "hint", "QUESTION: duplicate job execution",
         ["Idempotency — защита от повторов", "Distributed locks — один запуск за раз"]),
    Card("c3", "copilot", "answer", "Ответ (general)", ["I usually make the job idempotent first."]),
    Card("p1", "practice", "task", "Задача: пара с заданной суммой",
         ["Найти два элемента массива, дающих в сумме target.", "Пример: [2, 7, 11], target 9 → [0, 1]"]),
    Card("p2", "practice", "hint", "Подсказка 1 из 4",
         ["Что нужно помнить о пройденных числах, чтобы не искать пару вторым циклом?"]),
    Card("p3", "practice", "check", "Есть проблема", ["Категория: одинаковые числа во входных данных"]),
]


async def play_demo(hub: Hub) -> None:
    for card in DEMO:
        hub.publish(card)
        await asyncio.sleep(1)
    left = 120
    while True:  # одна карточка обновляется на месте
        hub.publish(Card("timer", "practice", "timer", "Осталось", [f"{left // 60}:{left % 60:02d}"]))
        await asyncio.sleep(1)
        left = left - 1 if left else 120


async def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.web", description="Веб-страница с демо-карточками")
    parser.add_argument("--demo", action="store_true", required=True, help="показать синтетические карточки")
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    hub = Hub()
    demo = asyncio.create_task(play_demo(hub))
    print(f"Откройте http://{HOST}:{args.port}  (Ctrl+C — остановить)", flush=True)
    try:
        await create_server(hub, args.port).serve()
    finally:
        demo.cancel()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(asyncio.run(main()))
    except KeyboardInterrupt:
        pass
