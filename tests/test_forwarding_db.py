import sqlite3
import tempfile
import unittest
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


if __name__ == "__main__":
    unittest.main()
