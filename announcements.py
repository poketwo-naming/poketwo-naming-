"""Automatic update announcements for the Poketwo Naming server."""
import asyncio
import discord


ANNOUNCEMENT_CHANNEL_ID = 1574489953444827146
ANNOUNCEMENT_ROLE_ID = 1574502724370825286
ANNOUNCEMENT_STATE_KEY = "automatic_update_announcement"
ANNOUNCEMENT_VERSION_KEY = "automatic_update_announcement_version"
PENDING_MESSAGE_STATE_KEY = "automatic_update_pending_message"
UPDATE_ANNOUNCEMENT_VERSION = "2026-12-21-special-reserve-list"
# Replace this summary for each update instead of appending previous updates.
UPDATE_ANNOUNCEMENT = (
    "**Special reserves and recognition fixes**\n"
    "• Added member-accessible `v!startspecial #channel` with 20 claim buttons for categories 1-5 "
    "through 96-100.\n"
    "• Users can claim a category, then use `v!add <pokemon>` and "
    "`v!remove <pokemon>` for up to 5 Pokémon.\n"
    "• Added a configurable claim-message channel, claimant-only Release buttons, "
    "reserve-list syncing, duplicate-Pokémon protection, `v!end` organization closure, "
    "and category-first `v!list` output."
)


async def post_update_announcement(bot, cog) -> bool:
    """Send and automatically publish the latest update once."""
    bot_state = cog.bot_state

    bot_state.pop("last_update_announcement", None)
    bot_state.pop("pending_update_publication", None)

    if (
        bot_state.get(ANNOUNCEMENT_STATE_KEY) == UPDATE_ANNOUNCEMENT
        and bot_state.get(ANNOUNCEMENT_VERSION_KEY) == UPDATE_ANNOUNCEMENT_VERSION
        and bot_state.get(PENDING_MESSAGE_STATE_KEY) is None
    ):
        return False

    content = f"<@&{ANNOUNCEMENT_ROLE_ID}> {UPDATE_ANNOUNCEMENT}"
    channel = bot.get_channel(ANNOUNCEMENT_CHANNEL_ID)
    if channel is None:
        channel = await bot.fetch_channel(ANNOUNCEMENT_CHANNEL_ID)
    if not isinstance(channel, discord.TextChannel):
        raise TypeError(
            f"Announcement channel {ANNOUNCEMENT_CHANNEL_ID} is not a text channel"
        )

    pending_id = bot_state.get(PENDING_MESSAGE_STATE_KEY)
    if pending_id is not None:
        if not isinstance(pending_id, int):
            bot_state.pop(PENDING_MESSAGE_STATE_KEY, None)
            cog.save_bot_state()
        else:
            message = await channel.fetch_message(pending_id)
            if not getattr(message.flags, "crossposted", False):
                await message.publish()
            bot_state.pop(PENDING_MESSAGE_STATE_KEY)
            if message.content == content:
                bot_state[ANNOUNCEMENT_STATE_KEY] = UPDATE_ANNOUNCEMENT
                bot_state[ANNOUNCEMENT_VERSION_KEY] = UPDATE_ANNOUNCEMENT_VERSION
            cog.save_bot_state()
            if (
                bot_state.get(ANNOUNCEMENT_STATE_KEY) == UPDATE_ANNOUNCEMENT
                and bot_state.get(ANNOUNCEMENT_VERSION_KEY)
                == UPDATE_ANNOUNCEMENT_VERSION
            ):
                return message.content == content

    message = await channel.send(
        content,
        allowed_mentions=discord.AllowedMentions(
            roles=[discord.Object(id=ANNOUNCEMENT_ROLE_ID)],
            users=False,
            everyone=False,
        ),
    )

    bot_state[PENDING_MESSAGE_STATE_KEY] = message.id
    cog.save_bot_state()

    if not getattr(message.flags, "crossposted", False):
        await message.publish()

    bot_state.pop(PENDING_MESSAGE_STATE_KEY)
    bot_state[ANNOUNCEMENT_STATE_KEY] = UPDATE_ANNOUNCEMENT
    bot_state[ANNOUNCEMENT_VERSION_KEY] = UPDATE_ANNOUNCEMENT_VERSION
    cog.save_bot_state()
    return True


async def run_update_announcement(bot, retries: int = 12, delay_seconds: float = 5) -> None:
    """Retry startup announcement failures until a send/publish succeeds."""
    for attempt in range(retries):
        cog = bot.get_cog("PokéTwoNamingBot")
        if cog is None:
            if attempt + 1 < retries:
                await asyncio.sleep(delay_seconds)
            continue
        try:
            if await post_update_announcement(bot, cog):
                print("✅ Update announcement sent and published")
            else:
                print("ℹ️ Update announcement is already current")
            return
        except Exception as error:
            print(
                f"⚠️ Could not send/publish update announcement "
                f"(attempt {attempt + 1}/{retries}): {error}"
            )
            if attempt + 1 < retries:
                await asyncio.sleep(delay_seconds)
