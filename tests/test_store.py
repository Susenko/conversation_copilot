import unittest

from app.conversation.store import ConversationStore, Utterance


def u(channel, item_id, t, text="x"):
    return Utterance(channel=channel, item_id=item_id, text=text, started_at=t)


class ConversationStoreTest(unittest.TestCase):
    def test_orders_by_audio_start_not_arrival(self):
        store = ConversationStore()
        store.add(u("them", "b", 2.0))
        store.add(u("me", "a", 1.0))  # completed later, spoken earlier
        self.assertEqual([x.item_id for x in store.recent()], ["a", "b"])

    def test_pending_them_joins_turns_after_last_me(self):
        store = ConversationStore()
        store.add(u("them", "q0", 0.0))
        store.add(u("me", "m1", 1.0))
        store.add(u("them", "t1", 2.0))
        store.add(u("them", "t2", 3.0))
        self.assertEqual([x.item_id for x in store.pending_them()], ["t1", "t2"])

    def test_pending_them_empty_when_me_spoke_last(self):
        store = ConversationStore()
        store.add(u("them", "t1", 0.0))
        store.add(u("me", "m1", 1.0))
        self.assertEqual(store.pending_them(), [])

    def test_pending_them_is_bounded(self):
        store = ConversationStore()
        for i in range(5):
            store.add(u("them", f"t{i}", float(i)))
        self.assertEqual([x.item_id for x in store.pending_them(max_items=3)], ["t2", "t3", "t4"])


if __name__ == "__main__":
    unittest.main()
