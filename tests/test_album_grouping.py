import asyncio
import os
import unittest

# main.py reads its runtime settings at import time; provide harmless test values.
os.environ.setdefault("APP_ID", "1")
os.environ.setdefault("API_HASH", "test")
os.environ.setdefault("FROM_CHANNEL", "-1001")
os.environ.setdefault("TO_CHANNEL", "-1002")

from main import iter_message_groups, item_key


class FakeMessage:
    def __init__(self, message_id, grouped_id=None):
        self.id = message_id
        self.grouped_id = grouped_id


async def fake_messages(messages):
    for message in messages:
        yield message


class AlbumGroupingTests(unittest.TestCase):
    def test_adjacent_album_messages_are_grouped(self):
        messages = [
            FakeMessage(1),
            FakeMessage(2, 100),
            FakeMessage(3, 100),
            FakeMessage(4, 100),
            FakeMessage(5),
            FakeMessage(6, 200),
            FakeMessage(7, 200),
        ]
        groups = asyncio.run(
            collect_groups(fake_messages(messages))
        )
        self.assertEqual(
            [[message.id for message in group] for group in groups],
            [[1], [2, 3, 4], [5], [6, 7]],
        )
        self.assertEqual(item_key(groups[1]), "album:100")
        self.assertEqual(item_key(groups[0]), "message:1")


async def collect_groups(messages):
    return [group async for group in iter_message_groups(messages)]


if __name__ == "__main__":
    unittest.main()
