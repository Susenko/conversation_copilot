# Spec: Shared web UI + PHP practice trainer

| | |
|---|---|
| Source | Operator's request in a Claude Code session (no external document) |
| Source title | Practice trainer for coding exams, with a front end shared with Conversation Copilot |
| Snapshot date | 2026-12-29 |
| Owner | Operator |
| Areas | web, practice (new), console, infra, docs |

## Requirements

**Shared web UI**
- **R1** — A minimal web page shows hints and all other output. Plain text is enough for now.
- **R2** — The same page works for the classic Conversation Copilot (ME/THEM transcript, hints, answers).
- **R3** — Sticky-note style cards can be added later without changing the backend.

**Practice trainer**
- **R4** — The operator pastes a practice task (usually in English). The app explains it in the operator's
  language: what is asked, key English terms, constraints, worked examples.
- **R5** — Hints come gradually, only on request: explanation with examples → guiding question → task type
  (hash map, array…) → useful PHP functions → approach → PHP code example.
- **R6** — The operator writes PHP in their own editor. The app checks `solution.php` on save or on a button.
- **R7** — The check says whether the solution is right and which edge cases are missed. It names the category
  first and shows a concrete failing input only on request.
- **R8** — A timer, and a mock exam mode: no hints until time runs out or the operator finishes, then a debrief.
- **R9** — The goal is training: the app makes the operator think and never volunteers a full solution.

## Analysis
| Req | Class | Where it lands (code / doc) | Notes |
|---|---|---|---|
| R1 | new | `app/web/` | In the `AGENTS.md` map, but no code exists yet |
| R2 | change | `app/live_console.py` | `Console` already receives every transcript, advice and status event: add a second output next to it |
| R3 | new | message format below | Cards have stable ids and kinds, so only CSS/JS changes later |
| R4, R5 | new | `app/practice/coach.py` | Same approach as `app/detection/advisor.py`: Responses API, strict JSON schema |
| R6 | new | `app/practice/runner.py` | PHP is not installed on this machine; Docker is |
| R7 | new | `app/practice/checker.py` | Verdict comes from running tests, not from the LLM's opinion |
| R8 | new | `app/practice/session.py` | Timer and hint lock live on the server, so a page reload does not reset them |
| R9 | new | `coach.py`, `session.py` | Server refuses to skip hint levels |

### Design

```
live_console --web ──┐
                     ├─► Hub (app/web/hub.py) ──WebSocket──► one static page (no build step)
app.practice ────────┘        ▲                                  │
                              └────────── commands ──────────────┘
```

One process per mode, same server and page. The console output keeps working without `--web`.

**Server → page:** `{"v": 1, "type": "card", "id": "…", "mode": "copilot|practice", "kind": "…", "title": "…",
"lines": ["…"], "ts": 0}`. A card with an existing `id` replaces the old one.
- copilot kinds: `transcript`, `partial`, `hint`, `answer`, `status`
- practice kinds: `task`, `hint`, `check`, `debrief`, `status`

`HintCard` in the feature plan must be compared with this format in S2, before copilot hints are sent to the
page; its field names win on conflict.

**Page → server (practice only):** `set_task`, `next_hint`, `simpler`, `ask`, `check`, `reveal_case`, `start_timer`, `finish`.

**Checking a solution**
1. `solution.php` defines `solution(...)`; a small harness calls it with JSON arguments.
2. Examples from the task statement are the trusted tests.
3. For edge cases the LLM writes inputs and a hidden reference solution. Its outputs are used as expected
   values only if it passes every statement example; otherwise only the examples are used and the page says so.
4. Order of feedback: pass/fail → edge-case category → concrete failing input on request.

**Security**
- The server listens on `127.0.0.1` only and rejects WebSocket connections with a foreign `Origin` or `Host`:
  the page carries transcripts and can start code.
- LLM and task text is inserted with `textContent`, never as HTML.
- PHP runs in a container without network, with read-only files, memory/CPU limits and a time limit.
- Task text and code are data, not instructions, for the model.
- Task text and `solution.php` are sent to OpenAI. Sessions live in memory; nothing is stored by default.

