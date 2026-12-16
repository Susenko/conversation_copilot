"""Консольная версия: потоковая транскрибация ME/THEM + детекция вопросов THEM и подсказки.

Запуск:  .venv/bin/python -m app.live_console [--channels me,them] [--no-partials] [--levels]
         [--no-hints] [--show-skipped]
Остановка: Ctrl+C.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import shutil
import signal
import sys
import time
from datetime import datetime

from dotenv import load_dotenv

from app.audio.capture import capture_pcm
from app.audio.vad import Segmenter
from app.detection.advisor import Advice, Advisor
from app.detection.engine import HintEngine
from app.stt.realtime import RealtimeTranscriber, TranscriptEvent

COLORS = {"me": "\033[36m", "them": "\033[33m"}
DIM, RESET, CLEAR_LINE = "\033[2m", "\033[0m", "\r\033[2K"
BOLD, GREEN = "\033[1m", "\033[32m"


class Console:
    """Финальные реплики — отдельными строками; partial — в одной нижней строке."""

    def __init__(self, show_partials: bool) -> None:
        self.tty = sys.stdout.isatty()
        self.show_partials = show_partials and self.tty
        self.partials: dict[str, str] = {}

    def _color(self, channel: str) -> str:
        return COLORS.get(channel, "") if self.tty else ""

    def _reset(self) -> str:
        return RESET if self.tty else ""

    def _redraw_partials(self) -> None:
        if not self.show_partials:
            return
        width = shutil.get_terminal_size().columns
        parts = [f"{ch.upper()}… {text[-60:]}" for ch, text in self.partials.items() if text]
        line = " | ".join(parts)[: width - 1]
        sys.stdout.write(f"{CLEAR_LINE}{DIM}{line}{RESET}")
        sys.stdout.flush()

    def line(self, text: str) -> None:
        if self.show_partials:
            sys.stdout.write(CLEAR_LINE)
        print(text, flush=True)
        self._redraw_partials()

    def transcript(self, event: TranscriptEvent) -> None:
        if not event.is_final:
            self.partials[event.channel] = event.text
            self._redraw_partials()
            return
        self.partials.pop(event.channel, None)
        if not event.text:
            return
        stamp = datetime.fromtimestamp(event.started_at or time.time()).strftime("%H:%M:%S")
        label = f"{self._color(event.channel)}{event.channel.upper():>4}{self._reset()}"
        self.line(f"[{stamp}] {label}: {event.text}")

    def advice(self, advice: Advice, show_skipped: bool) -> None:
        tty = self.tty
        if advice.event != "needs_response" or advice.addressed_to != "candidate":
            if show_skipped:
                self.line(f"{DIM if tty else ''}   · {advice.event} ({advice.addressed_to},"
                          f" {advice.latency_s:.1f}s){RESET if tty else ''}")
            return
        head = f"{advice.kind.upper()}" + (" · follow-up" if advice.is_follow_up else "")
        self.line(f"{GREEN if tty else ''}   ▶ {head}: {advice.question}"
                  f"{DIM if tty else ''}  ({advice.latency_s:.1f}s){RESET if tty else ''}")
        for hint in advice.hints:
            self.line(f"     {BOLD if tty else ''}{hint['keyword']}{RESET if tty else ''}"
                      f" — {hint['description']}")

    def status(self, channel: str, message: str) -> None:
        self.line(f"{DIM if self.tty else ''}[{channel.upper()}] {message}{self._reset()}")


class Channel:
    """Захват одного источника → сегментатор → транскрайбер."""

    def __init__(self, name: str, source: str, transcriber: RealtimeTranscriber,
                 console: Console, show_levels: bool) -> None:
        self.name = name
        self.source = source
        self.transcriber = transcriber
        self.console = console
        self.show_levels = show_levels
        self.segmenter = Segmenter()
        self.turn_started_at = 0.0

    async def capture(self) -> None:
        last_level_print = 0.0
        async for chunk in capture_pcm(self.source):
            was_in_turn = self.segmenter.in_turn
            action = self.segmenter.feed(chunk)
            if not was_in_turn and self.segmenter.in_turn:
                self.turn_started_at = time.time() - (len(action.send) - 1) * 0.1
            for piece in action.send:
                self.transcriber.append(piece)
            if action.commit:
                self.transcriber.commit(self.turn_started_at)
            if self.show_levels and time.time() - last_level_print > 1:
                last_level_print = time.time()
                self.console.status(self.name, f"level={self.segmenter.level:.0f}"
                                               f" threshold={self.segmenter.threshold:.0f}"
                                               f" in_turn={self.segmenter.in_turn}"
                                               f" dropped={self.transcriber.dropped}")

    def close_open_turn(self) -> None:
        if self.segmenter.in_turn:
            self.segmenter.in_turn = False
            self.transcriber.commit(self.turn_started_at)


async def cancel_all(tasks: list[asyncio.Task]) -> None:
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def main() -> int:
    load_dotenv()
    parser = argparse.ArgumentParser(description="Потоковая транскрибация ME/THEM в консоль")
    parser.add_argument("--channels", default="me,them", help="me,them | me | them")
    parser.add_argument("--no-partials", action="store_true", help="не показывать промежуточный текст")
    parser.add_argument("--levels", action="store_true", help="печатать уровень сигнала раз в секунду")
    parser.add_argument("--no-hints", action="store_true", help="только транскрипция, без анализа")
    parser.add_argument("--show-skipped", action="store_true", help="показывать реплики без реакции")
    args = parser.parse_args()

    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key or api_key == "sk-...":
        print("OPENAI_API_KEY не задан: заполните .env", file=sys.stderr)
        return 1
    model = os.environ.get("REALTIME_TRANSCRIPTION_MODEL", "gpt-live-transcribe")
    languages = [x.strip() for x in os.environ.get("TRANSCRIPTION_LANGUAGES", "").split(",") if x.strip()]
    sources = {
        "me": os.environ.get("ME_SOURCE", "alsa_input.pci-0000_04_00.6.analog-stereo"),
        "them": os.environ.get("THEM_SOURCE", "alsa_output.pci-0000_04_00.6.analog-stereo.monitor"),
    }
    channels = [c.strip() for c in args.channels.split(",") if c.strip()]
    unknown = [c for c in channels if c not in sources]
    if unknown or not channels:
        print(f"Неизвестные каналы: {unknown}", file=sys.stderr)
        return 2

    console = Console(show_partials=not args.no_partials)
    engine: HintEngine | None = None
    if not args.no_hints:
        hint_model = os.environ.get("HINT_MODEL", "gpt-6-luna")
        advisor = Advisor(hint_model, os.environ.get("HINT_LANGUAGE", "українська"),
                          os.environ.get("ME_NAME", ""))
        engine = HintEngine(advisor,
                            on_advice=lambda a: console.advice(a, args.show_skipped),
                            on_status=lambda m: console.status("hints", m))
        console.line(f"Подсказки: {hint_model}")

    def on_transcript(event: TranscriptEvent) -> None:
        console.transcript(event)
        if engine and event.is_final:
            engine.on_final(event)

    console.line(f"Модель: {model}. Каналы: " + ", ".join(f"{c.upper()}={sources[c]}" for c in channels))
    console.line("Ctrl+C — остановить.")

    active = []
    for name in channels:
        transcriber = RealtimeTranscriber(
            channel=name, api_key=api_key, model=model, languages=languages,
            on_event=on_transcript, on_status=console.status,
        )
        active.append(Channel(name, sources[name], transcriber, console, args.levels))

    stt_tasks = [asyncio.create_task(c.transcriber.run()) for c in active]
    capture_tasks = [asyncio.create_task(c.capture()) for c in active]

    # 1-й Ctrl+C — мягкая остановка (дослать последние реплики), 2-й — немедленный выход.
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    main_task = asyncio.current_task()
    cleaning_up = False  # финальная очистка короткая (≤0.5 с) — её не прерываем

    def on_signal() -> None:
        if stop.is_set():
            if not cleaning_up:
                main_task.cancel()
        else:
            stop.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, on_signal)

    exit_code = 0
    try:
        stop_waiter = asyncio.create_task(stop.wait())
        done, _ = await asyncio.wait([*capture_tasks, stop_waiter], return_when=asyncio.FIRST_COMPLETED)
        stop_waiter.cancel()
        for task in done:
            if task in capture_tasks and task.exception():
                console.line(f"Ошибка захвата: {task.exception()}")
                exit_code = 1

        await cancel_all(capture_tasks)
        for channel in active:
            channel.close_open_turn()
        console.line("Останавливаю: дожидаюсь последних реплик (Ctrl+C ещё раз — выйти сразу)…")
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not all(c.transcriber.idle for c in active):
            await asyncio.sleep(0.1)
    except asyncio.CancelledError:
        pass
    finally:
        cleaning_up = True
        await cancel_all([*capture_tasks, *stt_tasks])
        if engine:
            await engine.close()
        console.line("Остановлено.")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
