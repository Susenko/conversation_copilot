"""Простой локальный VAD по энергии сигнала.

gpt-live-transcribe не поддерживает серверный VAD: реплику закрывает клиент
(input_audio_buffer.commit). Сегментатор решает, какие куски отправлять
(тишину не шлём — экономия) и когда закрыть реплику.
"""

from __future__ import annotations

import math
from array import array
from collections import deque
from dataclasses import dataclass, field

from app.audio.capture import CHUNK_MS


def rms(chunk: bytes) -> float:
    samples = array("h", chunk)
    if not samples:
        return 0.0
    return math.sqrt(sum(s * s for s in samples) / len(samples))


@dataclass
class Action:
    send: list[bytes] = field(default_factory=list)  # куски для input_audio_buffer.append
    commit: bool = False  # закрыть реплику после отправки


class Segmenter:
    def __init__(
        self,
        min_threshold: float = 300.0,
        noise_ratio: float = 3.0,
        preroll_ms: int = 300,
        hangover_ms: int = 700,
        max_turn_ms: int = 15_000,
    ) -> None:
        self.min_threshold = min_threshold
        self.noise_ratio = noise_ratio
        self.hangover_chunks = hangover_ms // CHUNK_MS
        self.max_turn_chunks = max_turn_ms // CHUNK_MS
        self.preroll: deque[bytes] = deque(maxlen=preroll_ms // CHUNK_MS)
        self.noise_floor = min_threshold / noise_ratio
        self.in_turn = False
        self.silent_chunks = 0
        self.turn_chunks = 0
        self.level = 0.0

    @property
    def threshold(self) -> float:
        return max(self.min_threshold, self.noise_floor * self.noise_ratio)

    def feed(self, chunk: bytes) -> Action:
        self.level = rms(chunk)
        is_speech = self.level >= self.threshold

        if not self.in_turn:
            if not is_speech:
                # Медленно подстраиваем оценку фонового шума только в тишине
                self.noise_floor = 0.95 * self.noise_floor + 0.05 * self.level
                self.preroll.append(chunk)
                return Action()
            self.in_turn = True
            self.silent_chunks = 0
            self.turn_chunks = len(self.preroll) + 1
            action = Action(send=[*self.preroll, chunk])
            self.preroll.clear()
            return action

        self.turn_chunks += 1
        self.silent_chunks = 0 if is_speech else self.silent_chunks + 1
        if self.silent_chunks >= self.hangover_chunks or self.turn_chunks >= self.max_turn_chunks:
            self.in_turn = False
            return Action(send=[chunk], commit=True)
        return Action(send=[chunk])