## Open questions
None.

## Decisions
- Task and code arrive by pasting and by reading a local file; no camera or screen capture.
  → proposed by the agent, accepted by the operator, 2026-12-29.
- Start with the minimum: paste a task, explanation, hint levels, `solution.php` check. → operator, 2026-12-29.
- One front end for the trainer and the classic copilot; text first, stickies later. → operator, 2026-12-29.
- PHP runs in the Docker image `php:8-cli` without network. → operator, 2026-12-29.
- Explanations are in Russian (`PRACTICE_LANGUAGE`); `HINT_LANGUAGE` stays as is. → operator, 2026-12-29.
- No ticking timer: remaining time is a line in each trainer response. → operator, 2026-12-29.
- The task comes from `practice_workspace/task.md`, picked up on save. → operator, 2026-12-29.
- Camera capture of the screen was requested again and stays out of scope: it would work the same way in a
  real exam. → agent, 2026-12-29.
- The task field is pinned on the left, hints open on the right one per click; the explanation is the first
  hint, PHP functions come before the approach. → operator, 2026-12-29.
- Pseudocode is dropped; task type and a PHP code example are added. → operator, 2026-12-29. The example shows
  the technique on a simpler problem, not a solution of the task (R9). → agent, 2026-12-29.
- Hints are detailed lessons (plain words, examples, step-by-step traces), not short notes; cards may carry
  `blocks` of heading/text/code. → operator, 2026-12-29.
- Every lesson has "explain simpler", a question field and "next hint"; answers are added to the same lesson.
  → operator, 2026-12-29.
- S3 is split into nano-steps S3a–S3c; S3a goes before S2. → operator, 2026-12-29.
- Process: fast mode, steps are committed straight to `develop` with `(S<n>)` in the subject.

## Tasks

| Id | Step | Covers | Operator checks | Size estimate | Status |
|---|---|---|---|---|---|
| S1 | Web server, hub and minimal page with synthetic demo cards | R1, R3 | `python -m app.web --demo`, open `http://127.0.0.1:8765` | ~250 lines | approved |
| S2 | `--web` flag in `live_console`: transcript, hints and answers on the page | R2 | `python -m app.live_console --text --web`, type a question | ~120 lines | approved |
| S3a | Practice mode: `task.md` appears on the page on every save, no LLM | R4 | `python -m app.practice`, save `practice_workspace/task.md` | ~150 lines | approved |
| S3b | Explanation of the task in Russian | R4 | Save a task in English, read the explanation | ~150 lines | approved |
| S3c | "Hint" button, six levels including the explanation | R5, R9 | Press the hint button six times | ~200 lines | approved |
| S4 | PHP runner and check against statement examples, on save and on a button | R6, R7 | Save a wrong, then a correct `solution.php` | ~300 lines | approved |
| S5 | Edge-case tests with the verified reference solution; category first, input on request | R7 | Submit a solution that fails on empty input | ~250 lines | approved |
| S6 | Time limit, remaining time in responses, mock exam mode with locked hints, debrief | R8, R9 | Start a 2-minute mock exam, try to get a hint | ~250 lines | approved |

S1–S5 are the agreed minimum. Risk flags: S2 `privacy` (transcripts reach the browser), S3b, S3c and S5 `cost`
(LLM calls), S4 `infra` (code execution). S2 and S4 need human review.

Every step: unit tests with a fake LLM client, the verification commands and privacy check from `AGENTS.md`,
and an update of `README.md`. S1 adds `fastapi` and `uvicorn` to `requirements.txt`; S3a adds the `practice`
area to the `AGENTS.md` map and `practice_workspace/` (holds `solution.php`) to `.gitignore`.
Model names are checked against the current OpenAI docs in S3b.

## Out of scope
- Camera, screenshots and screen reading; use during a real exam or assessment.
- Sticky-note design, drag and drop.
- Languages other than PHP.
- Saved history, weak-spot tracking and choosing next tasks from it (possible next phase).
- Access from other devices, accounts, cloud deployment.
