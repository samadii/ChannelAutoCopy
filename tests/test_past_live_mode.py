import asyncio
import os
import unittest
from unittest.mock import patch

os.environ.setdefault("APP_ID", "1")
os.environ.setdefault("API_HASH", "test")
os.environ.setdefault("FROM_CHANNEL", "-1001")
os.environ.setdefault("TO_CHANNEL", "-1002")

from main import register_live_handlers, run_past_live_mode


class FakeMessage:
    def __init__(self, message_id, grouped_id=None):
        self.id = message_id
        self.grouped_id = grouped_id


class FakeEvent:
    def __init__(self, chat_id, message=None, messages=None):
        self.chat_id = chat_id
        self.message = message
        self.messages = messages or []
        self.grouped_id = getattr(message, "grouped_id", None)


class FakeClient:
    def __init__(self):
        self.handlers = []
        self.live_started = False

    def add_event_handler(self, callback, event_builder):
        self.handlers.append((callback, event_builder))

    async def is_bot(self):
        return False

    async def run_until_disconnected(self):
        self.live_started = True
        # Let the queue consumer handle all events collected during Past.
        for _ in range(20):
            await asyncio.sleep(0)
            if self.delivered_count() == 2:
                return

    def delivered_count(self):
        return getattr(self, "_delivered_count", 0)


class PastLiveQueueTests(unittest.TestCase):
    def test_handlers_enqueue_standalone_posts_and_whole_albums(self):
        async def scenario():
            client = FakeClient()
            queue = asyncio.Queue()

            async def enqueue(source, messages):
                await queue.put((source, messages))

            register_live_handlers(client, enqueue)
            self.assertEqual(len(client.handlers), 2)

            standalone = FakeMessage(10)
            await client.handlers[0][0](FakeEvent(-1001, message=standalone))

            album = [FakeMessage(11, 777), FakeMessage(12, 777)]
            await client.handlers[1][0](FakeEvent(-1001, messages=album))

            first = await queue.get()
            second = await queue.get()

            self.assertEqual(first, (-1001, [standalone]))
            self.assertEqual(second, (-1001, album))

        asyncio.run(scenario())

    def test_past_live_drains_posts_captured_during_past_then_stays_live(self):
        async def scenario():
            client = FakeClient()
            database = object()
            delivered = []

            async def fake_past_scan(active_client, active_database):
                # The handlers are already registered before Past begins.
                standalone = FakeMessage(20)
                album = [FakeMessage(21, 888), FakeMessage(22, 888)]
                await active_client.handlers[0][0](
                    FakeEvent(-1001, message=standalone)
                )
                await active_client.handlers[1][0](
                    FakeEvent(-1001, messages=album)
                )
                return True

            async def fake_deliver(active_client, active_database, source, messages):
                delivered.append((source, messages))
                client._delivered_count = len(delivered)
                return True

            with patch("main.run_past_mode", side_effect=fake_past_scan), patch(
                "main.deliver_post", side_effect=fake_deliver
            ):
                await run_past_live_mode(client, database)

            self.assertTrue(client.live_started)
            self.assertEqual(len(delivered), 2)
            self.assertEqual(delivered[0][1][0].id, 20)
            self.assertEqual([m.id for m in delivered[1][1]], [21, 22])

        asyncio.run(scenario())

    def test_failed_past_scan_does_not_start_live_phase(self):
        async def scenario():
            client = FakeClient()

            async def failed_past_scan(active_client, active_database):
                return False

            with patch("main.run_past_mode", side_effect=failed_past_scan):
                with self.assertRaises(RuntimeError):
                    await run_past_live_mode(client, object())

            self.assertFalse(client.live_started)

        asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
