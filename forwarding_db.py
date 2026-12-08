"""Small SQLite store for automatic duplicate prevention."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path


class ForwardingDatabase:
    def __init__(self, path):
        self.path = Path(path)

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(self.path), timeout=30)
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA busy_timeout=30000")
        return connection

    @contextmanager
    def _connection(self):
        connection = self._connect()
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self):
        """Create the database automatically and recover interrupted attempts."""
        with self._connection() as connection:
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
            # A process may have stopped while sending. Retry these rows on the
            # next start; see README for the unavoidable send/DB atomicity caveat.
            connection.execute("""
                UPDATE forwarded_posts
                SET status='failed',
                    last_error=COALESCE(last_error, 'Interrupted before completion'),
                    updated_at=CURRENT_TIMESTAMP
                WHERE status='processing'
            """)

    def claim(self, source_id, item_key, destination_id):
        """Atomically reserve a post unless it has already been sent/in progress."""
        with self._connection() as connection:
            row = connection.execute(
                """SELECT status FROM forwarded_posts
                   WHERE source_id=? AND item_key=? AND destination_id=?""",
                (int(source_id), item_key, int(destination_id)),
            ).fetchone()

            if row and row[0] in ("sent", "processing"):
                return False

            if row:
                connection.execute(
                    """UPDATE forwarded_posts
                       SET status='processing', attempts=attempts+1,
                           last_error=NULL, updated_at=CURRENT_TIMESTAMP
                       WHERE source_id=? AND item_key=? AND destination_id=?""",
                    (int(source_id), item_key, int(destination_id)),
                )
            else:
                connection.execute(
                    """INSERT INTO forwarded_posts
                       (source_id, item_key, destination_id, status, attempts)
                       VALUES (?, ?, ?, 'processing', 1)""",
                    (int(source_id), item_key, int(destination_id)),
                )
            return True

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
        with self._connection() as connection:
            row = connection.execute(
                """SELECT 1 FROM forwarded_posts
                   WHERE source_id=? AND item_key=? AND destination_id=? AND status='sent'""",
                (int(source_id), item_key, int(destination_id)),
            ).fetchone()
            return row is not None
