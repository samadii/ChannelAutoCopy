"""SQLite storage for forwarding deduplication and resumable Past scans."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path


class ForwardingDatabase:
    def __init__(self, path):
        self.path = Path(path)

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(self.path), timeout=30)
        connection.execute("PRAGMA busy_timeout=30000")
        return connection

    @contextmanager
    def _connection(self, immediate=False):
        connection = self._connect()
        try:
            if immediate:
                connection.execute("BEGIN IMMEDIATE")
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self):
        """Create tables and recover interrupted sends from a previous process."""
        with self._connection() as connection:
            # WAL is a database-level setting; configure it once at startup,
            # not on every concurrent worker connection.
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS forwarded_posts (
                    source_id INTEGER NOT NULL,
                    item_key TEXT NOT NULL,
                    destination_id INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'processing',
                    attempts INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (source_id, item_key, destination_id)
                )
            """)
            connection.execute("""
                CREATE TABLE IF NOT EXISTS past_progress (
                    source_id INTEGER NOT NULL,
                    scan_key TEXT NOT NULL,
                    last_message_id INTEGER NOT NULL DEFAULT 0,
                    scanned_messages INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (source_id, scan_key)
                )
            """)
            connection.execute("""
                UPDATE forwarded_posts
                SET status='failed',
                    last_error=COALESCE(last_error, 'Interrupted before completion'),
                    updated_at=CURRENT_TIMESTAMP
                WHERE status='processing'
            """)

    def claim(self, source_id, item_key, destination_id):
        """Atomically claim a new/failed item; concurrent workers cannot both claim it."""
        with self._connection(immediate=True) as connection:
            cursor = connection.execute(
                """INSERT INTO forwarded_posts
                       (source_id, item_key, destination_id, status, attempts)
                   VALUES (?, ?, ?, 'processing', 1)
                   ON CONFLICT(source_id, item_key, destination_id) DO UPDATE SET
                       status='processing',
                       attempts=forwarded_posts.attempts + 1,
                       last_error=NULL,
                       updated_at=CURRENT_TIMESTAMP
                   WHERE forwarded_posts.status='failed'""",
                (int(source_id), item_key, int(destination_id)),
            )
            return cursor.rowcount == 1

    def get_status(self, source_id, item_key, destination_id):
        with self._connection() as connection:
            row = connection.execute(
                """SELECT status FROM forwarded_posts
                   WHERE source_id=? AND item_key=? AND destination_id=?""",
                (int(source_id), item_key, int(destination_id)),
            ).fetchone()
            return row[0] if row else None

    def mark_sent(self, source_id, item_key, destination_id):
        with self._connection() as connection:
            connection.execute(
                """UPDATE forwarded_posts
                   SET status='sent', last_error=NULL, updated_at=CURRENT_TIMESTAMP
                   WHERE source_id=? AND item_key=? AND destination_id=?""",
                (int(source_id), item_key, int(destination_id)),
            )

    def mark_failed(self, source_id, item_key, destination_id, error):
        with self._connection() as connection:
            connection.execute(
                """UPDATE forwarded_posts
                   SET status='failed', last_error=?, updated_at=CURRENT_TIMESTAMP
                   WHERE source_id=? AND item_key=? AND destination_id=?""",
                (str(error)[:2000], int(source_id), item_key, int(destination_id)),
            )

    def is_sent(self, source_id, item_key, destination_id):
        return self.get_status(source_id, item_key, destination_id) == "sent"

    def get_past_progress(self, source_id, scan_key):
        with self._connection() as connection:
            row = connection.execute(
                """SELECT last_message_id, scanned_messages FROM past_progress
                   WHERE source_id=? AND scan_key=?""",
                (int(source_id), scan_key),
            ).fetchone()
            if row is None:
                return None
            return {"last_message_id": row[0], "scanned_messages": row[1]}

    def save_past_progress(self, source_id, scan_key, last_message_id, scanned_messages):
        with self._connection() as connection:
            connection.execute(
                """INSERT INTO past_progress
                       (source_id, scan_key, last_message_id, scanned_messages)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(source_id, scan_key) DO UPDATE SET
                       last_message_id=excluded.last_message_id,
                       scanned_messages=excluded.scanned_messages,
                       updated_at=CURRENT_TIMESTAMP""",
                (
                    int(source_id),
                    scan_key,
                    int(last_message_id),
                    int(scanned_messages),
                ),
            )
