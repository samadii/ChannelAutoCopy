# ChannelAutoForward

A lightweight Telegram channel copier built with Telethon. It copies posts without the forwarded label and supports multiple source and destination channels.

## Features

- **Live mode:** automatically copies new posts and preserves photo/video albums as albums.
- **Past mode:** copies existing posts oldest-first and keeps album grouping.
- Multiple source and destination channels.
- Copies text, photos, videos, documents, and captions with formatting.
- SQLite database is created automatically on first run.
- Prevents reposting items already sent to each destination, including when Past mode is run again.
- Failed deliveries are recorded and can be retried automatically when the same post is scanned again in Past mode.
- No database setup or extra database package is required; SQLite is included with Python.

## Environment variables

| Variable | Required | Default | Description |
|---|---:|---:|---|
| `APP_ID` | Yes | — | Telegram API ID from [my.telegram.org](https://my.telegram.org) |
| `API_HASH` | Yes | — | Telegram API Hash |
| `SESSION` | Yes | — | Telethon user StringSession |
| `FROM_CHANNEL` | Yes | — | Source channel ID(s), separated by spaces |
| `TO_CHANNEL` | Yes | — | Destination channel ID(s), separated by spaces |
| `MODE` | No | `live` | `live` or `past` |
| `PAST_START_ID` | No | `0` | First message ID to include; 0 starts from the oldest available post |
| `PAST_END_ID` | No | `0` | Last message ID to include; 0 goes to the latest available post |
| `PAST_LIMIT` | No | `0` | Maximum messages per source; 0 means no limit |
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

The worker stays connected and copies new posts. Album messages are collected by Telethon's album event and sent together as one album.

## Past mode

```env
MODE=past
PAST_START_ID=0
PAST_END_ID=0
PAST_LIMIT=0
PAST_DELAY=1
```

Past mode reads history oldest-first. Messages sharing Telegram's album group ID are sent together as one album. The start and end IDs are inclusive.

Past mode requires a user StringSession. Telegram bot accounts cannot read channel history. The account must have access to every source channel and permission to post in every destination channel.

## Automatic duplicate prevention

The SQLite database is initialized automatically at startup. It records each source post (or album) separately for each destination. Once an item is marked as sent, later Live/Past runs skip it.

The database is deliberately kept local and small. No extra service or manual database creation is needed.

**Persistence is important:** on Railway or another ephemeral host, attach a persistent volume and set `DB_PATH` to a file inside that volume (for example, `/data/forwarding.sqlite3`). Without persistent storage, the database can disappear when the container is replaced, and duplicate protection will be lost.

There is an unavoidable small crash window between Telegram accepting a post and SQLite recording the success. If the process is killed in that exact window, the post may be sent again after restart. Telegram does not provide an idempotency key for ordinary message sends, so absolute exactly-once delivery cannot be guaranteed.

## Deploy

The repository includes a worker Procfile:

```text
worker: python3 main.py
```

Install dependencies:

```bash
pip install -r requirements.txt
```

## CI

GitHub Actions runs on every push and pull request. It uses Python 3.11, installs the requirements, compiles the Python files, and runs the unit tests.
