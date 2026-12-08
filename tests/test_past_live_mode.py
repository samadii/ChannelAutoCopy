import asyncio
import os
import unittest

os.environ.setdefault("APP_ID", "1")
os.environ.setdefault("API_HASH", "test")
os.environ.setdefault("FROM_CHANNEL", "-1001")
os.environ.setdefault("TO_CHANNEL", "-1002")

from main import register_live_handlers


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

    def add_event_handler(self, callback, event_builder):
        self.handlers.append((callback, event_builder))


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


if __name__ == "__main__":
    unittest.main()
