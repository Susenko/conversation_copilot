import asyncio
import unittest

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.web.hub import Card, Hub
from app.web.server import create_app

BASE = "http://127.0.0.1:8765"


def card(card_id, text="x"):
    return Card(card_id, "copilot", "hint", "t", [text])


def drain(queue):
    return [queue.get_nowait() for _ in range(queue.qsize())]


class HubTest(unittest.IsolatedAsyncioTestCase):
    async def test_same_id_replaces_card_in_place(self):
        hub = Hub()
        for item in (card("a", "old"), card("b"), card("a", "new")):
            hub.publish(item)
        self.assertEqual([(m["id"], m["lines"]) for m in drain(hub.subscribe())],
                         [("a", ["new"]), ("b", ["x"])])

    async def test_history_is_bounded(self):
        hub = Hub(history=2)
        for name in "abc":
            hub.publish(card(name))
        self.assertEqual([m["id"] for m in drain(hub.subscribe())], ["b", "c"])

    async def test_slow_tab_drops_oldest(self):
        hub = Hub(history=1, queue_size=2)
        queue = hub.subscribe()
        for name in "abc":
            hub.publish(card(name))
        self.assertEqual([m["id"] for m in drain(queue)], ["b", "c"])

    def test_unknown_kind_is_rejected(self):
        with self.assertRaises(ValueError):
            Card("a", "copilot", "debrief")


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.hub = Hub()
        self.hub.publish(card("a", "<b>text</b>"))
        self.client = TestClient(create_app(self.hub), base_url=BASE)

    def connect(self, **headers):
        return self.client.websocket_connect(f"{BASE.replace('http', 'ws')}/ws", headers=headers)

    @staticmethod
    def finish(ws):
        """Дать обработчику завершиться: TestClient при выходе сразу его отменяет."""
        ws.close()
        ws.portal.call(asyncio.sleep, 0.05)

    def test_page_is_served(self):
        page = self.client.get("/").text
        self.assertIn("app.js", page)
        self.assertIn('type="module"', page)
        self.assertEqual(self.client.get("/practice.mjs").status_code, 200)

    def test_foreign_host_is_rejected(self):
        self.assertEqual(self.client.get("/", headers={"host": "evil.example"}).status_code, 400)

    def test_own_page_gets_cards(self):
        with self.connect(origin=BASE) as ws:
            self.assertEqual(ws.receive_json()["lines"], ["<b>text</b>"])
            self.finish(ws)

    def test_commands_reach_the_session(self):
        received = []
        self.client = TestClient(create_app(self.hub, on_command=received.append), base_url=BASE)
        with self.connect(origin=BASE) as ws:
            for text in ("not json", "[]", '{"v": 2, "type": "next_hint"}', '{"v": 1, "type": "next_hint"}'):
                ws.send_text(text)
            self.finish(ws)
        self.assertEqual(received, [{"v": 1, "type": "next_hint"}])

    def test_foreign_or_missing_origin_is_rejected(self):
        for headers in ({"origin": "http://evil.example"}, {}):
            with self.subTest(headers=headers), self.assertRaises(WebSocketDisconnect):
                with self.connect(**headers):
                    pass


if __name__ == "__main__":
    unittest.main()
