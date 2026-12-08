import asyncio
import logging
import os

from decouple import config
from telethon import TelegramClient, events
from telethon.errors import FloodWaitError
from telethon.sessions import StringSession
from telethon.tl.types import (
    MessageMediaDocument,
    MessageMediaPhoto,
    MessageMediaPoll,
    MessageMediaWebPage,
)

from forwarding_db import ForwardingDatabase

logging.basicConfig(
    format="[%(levelname) 5s/%(asctime)s] %(name)s: %(message)s",
    level=logging.INFO,
)

APP_ID = config("APP_ID", cast=int)
API_HASH = config("API_HASH")
SESSION = os.environ.get("SESSION")

FROM_CHANNELS = [int(i) for i in config("FROM_CHANNEL").split()]
TO_CHANNELS = [int(i) for i in config("TO_CHANNEL").split()]

MODE = config("MODE", default="live").strip().lower()
PAST_START_ID = config("PAST_START_ID", default=0, cast=int)
PAST_END_ID = config("PAST_END_ID", default=0, cast=int)
PAST_LIMIT = config("PAST_LIMIT", default=0, cast=int)
PAST_DELAY = config("PAST_DELAY", default=1, cast=float)
DB_PATH = config("DB_PATH", default="data/forwarding.sqlite3")


def item_key(messages):
    """Stable source-side identity for a single post or an album."""
    first = messages[0]
    grouped_id = getattr(first, "grouped_id", None)
    return f"album:{grouped_id}" if grouped_id else f"message:{first.id}"


async def iter_message_groups(messages):
    """Group adjacent Telegram messages that belong to the same media album."""
    pending = []
    pending_group_id = None

    async for message in messages:
        grouped_id = getattr(message, "grouped_id", None)

        if grouped_id is None:
            if pending:
                yield pending
                pending = []
                pending_group_id = None
            yield [message]
            continue

        if pending and grouped_id != pending_group_id:
            yield pending
            pending = []

        pending_group_id = grouped_id
        pending.append(message)

    if pending:
        yield pending


async def send_post(client, messages, destination):
    """Copy one message or an entire album without a forwarded label."""
    media_messages = [
        message for message in messages
        if isinstance(message.media, (MessageMediaPhoto, MessageMediaDocument))
    ]

    if media_messages:
        caption_message = next(
            (message for message in media_messages if message.message),
            media_messages[0],
        )
        files = [message.media for message in media_messages]

        await client.send_file(
            destination,
            files if len(files) > 1 else files[0],
            caption=caption_message.message or None,
            formatting_entities=caption_message.entities,
        )
        return

    # Polls and service messages are intentionally not copied.
    if any(isinstance(message.media, MessageMediaPoll) for message in messages):
        logging.info("Skipping poll post %s", messages[0].id)
        return

    # A webpage preview is regenerated from its text in the destination.
    text_message = next((message for message in messages if message.message), None)
    if text_message:
        await client.send_message(
            destination,
            text_message.message,
            formatting_entities=text_message.entities,
            link_preview=not isinstance(text_message.media, MessageMediaWebPage),
        )


async def deliver_post(client, database, source, messages):
    """Deliver one logical post; return False if it must be retried before advancing."""
    if not messages or any(getattr(message, "action", None) for message in messages):
        return True

    key = item_key(messages)

    for destination in TO_CHANNELS:
        if not database.claim(source, key, destination):
            status = database.get_status(source, key, destination)
            if status == "sent":
                logging.info("Already sent %s from %s to %s; skipping", key, source, destination)
                continue
            logging.info(
                "Post %s from %s is currently being processed for %s; pausing scan",
                key, source, destination,
            )
            return False

        try:
            await send_post(client, messages, destination)
            database.mark_sent(source, key, destination)
            logging.info(
                "Copied %s (%s message(s)) from %s to %s",
                key, len(messages), source, destination,
            )
        except FloodWaitError as error:
            logging.warning("Flood wait: sleeping for %s seconds", error.seconds)
            await asyncio.sleep(error.seconds)
            try:
                await send_post(client, messages, destination)
                database.mark_sent(source, key, destination)
                logging.info("Copied %s to %s after FloodWait", key, destination)
            except Exception as retry_error:
                database.mark_failed(source, key, destination, retry_error)
                logging.exception("Retry failed for %s to %s", key, destination)
                return False
        except Exception as error:
            database.mark_failed(source, key, destination, error)
            logging.exception("Failed to copy %s to destination %s", key, destination)
            return False

    return True


