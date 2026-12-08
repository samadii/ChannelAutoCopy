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


async def send_message(client, message, destination):
    """Send a message as a copy, without Telegram's forwarded label."""
    media = message.media

    if isinstance(media, MessageMediaPoll):
        logging.info("Skipping poll message %s", message.id)
        return

    if isinstance(media, (MessageMediaPhoto, MessageMediaDocument)):
        await client.send_file(
            destination,
            media,
            caption=message.message or None,
            formatting_entities=message.entities,
        )
    elif isinstance(media, MessageMediaWebPage):
        if message.message:
            await client.send_message(
                destination,
                message.message,
                formatting_entities=message.entities,
                link_preview=False,
            )
    elif message.message:
        await client.send_message(
            destination,
            message.message,
            formatting_entities=message.entities,
            link_preview=False,
        )
    else:
        logging.info("Skipping unsupported/empty message %s", message.id)


async def deliver_to_destinations(client, message):
    """Try every destination independently so one failure won't block others."""
    for destination in TO_CHANNELS:
        try:
            await send_message(client, message, destination)
            logging.info(
                "Copied message %s from %s to %s",
                message.id,
                message.chat_id,
                destination,
            )
        except FloodWaitError as error:
            logging.warning("Flood wait: sleeping for %s seconds", error.seconds)
            await asyncio.sleep(error.seconds)
            try:
                await send_message(client, message, destination)
                logging.info("Copied message %s to %s after waiting", message.id, destination)
            except Exception:
                logging.exception(
                    "Failed to copy message %s to %s after FloodWait",
                    message.id,
                    destination,
                )
        except Exception:
            logging.exception(
                "Failed to copy message %s to destination %s",
                message.id,
                destination,
            )


async def run_past_mode(client):
    """Copy existing messages, oldest first."""
    if await client.is_bot():
        raise RuntimeError(
            "Past mode requires a user session. Telegram bots cannot read channel history."
        )

    for source in FROM_CHANNELS:
        logging.info("Past mode: reading old messages from %s", source)

        options = {
            "reverse": True,
            "limit": PAST_LIMIT or None,
        }

        if PAST_START_ID > 0:
            options["min_id"] = PAST_START_ID - 1

        if PAST_END_ID > 0:
            options["max_id"] = PAST_END_ID + 1

        count = 0
        async for message in client.iter_messages(source, **options):
            # Service messages do not represent channel posts.
            if message.action:
                continue

            await deliver_to_destinations(client, message)
            count += 1

            if PAST_DELAY > 0:
                await asyncio.sleep(PAST_DELAY)

        logging.info("Finished source %s: processed %s messages", source, count)

    logging.info("Past mode completed.")


async def run_live_mode(client):
    """Wait for new posts and copy them as they arrive."""

    async def new_message_handler(event):
        if event.message.action:
            return

        await deliver_to_destinations(client, event.message)

    client.add_event_handler(
        new_message_handler,
        events.NewMessage(incoming=True, chats=FROM_CHANNELS),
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

    client = TelegramClient(StringSession(SESSION), APP_ID, API_HASH)

    try:
        await client.start()
        logging.info("Connected to Telegram.")

        if MODE == "past":
            await run_past_mode(client)
        else:
            await run_live_mode(client)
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
