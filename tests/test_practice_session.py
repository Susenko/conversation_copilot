import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

from app.practice.coach import LEVELS, Coach
from app.practice.session import MAX_TASK_CHARS, PracticeSession
from app.web.hub import Hub


class FakeCoach:
    def __init__(self):
        self.calls = []
        self.gate = asyncio.Event()
        self.gate.set()
        self.error = None

    async def follow_up(self, task, level, shown, question=""):
        return await self.hint(task, level, shown, question or "simpler")

    async def hint(self, task, level, shown, *extra):
        self.calls.append((task, level, len(shown), *extra))
        await self.gate.wait()
        if self.error:
            raise self.error
        return [{"kind": "text", "text": f"{task}:{level}"}]


class SessionTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "task.md"

    async def asyncSetUp(self):
        self.hub, self.coach = Hub(), FakeCoach()
        self.session = PracticeSession(self.hub, self.coach, self.file)

    def view(self):
        queue = self.hub.subscribe()
        self.hub.unsubscribe(queue)
        messages = [queue.get_nowait() for _ in range(queue.qsize())]
        return messages[0], [m["id"] for m in messages[1:]]

    async def settle(self):
        for _ in range(5):
            await asyncio.sleep(0)

    async def test_saving_writes_file_and_calls_no_llm(self):
        self.session.on_command({"type": "set_task", "text": " A \n"})
        await self.settle()
        self.assertEqual((self.file.read_text(), self.coach.calls), ("A\n", []))
        self.assertEqual(self.view()[0]["task"], "A")

    async def test_hints_come_one_per_request_in_order(self):
        self.session.set_task("A")
        for number in range(len(LEVELS) + 1):  # лишний запрос ничего не делает
            self.session.on_command({"type": "next_hint"})
            await self.settle()
        self.assertEqual(self.coach.calls, [("A", i, i) for i in range(len(LEVELS))])
        state, ids = self.view()
        self.assertIsNone(state["next"])
        self.assertEqual(ids, [f"hint-{i + 1}" for i in range(len(LEVELS))])

    async def test_double_click_gives_one_hint(self):
        self.session.set_task("A")
        self.session.next_hint()
        self.session.next_hint()
        await self.settle()
        self.assertEqual(len(self.coach.calls), 1)

    async def test_new_task_drops_old_and_pending_hints(self):
        self.session.set_task("A")
        self.session.next_hint()
        await self.settle()
        self.coach.gate.clear()
        self.session.next_hint()
        await self.settle()
        self.session.set_task("B")
        self.coach.gate.set()
        await self.settle()
        state, ids = self.view()
        self.assertEqual((ids, state["busy"], state["next"]), ([], False, LEVELS[0].title))

    async def test_same_task_keeps_hints(self):
        self.session.set_task("A")
        self.session.next_hint()
        await self.settle()
        self.session.set_task("A\n")
        self.assertEqual(self.view()[1], ["hint-1"])

    async def test_follow_ups_are_added_to_their_lesson(self):
        self.session.set_task("A")
        for command in ({"type": "next_hint"}, {"type": "next_hint"}, {"type": "simpler", "level": 0},
                        {"type": "ask", "level": 0, "text": " why? "}):
            self.session.on_command(command)
            await self.settle()
        self.assertEqual(self.coach.calls[2:], [("A", 0, 2, "simpler"), ("A", 0, 2, "why?")])
        self.assertEqual([b["text"] for b in self.session.hints[0] if b["kind"] == "followup"],
                         ["Объясняю проще", "Вопрос: why?"])
        self.assertEqual(len(self.session.hints[1]), 1)
        self.assertEqual(self.view()[1], ["hint-1", "hint-2"])

    async def test_bad_follow_ups_are_ignored(self):
        self.session.set_task("A")
        self.session.next_hint()
        await self.settle()
        for level in (1, -1, None, "0", True):
            self.session.on_command({"type": "simpler", "level": level})
        self.session.on_command({"type": "ask", "level": 0, "text": "  "})
        self.session.on_command({"type": "ask", "level": 0, "text": "x" * 1001})
        await self.settle()
        self.assertEqual(len(self.coach.calls), 1)

    async def test_new_task_drops_pending_follow_up(self):
        self.session.set_task("A")
        self.session.next_hint()
        await self.settle()
        self.coach.gate.clear()
        self.session.follow_up(0)
        await self.settle()
        self.session.set_task("B")
        self.coach.gate.set()
        await self.settle()
        self.assertEqual((self.session.hints, self.view()[1]), ([], []))

    async def test_error_can_be_retried(self):
        self.session.set_task("A")
        self.coach.error = RuntimeError("нет сети")
        self.session.next_hint()
        await self.settle()
        self.assertIn("нет сети", self.view()[0]["message"])
        self.coach.error = None
        self.session.next_hint()
        await self.settle()
        self.assertEqual(self.view()[1], ["hint-1"])

    async def test_bad_tasks_do_not_replace_current(self):
        self.session.save_task("A")
        for text in ("  ", "x" * (MAX_TASK_CHARS + 1)):
            self.session.save_task(text)
        self.assertEqual((self.session.task, self.file.read_text()), ("A", "A\n"))


class CoachTest(unittest.IsolatedAsyncioTestCase):
    def coach(self, texts, status="completed"):
        async def create(**kwargs):
            self.request = kwargs
            return SimpleNamespace(status=status, output_text=json.dumps(
                {"blocks": [{"kind": "code", "text": t} for t in texts]}))
        return Coach("m", "русский", client=SimpleNamespace(responses=SimpleNamespace(create=create)))

    async def test_only_requested_level_is_in_the_prompt(self):
        self.assertEqual(await self.coach(["\n    a \n", " "]).hint(
            "TASK", 1, [[{"kind": "text", "text": "seen"}]]), [{"kind": "code", "text": "    a"}])
        system, user = (m["content"] for m in self.request["input"])
        self.assertIn(LEVELS[1].prompt, system)
        self.assertNotIn(LEVELS[4].prompt, system)
        self.assertIn("TASK", user)
        self.assertIn("seen", user)

    async def test_question_reaches_the_model_only_when_asked(self):
        coach, shown = self.coach(["a"]), [[{"kind": "text", "text": "seen"}]]
        await coach.follow_up("TASK", 0, shown, "why isset?")
        self.assertIn("why isset?", self.request["input"][1]["content"])
        await coach.follow_up("TASK", 0, shown)
        self.assertNotIn("question:", self.request["input"][1]["content"])
        self.assertIn(LEVELS[0].title, self.request["input"][0]["content"])

    async def test_simpler_has_no_code_if_the_lesson_had_none(self):
        for kind, allowed in (("text", False), ("code", True)):
            coach = self.coach(["a"])
            coach._ask_model = AsyncMock(return_value=[{"kind": "text", "text": "a"}, {"kind": "code", "text": "b"}])
            blocks = await coach.follow_up("T", 0, [[{"kind": kind, "text": "x"}]])
            with self.subTest(kind=kind):
                self.assertEqual(any(b["kind"] == "code" for b in blocks), allowed)

    async def test_incomplete_or_empty_answer_is_an_error(self):
        for texts, status in (([], "completed"), (["a"], "incomplete")):
            with self.subTest(status=status), self.assertRaises(RuntimeError):
                await self.coach(texts, status).hint("T", 0, [])


if __name__ == "__main__":
    unittest.main()
