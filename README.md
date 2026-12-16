# Conversation Copilot

Контекстный визуальный суфлёр для разговоров. Текущий этап — T1: потоковая
транскрибация двух независимых каналов в консоль:

- **ME** — микрофон;
- **THEM** — системный звук (монитор выхода PipeWire/PulseAudio).

Захват звука взят из проекта `recording_audio` (ffmpeg `-f pulse`), но источники
не смешиваются: каждый идёт в отдельное соединение OpenAI Realtime
(`intent=transcription`, модель `gpt-live-transcribe`).

## Установка

```bash
sudo apt install ffmpeg
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env   # вставить OPENAI_API_KEY
```

Имена источников задаются в `.env` (`ME_SOURCE`, `THEM_SOURCE`); список — `pactl list short sources`.

## Запуск

```bash
.venv/bin/python -m app.live_console              # оба канала
.venv/bin/python -m app.live_console --channels them
.venv/bin/python -m app.live_console --levels     # уровень сигнала раз в секунду (отладка VAD)
.venv/bin/python -m app.live_console --no-partials
```

Остановка — `Ctrl+C`. Финальные реплики печатаются строками `[время] ME/THEM: текст`,
промежуточный текст — в нижней строке.

## Как устроено

```
ffmpeg (pulse) → PCM s16le 24 kHz mono, куски 100 мс
  → локальный VAD по энергии (app/audio/vad.py): тишина не отправляется,
    реплика закрывается после 700 мс тишины или 15 с речи
  → input_audio_buffer.append / commit (app/stt/realtime.py)
  → события delta / completed → консоль (app/live_console.py)
```

У `gpt-live-transcribe` нет серверного VAD, поэтому границы реплик определяет клиент.
При обрыве соединения клиент переподключается с экспоненциальной задержкой.

## Известные ограничения

- Без наушников микрофон слышит динамики: речь собеседника попадёт и в ME. Эхоподавления пока нет.
- Порог VAD (300 RMS) подобран грубо; при необходимости смотреть `--levels`.
- Аудио и транскрипты не сохраняются.
