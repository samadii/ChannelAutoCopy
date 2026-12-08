# ChannelAutoForward

A lightweight Telegram channel copier built with Telethon. It copies posts without the forwarded label and supports multiple source and destination channels.

## Features

- **Live mode:** automatically copies new posts.
- **Past mode:** copies existing posts, oldest first.
- Multiple source and destination channels.
- Copies text, photos, and documents (including videos and audio) with captions and text formatting.
- A failure at one destination does not prevent delivery to other destinations.
- No database or extra forwarding framework.

## Environment variables

| Variable | Required | Default | Description |
|---|---:|---:|---|
| `APP_ID` | Yes | — | Telegram API ID from [my.telegram.org](https://my.telegram.org) |
| `API_HASH` | Yes | — | Telegram API Hash |
| `SESSION` | Yes | — | Telethon **user** StringSession |
| `FROM_CHANNEL` | Yes | — | Source channel ID(s), separated by spaces |
| `TO_CHANNEL` | Yes | — | Destination channel ID(s), separated by spaces |
| `MODE` | No | `live` | `live` or `past` |
| `PAST_START_ID` | No | `0` | First message ID to include in past mode; 0 starts from the oldest available post |
| `PAST_END_ID` | No | `0` | Last message ID to include; 0 goes to the latest available post |
| `PAST_LIMIT` | No | `0` | Maximum messages per source; 0 means no limit |
| `PAST_DELAY` | No | `1` | Delay in seconds between messages in past mode |

Channel IDs should be separated by spaces, for example:

```env
FROM_CHANNEL=-1001111111111 -1002222222222
TO_CHANNEL=-1003333333333
```

## Run in live mode

Set:

```env
MODE=live
```

The worker stays connected and copies new posts as they arrive.

## Run in past mode

Set:

```env
MODE=past
```

Past mode reads the available history from oldest to newest, copies it to the destination channel(s), and exits when finished.

You can optionally restrict the message ID range:

```env
MODE=past
PAST_START_ID=100
PAST_END_ID=500
PAST_LIMIT=0
PAST_DELAY=1
```

The start and end IDs are inclusive. The limit applies separately to each source channel.

**Important:** Past mode requires a user StringSession. Telegram bot accounts cannot read a channel's message history. The account must have access to each source channel and permission to post in each destination channel.

## Notes

- Run either `live` or `past` in a worker at a time.
- Running past mode again copies the selected history again; this lightweight version does not keep a database of already copied message IDs.
- Polls and service messages are skipped.
- Media albums are copied as individual messages in this initial version.

## Deploy

The repository includes a `Procfile` for worker-based hosting:

```text
worker: python3 main.py
```

Install dependencies:

```bash
pip install -r requirements.txt
```
