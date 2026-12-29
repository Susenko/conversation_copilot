# Conversation Copilot

Контекстный визуальный суфлёр для разговоров. Текущий этап — консольная версия T1–T3:
потоковая транскрибация двух независимых каналов, детекция реплик собеседника,
требующих ответа, и короткие подсказки:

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
.venv/bin/python -m app.live_console --no-hints       # только транскрипция
.venv/bin/python -m app.live_console --show-skipped   # показывать решения «реакция не нужна»
```

Остановка — `Ctrl+C`. Финальные реплики печатаются строками `[время] ME/THEM: текст`,
промежуточный текст — в нижней строке. Если реплика THEM требует ответа, под ней появляется подсказка:

```
[13:33:44] THEM: How did you prevent duplicate job execution?
   ▶ QUESTION: Як ви запобігали повторному виконанню завдань?  (1.6s)
     Idempotency — Ідемпотентність і захист від повторів
     Distributed locks — Блокування для конкурентних запусків
```

Термины — на английском (1–3), расшифровка — на языке `HINT_LANGUAGE`. Подсказки не являются
готовым ответом и не выдумывают личный опыт.

## Веб-страница

```bash
.venv/bin/python -m app.web --demo   # http://127.0.0.1:8765, синтетические карточки
```

Общая страница для copilot и тренажёра (план — `agents/specs/practice-trainer-web-ui.md`).
Copilot к ней пока не подключён. Сервер доступен лишь с этого компьютера, карточки хранятся в памяти.

## Тренажёр задач на PHP

```bash
.venv/bin/python -m app.practice   # http://127.0.0.1:8765
```

Вставьте условие в поле «Задача» и нажмите «Сохранить задачу» (или сохраните текст в `practice_workspace/task.md`).
Кнопка «Получить подсказку» открывает по одной: условие и примеры по-русски → наводящий вопрос → тип задачи
(hash map, array…) → функции PHP → идея подхода → пример кода на PHP для похожей, более простой задачи. Под каждым уроком есть «Не понял, объясни проще» и поле
для вопроса: ответ добавляется в тот же урок. Новая задача начинает подсказки заново. Текст задачи уходит в OpenAI только по этим
кнопкам, каждое нажатие — один запрос. Модель и язык: `PRACTICE_MODEL` (по умолчанию `HINT_MODEL`), `PRACTICE_LANGUAGE`.

Папка в `.gitignore`. Подсказки строятся только по тексту из поля «Задача» или `task.md`. Проверки решения пока нет.

## Как устроено

```
ffmpeg (pulse) → PCM s16le 24 kHz mono, куски 100 мс
  → локальный VAD по энергии (app/audio/vad.py): тишина не отправляется,
    реплика закрывается после 700 мс тишины или 15 с речи
  → input_audio_buffer.append / commit (app/stt/realtime.py)
  → события delta / completed → консоль (app/live_console.py)
  → финальные реплики → ConversationStore (app/conversation/store.py)
  → на финальной реплике THEM: Advisor (app/detection/advisor.py) — один запрос к LLM
    со строгим JSON: needs_response / no_action / incomplete + вид (question / request /
    objection) + адресат + 1–3 подсказки; HintEngine (app/detection/engine.py) отменяет
    устаревший анализ при новой реплике THEM
```

Реплики ME в контекст попадают, но анализ не запускают. Несколько реплик THEM подряд
(вопрос, разорванный паузой) анализируются вместе.

У `gpt-live-transcribe` нет серверного VAD, поэтому границы реплик определяет клиент.
При обрыве соединения клиент переподключается с экспоненциальной задержкой.

## Известные ограничения

- Без наушников микрофон слышит динамики: речь собеседника попадёт и в ME. Эхоподавления пока нет.
- Порог VAD (300 RMS) подобран грубо; при необходимости смотреть `--levels`.
- Аудио и транскрипты не сохраняются.
- Задержка подсказки ~1.3–2.5 с после финальной реплики (модель `gpt-6-luna`, без рассуждений).
- Личная база опыта (Experience Vault) ещё не подключена: подсказки — общие термины.
