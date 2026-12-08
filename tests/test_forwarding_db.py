import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from forwarding_db import ForwardingDatabase


class ForwardingDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.db_path = Path(self.temp_dir.name) / "nested" / "forwarding.sqlite3"
        self.database = ForwardingDatabase(self.db_path)
        self.database.initialize()

    def test_database_is_created_automatically(self):
        self.assertTrue(self.db_path.is_file())

    def test_sent_post_is_not_claimed_again(self):
        self.assertTrue(self.database.claim(-1001, "message:10", -1002))
        self.database.mark_sent(-1001, "message:10", -1002)

        self.assertTrue(self.database.is_sent(-1001, "message:10", -1002))
        self.assertFalse(self.database.claim(-1001, "message:10", -1002))

    def test_each_destination_is_tracked_independently(self):
        self.assertTrue(self.database.claim(-1001, "album:55", -1002))
        self.database.mark_sent(-1001, "album:55", -1002)

        self.assertFalse(self.database.claim(-1001, "album:55", -1002))
        self.assertTrue(self.database.claim(-1001, "album:55", -1003))

    def test_failed_post_can_be_retried(self):
        self.assertTrue(self.database.claim(-1001, "message:11", -1002))
        self.database.mark_failed(-1001, "message:11", -1002, "temporary error")

        self.assertTrue(self.database.claim(-1001, "message:11", -1002))
        self.database.mark_sent(-1001, "message:11", -1002)
        self.assertTrue(self.database.is_sent(-1001, "message:11", -1002))

    def test_interrupted_processing_is_recovered(self):
        self.assertTrue(self.database.claim(-1001, "message:12", -1002))
        self.database.initialize()
        self.assertTrue(self.database.claim(-1001, "message:12", -1002))

    def test_only_one_concurrent_worker_can_claim_an_album(self):
        def claim():
            database = ForwardingDatabase(self.db_path)
            return database.claim(-1001, "album:987654", -1002)

        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(lambda _: claim(), range(8)))

        self.assertEqual(sum(results), 1)

    def test_past_progress_is_persisted(self):
        self.assertIsNone(self.database.get_past_progress(-1001, "start=0;end=0;limit=0"))
        self.database.save_past_progress(-1001, "start=0;end=0;limit=0", 250, 250)

        self.assertEqual(
            self.database.get_past_progress(-1001, "start=0;end=0;limit=0"),
            {"last_message_id": 250, "scanned_messages": 250},
        )

    def test_different_past_scan_settings_have_separate_cursors(self):
        self.database.save_past_progress(-1001, "start=0;end=0;limit=0", 250, 250)

        self.assertIsNone(
            self.database.get_past_progress(-1001, "start=100;end=0;limit=0")
        )


if __name__ == "__main__":
    unittest.main()
