"""Захват одного PulseAudio/PipeWire-источника через ffmpeg в сырой PCM.

Тот же механизм, что в recording_audio/scripts/record_audio.sh (ffmpeg -f pulse),
но каждый источник — отдельный процесс и отдельный поток, без смешивания:
это даёт независимые каналы ME и THEM.
"""

from __future__ import annotations

import asyncio
import shutil
from collections.abc import AsyncIterator

SAMPLE_RATE = 24_000  # Realtime API: audio/pcm, 24 kHz, mono, s16le
BYTES_PER_SAMPLE = 2
CHUNK_MS = 100
CHUNK_BYTES = SAMPLE_RATE * BYTES_PER_SAMPLE * CHUNK_MS // 1000  # 4800


class CaptureError(RuntimeError):
    pass


async def capture_pcm(source: str) -> AsyncIterator[bytes]:
    """Отдаёт куски PCM по 100 мс, пока источник работает."""
    if shutil.which("ffmpeg") is None:
        raise CaptureError("ffmpeg не найден")

    process = await asyncio.create_subprocess_exec(
        "ffmpeg",
        "-hide_banner",
        "-loglevel", "error",
        "-nostdin",
        "-f", "pulse",
        "-fragment_size", str(CHUNK_BYTES),
        "-i", source,
        "-ac", "1",
        "-ar", str(SAMPLE_RATE),
        "-f", "s16le",
        "pipe:1",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        # Своя группа процессов: Ctrl+C в терминале не убивает ffmpeg напрямую,
        # остановкой управляет приложение (чтобы дослать последнюю реплику).
        start_new_session=True,
    )
    assert process.stdout is not None and process.stderr is not None
    try:
        while True:
            try:
                chunk = await process.stdout.readexactly(CHUNK_BYTES)
            except asyncio.IncompleteReadError:
                break
            yield chunk
        stderr = (await process.stderr.read()).decode(errors="replace").strip()
        code = await process.wait()
        raise CaptureError(f"ffmpeg для {source} завершился (код {code}): {stderr}")
    finally:
        if process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), timeout=3)
            except asyncio.TimeoutError:
                process.kill()