def past_scan_key():
    """Identify a particular Past scan so changed bounds start a separate cursor."""
    return f"start={PAST_START_ID};end={PAST_END_ID};limit={PAST_LIMIT}"


async def run_past_mode(client, database):
    """Copy history oldest-first, resuming from the last fully handled album/post."""
    if await client.is_bot():
        raise RuntimeError(
            "Past mode requires a user session. Telegram bots cannot read channel history."
        )

    scan_key = past_scan_key()

    for source in FROM_CHANNELS:
        progress = database.get_past_progress(source, scan_key) or {
            "last_message_id": 0,
            "scanned_messages": 0,
        }
        last_message_id = progress["last_message_id"]
        scanned_messages = progress["scanned_messages"]

        if PAST_LIMIT and scanned_messages >= PAST_LIMIT:
            logging.info(
                "Past mode: source %s already reached PAST_LIMIT (%s messages)",
                source, PAST_LIMIT,
            )
            continue

        logging.info(
            "Past mode: source %s resumes after message %s (%s/%s messages scanned)",
            source,
            last_message_id,
            scanned_messages,
            PAST_LIMIT or "unlimited",
        )

        options = {"reverse": True}
        min_id = max(PAST_START_ID - 1, last_message_id)
        if min_id > 0:
            options["min_id"] = min_id
        if PAST_END_ID > 0:
            options["max_id"] = PAST_END_ID + 1
        # Do not pass a message limit to iter_messages: it could cut an album
        # in half. Stop only after a complete logical post has been handled.
        async for group in iter_message_groups(client.iter_messages(source, **options)):
            if not await deliver_post(client, database, source, group):
                logging.warning(
                    "Past scan paused at %s for source %s. It will retry from this post next run.",
                    item_key(group), source,
                )
                return False

            last_message_id = max(message.id for message in group)
            scanned_messages += len(group)
            database.save_past_progress(
                source, scan_key, last_message_id, scanned_messages
            )

            if PAST_DELAY > 0:
                await asyncio.sleep(PAST_DELAY)

            if PAST_LIMIT and scanned_messages >= PAST_LIMIT:
                logging.info(
                    "Reached PAST_LIMIT for source %s after a complete post/album (%s messages)",
                    source, scanned_messages,
                )
                break
        else:
            logging.info(
                "Finished source %s: %s messages scanned; cursor=%s",
                source, scanned_messages, last_message_id,
            )

    logging.info("Past mode scan finished.")
    return True


async def run_live_mode(client, database):
    """Wait for new standalone messages and complete albums."""
    async def new_message_handler(event):
        await deliver_post(client, database, event.chat_id, [event.message])

    async def album_handler(event):
        await deliver_post(client, database, event.chat_id, list(event.messages))

    client.add_event_handler(
        new_message_handler,
        events.NewMessage(
            incoming=True,
            chats=FROM_CHANNELS,
            func=lambda event: event.grouped_id is None,
        ),
    )
    client.add_event_handler(
        album_handler,
        events.Album(chats=FROM_CHANNELS),
    )

    logging.info("Live mode started. Waiting for new channel posts...")
    await client.run_until_disconnected()


async def main():
    if not SESSION:
        raise RuntimeError("SESSION environment variable is missing.")
    if not FROM_CHANNELS or not TO_CHANNELS:
        raise RuntimeError("FROM_CHANNEL and TO_CHANNEL must not be empty.")
    if set(FROM_CHANNELS).intersection(TO_CHANNELS):
        raise ValueError("A channel cannot be both a source and a destination.")
    if MODE not in ("live", "past"):
        raise ValueError("MODE must be either 'live' or 'past'.")
    if PAST_START_ID < 0 or PAST_END_ID < 0 or PAST_LIMIT < 0 or PAST_DELAY < 0:
        raise ValueError("Past mode settings cannot be negative.")
    if PAST_START_ID and PAST_END_ID and PAST_START_ID > PAST_END_ID:
        raise ValueError("PAST_START_ID cannot be greater than PAST_END_ID.")

    database = ForwardingDatabase(DB_PATH)
    database.initialize()

    client = TelegramClient(StringSession(SESSION), APP_ID, API_HASH)
    try:
        await client.start()
        logging.info("Connected to Telegram. SQLite database: %s", DB_PATH)
        if MODE == "past":
            await run_past_mode(client, database)
        else:
            await run_live_mode(client, database)
    finally:
        await client.disconnect()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.info("Stopped by user.")
    except Exception:
        logging.exception("The bot stopped because of an error.")
        raise
