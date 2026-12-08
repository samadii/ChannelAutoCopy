# ChannelAutoCopy

A lightweight Telegram channel copier built with Telethon. It copies posts without the forwarded label and supports multiple source and destination channels.

## Deploy to Heroku

[![Deploy](https://www.herokucdn.com/deploy/button.svg)](https://heroku.com/deploy?template=https://github.com/samadii/ChannelAutoCopy)

## Features

- **Live mode:** automatically copies new posts and preserves photo/video albums as albums.
- **Past mode:** copies existing posts oldest-first and keeps album grouping.
- **Past + Live mode:** buffers new posts while historical messages are copied, then processes the buffer and continues in Live mode without a handoff gap.
- **Resumable Past mode:** saves a per-source scan cursor in SQLite and resumes after the last fully handled post/album following a restart.
- Multiple source and destination channels.
- Copies text, photos, videos, documents, and captions with formatting.
- SQLite database is created automatically on first run.
- Prevents reposting items already sent to each destination, including when Past mode is run again.
- Failed deliveries are retried when Past mode reaches the failed post again.
- No database setup or extra database package is required; SQLite is included with Python.

## Environment variables

| Variable | Required | Default | Description |
|---|---:|---:|---|
| `APP_ID` | Yes | — | Telegram API ID from [my.telegram.org](https://my.telegram.org) |
| `API_HASH` | Yes | — | Telegram API Hash |
| `SESSION` | Yes | — | Telethon user StringSession |
| `FROM_CHANNEL` | Yes | — | Source channel ID(s), separated by spaces |
| `TO_CHANNEL` | Yes | — | Destination channel ID(s), separated by spaces |
| `MODE` | No | `live` | `live`, `past`, or `past_live` |
| `PAST_START_ID` | No | `0` | First message ID to include; 0 starts from the oldest available post |
| `PAST_END_ID` | No | `0` | Last message ID to include; 0 goes to the latest post |
| `PAST_LIMIT` | No | `0` | Maximum messages per source for this scan; 0 means no limit |
| `PAST_DELAY` | No | `1` | Delay in seconds between posts/albums in Past mode |
| `DB_PATH` | No | `data/forwarding.sqlite3` | SQLite database file path |

Channel IDs are separated by spaces:

```env
FROM_CHANNEL=-1001111111111 -1002222222222
TO_CHANNEL=-1003333333333
```

## Live mode

```env
MODE=live
```

The worker stays connected and copies new posts. Album messages are collected by Telethon's album event and sent together as one album. The database claim is atomic, so two handlers/processes cannot both reserve the same source post for the same destination.

## Past mode and resume

```env
MODE=past
PAST_START_ID=0
PAST_END_ID=0
PAST_LIMIT=0
PAST_DELAY=1
```

Past mode reads history oldest-first. Messages sharing Telegram's album group ID are sent together as one album. The start and end IDs are inclusive.

After each complete post/album has been handled successfully for every destination, its last message ID and scanned-message count are saved in SQLite. If the worker stops or restarts, the next Past run continues after that cursor instead of scanning from the beginning.

If a post fails for any destination, the cursor does not move past it. The next run retries that post; destinations that already received it are skipped using their individual sent records. Changing `PAST_START_ID`, `PAST_END_ID`, or `PAST_LIMIT` creates a separate scan cursor, so a different range does not inherit the previous range's progress.

`PAST_LIMIT` counts Telegram messages, not albums. Its count is preserved across restarts for the same scan settings.

Past mode requires a user StringSession. Telegram bot accounts cannot read channel history. The account must have access to every source channel and permission to post in every destination channel.

## Past + Live mode

```env
MODE=past_live
PAST_START_ID=0
PAST_END_ID=0
PAST_LIMIT=0
PAST_DELAY=1
```

This mode registers the Live event handlers before starting the Past scan. New standalone posts and complete albums arriving during the historical scan are held in an in-memory queue, while Past mode continues using its persistent SQLite resume cursor.

Only after the Past scan completes successfully does the queue consumer start. It processes the captured posts sequentially, then keeps consuming new posts as they arrive. The same database duplicate protection applies during both phases, so a post observed by both the history iterator and the Live event handler is sent only once per destination.

If the Past scan fails, the worker does not switch to Live mode. It stops so the next restart can resume from the last successfully completed historical post. The queued in-memory events are rebuilt by the next run's Past scan where they fall within the configured history range.

For restart-safe catch-up, `past_live` requires `PAST_END_ID=0` and `PAST_LIMIT=0`. A fixed end ID or message limit would leave messages received during a later downtime outside the next Past scan. You can still set `PAST_START_ID` to choose where the initial history scan begins.

The queue is held in memory during catch-up. Keep the worker running and ensure the host has enough memory if the source channels are very active. If the process restarts during catch-up, the in-memory queue is discarded, but the persistent Past cursor lets the next run fetch those messages again from channel history. As with all modes, the SQLite database must be on persistent storage to preserve sent records and the Past cursor across restarts.

## Automatic duplicate prevention

The SQLite database is initialized automatically at startup. It records each source post (or album) separately for each destination. New and failed items are claimed with one atomic SQLite operation; only one concurrent handler can claim an item. Once an item is marked as sent, later Live/Past runs skip it.

The database is deliberately kept local and small. No extra service or manual database creation is needed.

**Persistence is important:** on Railway or another ephemeral host, attach a persistent volume and set `DB_PATH` to a file inside that volume (for example, `/data/forwarding.sqlite3`). Without persistent storage, both duplicate protection and Past resume progress can be lost when the container is replaced.

There is an unavoidable small crash window between Telegram accepting a post and SQLite recording the success. If the process is killed in that exact window, the post may be sent again after restart. Telegram does not provide an idempotency key for ordinary message sends, so absolute exactly-once delivery cannot be guaranteed.

## Local Deploying

1. Clone the repo
   ```
   git clone https://github.com/samadii/ChannelAutoCopy
   ```

2. Enter the directory
   ```
   cd ChannelAutoCopy
   ```
  
3. Install all requirements using pip.
   ```
   pip3 install -r requirements.txt
   ```

4. Run the file
   ```
   python3 main.py
   ```

## CI

GitHub Actions runs on every push and pull request. It uses Python 3.11, installs the requirements, compiles the Python files, and runs the unit tests.
