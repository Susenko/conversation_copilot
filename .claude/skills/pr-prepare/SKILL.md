---
name: pr-prepare
description: Prepare, open and shepherd a Conversation Copilot pull request end to end — branch, size check, privacy guard, verification, self-review, docs sync, commit, PR, review handling, final report to the operator. Use when the user types /pr-prepare or asks to "оформи PR", "готуй PR", "prepare/open a PR" for the current changes. Never merges.
argument-hint: "[draft | update]"
---

# /pr-prepare — Conversation Copilot PR pipeline

> **Fast mode (see `AGENTS.md` → "Branching")**: day-to-day work is pushed straight to `develop` without
> this pipeline (privacy guard + verification still run before each push). Use this skill for the
> `develop → main` PR (`--base main`, head `develop`; skip step 1 and the ~400-line limit, note the size in
> "Risks"), or for a separate feature PR into `develop` when the operator asks.

The operator's only jobs are: read your final report, run "Manual check", merge.
Everything else is yours. Rules live in the root `AGENTS.md` — "Rules", "Privacy", "Verification commands",
"PR preparation". Follow them; this skill is the order of steps.

Modes (from the argument):
- *(none)* — full cycle, steps 1–10.
- `draft` — steps 1–8, open the PR as draft, skip review (step 9). Report.
- `update` — the PR for this branch exists: steps 3–7 on the new commits, update the description
  (`gh pr edit <N> --body-file <file>`), then steps 9–10.

Work in the repo root. Use `gh` for all GitHub PR plumbing.

## 1. Branch
- `git fetch origin`. On `main` (or a merged branch) → create `<area>/<short-kebab>` from `origin/develop`
  and carry the changes over. Areas: `AGENTS.md` → "Map: area → code".
- Uncommitted changes clearly unrelated to the task → stop and ask which belong to the PR.

## 2. Size and scope
- `git diff --stat origin/develop...` plus uncommitted changes. More than ~400 changed lines or several
  unrelated concerns → **stop**, propose a split and wait. Exception: a single-PR `/spec-to-tasks` branch
  whose steps the operator approved one by one — continue, and note the size in "Risks".

## 3. Privacy guard
- `git diff --name-only origin/develop...` and staged files: no `.env`, audio (`.mp3/.wav/.ogg/.pcm`),
  transcripts, session data or private knowledge files.
- `git diff origin/develop...` content: no API keys (`sk-…`), no real transcripts, no names/contacts of real
  third parties, no private Experience Vault content, no Filmax patient/customer data. Fixtures are synthetic.
- Found → **stop and tell the operator**; never push it.

## 4. Verify
- Run the commands from `AGENTS.md` → "Verification commands" that apply (syntax, unit tests).
- Changed testable logic (VAD, aggregation, dedup, schemas, cancellation) → add or update a unit test.
- Live check against OpenAI or audio devices: only if needed and cheap; say that sound plays aloud before
  using `spd-say`. What you could not check live → say so in "Verification".
- A red check you cannot fix → **stop and report**; do not open the PR.

## 5. Self-review the diff
Read `git diff origin/develop...` as a reviewer against `AGENTS.md` → "Rules": adapters stay swappable,
no blocking calls in the event loop, tasks and subprocesses are cleaned up on stop, reconnect/backoff,
bounded queues, stale results cannot overwrite newer ones, no secrets or transcript text in logs,
hints never present unverified experience as personal. Fix what you find.

## 6. Docs
- Update `README.md` (usage, architecture) and `AGENTS.md` (map, rules, commands) when they changed.
- Spec-driven work: the spec in `agents/specs/` stays consistent with what was built.
- Docs describe current state, no changelogs.

## 7. Commit and push
- Focused commits, imperative subject; end the message with the co-author line from the session's attribution rules.
- `git push -u origin <branch>`. Re-run step 3 if you committed more.

## 8. Open the PR
- Title `[Area] Imperative summary`. Body sections: Problem, Solution, Verification,
  Manual check for operator (up to 5 concrete steps with exact commands, or `None — <reason>`),
  Risks, Docs impact; unused sections say "None". Write the body to a scratch file.
- `gh pr create --base develop --title ... --body-file <file>` (`--draft` in draft mode).
- CI checks (if the repo has any): `gh pr checks <N> --watch` — red → fix, push, repeat.

## 9. Review (skip in draft mode)
- If Copilot code review is available on the repo: `gh pr edit <N> --add-reviewer @copilot`, wait for the
  review (`gh pr view <N> --json reviews,comments`), poll at a sensible interval. Not available → skip and say so.
- For each finding (inline threads and review body): verify against the code, verdict
  Accept / Accept with change / Reject / Defer; fix, push, reply to the thread.
- Escalate instead of deciding when: rejecting a privacy/security finding; the fix changes architecture
  or PR scope. At most two review rounds; list leftovers.
- Put a "Review" table (comment · verdict · commit) into the body via `gh pr edit <N> --body-file <file>`.

## 10. Report to the operator (final message, short)
- PR link, CI status, review outcome (escalations first, with the question to decide).
- The "Manual check for operator" steps, copied verbatim.
- Anything you skipped or could not verify — say so plainly.
- If the PR will sit for a while: suggest `/steward` to keep watching CI and late comments.

Never merge, never force-push `main`, never push to `main` directly.
