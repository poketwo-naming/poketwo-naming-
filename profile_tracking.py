"""Track catch and Pokémon unboxing statistics for player profiles."""
import asyncio
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
import logging
import os
from pathlib import Path
import re
import sqlite3
import time

import discord

from starboard import message_text, parse_catch, parse_missingno_catch


PROFILE_DATABASE_FILE = os.getenv(
    "PROFILE_DATABASE_FILE",
    "data/profile_stats.sqlite3",
)
LOW_IV_THRESHOLD = 10.0
HIGH_IV_THRESHOLD = 90.0
BOX_COMMAND_PATTERN = re.compile(r"^o(?:pen)?(?:\s+[\w.-]+)+$", re.IGNORECASE)
BOX_OPENING_PATTERN = re.compile(
    r"\bopening\s+\d+\b.*\bboxes?\b",
    re.IGNORECASE | re.DOTALL,
)
SHINY_PATTERN = re.compile(
    r"✨|\bshiny\b|<a?:[a-z0-9_]*shiny[a-z0-9_]*:\d+>",
    re.IGNORECASE,
)
IV_PATTERN = re.compile(r"(?:\bIV\s*:\s*)?(\d+(?:\.\d+)?)\s*%", re.IGNORECASE)
LEVEL_PATTERN = re.compile(r"\blevel\s+(\d+)\b", re.IGNORECASE)


@dataclass(frozen=True)
class ProfileRecord:
    pokemon: str
    level: int | None
    gender: str
    iv: float


@dataclass(frozen=True)
class ProfileStats:
    catches: int
    shiny_catches: int
    low_iv_catches: int
    high_iv_catches: int
    gmax_catches: int
    missingno_catches: int
    highest_iv: ProfileRecord | None
    lowest_iv: ProfileRecord | None
    highest_shiny_iv: ProfileRecord | None
    lowest_shiny_iv: ProfileRecord | None
    pokemon_unboxed: int
    shiny_unboxes: int
    low_iv_unboxes: int
    high_iv_unboxes: int
    highest_unboxed_iv: ProfileRecord | None
    lowest_unboxed_iv: ProfileRecord | None


@dataclass(frozen=True)
class UnboxedPokemon:
    pokemon: str
    level: int | None
    iv: float | None
    shiny: bool


@dataclass(frozen=True)
class BackfillProgress:
    channel: str
    channels_done: int
    channels_total: int
    messages_scanned: int
    catches_found: int


def parse_unboxed_pokemon(
    message,
    known_names: tuple[str, ...],
) -> list[UnboxedPokemon]:
    """Extract Pokémon rewards from a Pokétwo mystery-box response."""
    text = message_text(message)
    if not BOX_OPENING_PATTERN.search(text):
        return []

    rewards_match = re.search(r"\brewards?\s+received\b", text, re.IGNORECASE)
    if rewards_match is None:
        return []

    rewards_text = text[rewards_match.end():]
    rewards = []
    for line in rewards_text.splitlines():
        matches = []
        for name in known_names:
            match = re.search(
                rf"(?<![\w]){re.escape(name)}(?![\w])",
                line,
                re.IGNORECASE,
            )
            if match is not None:
                matches.append((match.start(), match.end(), name))
        matches.sort(key=lambda item: (item[0], -(item[1] - item[0])))

        selected_matches = []
        for match in matches:
            if any(
                match[0] < selected[1] and match[1] > selected[0]
                for selected in selected_matches
            ):
                continue
            selected_matches.append(match)

        for _, _, name in selected_matches:
            iv_match = IV_PATTERN.search(line)
            level_match = LEVEL_PATTERN.search(line)
            rewards.append(
                UnboxedPokemon(
                    pokemon=name,
                    level=int(level_match.group(1)) if level_match else None,
                    iv=float(iv_match.group(1)) if iv_match else None,
                    shiny=bool(SHINY_PATTERN.search(line)),
                )
            )
    return rewards


class ProfileTrackingService:
    """Persist per-server catches and unboxed Pokémon in SQLite."""

    def __init__(self, poketwo_bot_id: int, database_file: str | Path | None = None):
        self.poketwo_bot_id = poketwo_bot_id
        self.database_file = Path(database_file or PROFILE_DATABASE_FILE)
        self.database_file.parent.mkdir(parents=True, exist_ok=True)
        self.pending_box_openers: dict[int, deque[tuple[int, float]]] = {}
        self.known_pokemon_names: tuple[str, ...] = ()
        self._initialize_database()

    def set_known_pokemon_names(self, names) -> None:
        self.known_pokemon_names = tuple(
            sorted(
                {str(name) for name in names if name},
                key=lambda name: (-len(name), name.casefold()),
            )
        )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.database_file, timeout=10)

    def _initialize_database(self) -> None:
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS catches (
                    guild_id INTEGER NOT NULL,
                    message_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    pokemon TEXT NOT NULL,
                    level INTEGER NOT NULL,
                    iv REAL,
                    gender TEXT NOT NULL,
                    shiny INTEGER NOT NULL,
                    gmax INTEGER NOT NULL,
                    missingno INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (guild_id, message_id)
                );
                CREATE INDEX IF NOT EXISTS catches_by_user
                    ON catches (guild_id, user_id);
                CREATE TABLE IF NOT EXISTS unboxes (
                    guild_id INTEGER NOT NULL,
                    message_id INTEGER NOT NULL,
                    reward_index INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    pokemon TEXT NOT NULL,
                    level INTEGER,
                    iv REAL,
                    shiny INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    PRIMARY KEY (guild_id, message_id, reward_index)
                );
                CREATE INDEX IF NOT EXISTS unboxes_by_user
                    ON unboxes (guild_id, user_id);
                CREATE TABLE IF NOT EXISTS box_openings (
                    guild_id INTEGER NOT NULL,
                    message_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    PRIMARY KEY (guild_id, message_id)
                );
                CREATE TABLE IF NOT EXISTS scanned_channels (
                    guild_id INTEGER NOT NULL,
                    channel_id INTEGER NOT NULL,
                    PRIMARY KEY (guild_id, channel_id)
                );
                CREATE TABLE IF NOT EXISTS profile_migrations (
                    name TEXT PRIMARY KEY
                );
                """
            )
            migration = connection.execute(
                "INSERT OR IGNORE INTO profile_migrations (name) VALUES (?)",
                ("rescan_missingno_unknown_values",),
            )
            if migration.rowcount:
                connection.execute("DELETE FROM scanned_channels")
            migration = connection.execute(
                "INSERT OR IGNORE INTO profile_migrations (name) VALUES (?)",
                ("missingno_embed_parser_v2",),
            )
            if migration.rowcount:
                connection.execute("DELETE FROM scanned_channels")

    @staticmethod
    def _message_timestamp(message) -> str:
        created_at = getattr(message, "created_at", None)
        return created_at.isoformat() if created_at is not None else ""

    @staticmethod
    def _user_id(message) -> int | None:
        author = getattr(message, "author", None)
        user_id = getattr(author, "id", None)
        return int(user_id) if user_id is not None else None

    @staticmethod
    def _guild_id(message) -> int | None:
        guild = getattr(message, "guild", None)
        guild_id = getattr(guild, "id", None)
        return int(guild_id) if guild_id is not None else None

    def _record_catch(self, message, guild_id: int) -> bool:
        catch = parse_missingno_catch(message) or parse_catch(message)
        user_id = catch.user_id if catch is not None else None
        if catch is None or user_id is None or not str(user_id).isdecimal():
            if catch is not None and user_id is not None:
                logging.getLogger(__name__).warning(
                    "Could not attribute catch message %s to a unique user",
                    getattr(message, "id", "unknown"),
                )
            return False

        try:
            iv = float(catch.iv_text)
        except (TypeError, ValueError):
            iv = None
        is_missingno = catch.pokemon.casefold().startswith("missingno")
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO catches (
                    guild_id, message_id, user_id, pokemon, level, iv, gender,
                    shiny, gmax, missingno, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (guild_id, message_id) DO UPDATE SET
                    user_id = excluded.user_id,
                    pokemon = excluded.pokemon,
                    level = excluded.level,
                    iv = excluded.iv,
                    gender = excluded.gender,
                    shiny = excluded.shiny,
                    gmax = excluded.gmax,
                    missingno = excluded.missingno,
                    created_at = excluded.created_at
                """,
                (
                    guild_id,
                    int(message.id),
                    int(user_id),
                    catch.pokemon,
                    # The existing schema requires a level; 0 means unknown.
                    catch.level if catch.level is not None else 0,
                    iv,
                    catch.gender,
                    int(catch.shiny),
                    int(catch.gigantamax),
                    int(is_missingno),
                    self._message_timestamp(message),
                ),
            )
        return True

    def _box_opening_user(self, message, channel_id: int) -> int | None:
        reference = getattr(message, "reference", None)
        referenced = getattr(reference, "resolved", None)
        referenced_user_id = self._user_id(referenced) if referenced else None
        if (
            referenced_user_id is not None
            and getattr(getattr(referenced, "author", None), "bot", False) is False
        ):
            pending_openers = self.pending_box_openers.get(channel_id)
            if pending_openers:
                pending_openers.popleft()
                if not pending_openers:
                    self.pending_box_openers.pop(channel_id, None)
            return referenced_user_id

        guild_id = self._guild_id(message)
        if guild_id is not None:
            with self._connect() as connection:
                row = connection.execute(
                    """
                    SELECT user_id FROM box_openings
                    WHERE guild_id = ? AND message_id = ?
                    """,
                    (guild_id, int(message.id)),
                ).fetchone()
            if row is not None:
                return int(row[0])

        pending_openers = self.pending_box_openers.get(channel_id)
        if not pending_openers:
            return None
        now = time.monotonic()
        while pending_openers and now - pending_openers[0][1] > 120:
            pending_openers.popleft()
        if not pending_openers:
            self.pending_box_openers.pop(channel_id, None)
            return None
        user_id, _ = pending_openers.popleft()
        if not pending_openers:
            self.pending_box_openers.pop(channel_id, None)
        return user_id

    def _record_unboxes(self, message, guild_id: int) -> int:
        text = message_text(message)
        if not BOX_OPENING_PATTERN.search(text):
            return 0

        channel = getattr(message, "channel", None)
        channel_id = getattr(channel, "id", None)
        if channel_id is None:
            return 0
        user_id = self._box_opening_user(message, int(channel_id))
        if user_id is None:
            logging.getLogger(__name__).warning(
                "Could not attribute Pokétwo box opening message %s to a user",
                getattr(message, "id", "unknown"),
            )
            return 0

        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO box_openings (guild_id, message_id, user_id)
                VALUES (?, ?, ?)
                ON CONFLICT (guild_id, message_id) DO UPDATE SET
                    user_id = excluded.user_id
                """,
                (guild_id, int(message.id), user_id),
            )
        rewards = parse_unboxed_pokemon(message, self.known_pokemon_names)
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM unboxes WHERE guild_id = ? AND message_id = ?",
                (guild_id, int(message.id)),
            )
            for index, reward in enumerate(rewards):
                connection.execute(
                    """
                    INSERT INTO unboxes (
                        guild_id, message_id, reward_index, user_id, pokemon,
                        level, iv, shiny, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        guild_id,
                        int(message.id),
                        index,
                        user_id,
                        reward.pokemon,
                        reward.level,
                        reward.iv,
                        int(reward.shiny),
                        self._message_timestamp(message),
                    ),
                )
        self.pending_box_openers.pop(int(channel_id), None)
        return len(rewards)

    def record_message(self, message) -> bool:
        """Record a message and return whether it was a recognized catch."""
        guild_id = self._guild_id(message)
        if guild_id is None:
            return False

        author = getattr(message, "author", None)
        author_id = getattr(author, "id", None)
        if author_id == self.poketwo_bot_id:
            caught = self._record_catch(message, guild_id)
            self._record_unboxes(message, guild_id)
            return caught

        if getattr(author, "bot", False):
            return False
        content = getattr(message, "content", "") or ""
        content = re.sub(
            rf"^\s*<@!?{self.poketwo_bot_id}>\s*",
            "",
            content,
        )
        if not BOX_COMMAND_PATTERN.fullmatch(content.strip()):
            return False
        channel_id = getattr(getattr(message, "channel", None), "id", None)
        user_id = self._user_id(message)
        if channel_id is not None and user_id is not None:
            self.pending_box_openers.setdefault(
                int(channel_id),
                deque(),
            ).append((user_id, time.monotonic()))
        return False

    def channel_scanned(self, guild_id: int, channel_id: int) -> bool:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT 1 FROM scanned_channels
                WHERE guild_id = ? AND channel_id = ?
                """,
                (guild_id, channel_id),
            ).fetchone()
        return row is not None

    def mark_channel_scanned(self, guild_id: int, channel_id: int) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO scanned_channels (guild_id, channel_id)
                VALUES (?, ?)
                """,
                (guild_id, channel_id),
            )

    async def backfill_guild(
        self,
        guild,
        on_progress: Callable[[BackfillProgress], Awaitable[None]] | None = None,
        *,
        start_channel_id: int | None = None,
    ) -> list[str]:
        """Import readable profile history from the selected channel onward."""
        failed_channels = []
        channels = list(
            {channel.id: channel for channel in (
                *guild.text_channels, *getattr(guild, "threads", ())
            )}.values()
        )
        if start_channel_id is not None:
            start_index = next(
                (index for index, channel in enumerate(channels)
                 if channel.id == start_channel_id),
                None,
            )
            if start_index is None:
                raise ValueError("The starting channel is not available in this server.")
            channels = channels[start_index:]
        channels_done = 0
        messages_scanned = 0
        catches_found = 0
        last_report = 0.0

        async def report(channel, force=False):
            nonlocal last_report
            now = time.monotonic()
            if on_progress is not None and (force or now - last_report >= 5):
                await on_progress(BackfillProgress(
                    channel=channel.mention,
                    channels_done=channels_done,
                    channels_total=len(channels),
                    messages_scanned=messages_scanned,
                    catches_found=catches_found,
                ))
                last_report = now

        for channel in channels:
            if self.channel_scanned(guild.id, channel.id):
                channels_done += 1
                continue
            await report(channel)
            permissions = channel.permissions_for(guild.me)
            if not (permissions.view_channel and permissions.read_message_history):
                failed_channels.append(channel.mention)
                channels_done += 1
                await report(channel)
                continue
            try:
                async for message in channel.history(
                    limit=None,
                    oldest_first=True,
                ):
                    catches_found += int(self.record_message(message))
                    messages_scanned += 1
                    await report(channel)
            except discord.HTTPException:
                logging.getLogger(__name__).exception(
                    "Could not scan profile history in channel %s",
                    channel.id,
                )
                failed_channels.append(channel.mention)
            else:
                self.mark_channel_scanned(guild.id, channel.id)
            channels_done += 1
            await report(channel)
        if channels:
            await report(channels[-1], force=True)
        return failed_channels

    async def backfill_missingno(
        self,
        guild,
        on_progress: Callable[[BackfillProgress], Awaitable[None]] | None = None,
        *,
        start_channel_id: int | None = None,
        start_channel_ids: list[int] | None = None,
        message_limit: int = 5_000,
    ) -> tuple[list[str], int]:
        """Scan a bounded amount of recent catch history for MissingNo."""
        failed_channels = []
        channels = list(
            {channel.id: channel for channel in (
                *guild.text_channels, *getattr(guild, "threads", ())
            )}.values()
        )
        if start_channel_ids is not None:
            channel_map = {channel.id: channel for channel in channels}
            selected_channels = [
                channel_map[channel_id]
                for channel_id in start_channel_ids
                if channel_id in channel_map
            ]
            if len(selected_channels) != len(set(start_channel_ids)):
                raise ValueError("A selected channel is not available in this server.")
            channels = selected_channels
        elif start_channel_id is not None:
            selected = next(
                (channel for channel in channels if channel.id == start_channel_id),
                None,
            )
            if selected is None:
                raise ValueError("The starting channel is not available in this server.")
            channels = [selected]

        channels_done = 0
        messages_scanned = 0
        missingno_found = 0
        last_report = 0.0

        async def report(channel, force=False):
            nonlocal last_report
            now = time.monotonic()
            if on_progress is not None and (force or now - last_report >= 5):
                await on_progress(BackfillProgress(
                    channel=channel.mention,
                    channels_done=channels_done,
                    channels_total=len(channels),
                    messages_scanned=messages_scanned,
                    catches_found=missingno_found,
                ))
                last_report = now

        guild_id = int(guild.id)

        async def scan_channel(channel) -> None:
            nonlocal channels_done, messages_scanned, missingno_found
            await report(channel)
            permissions = channel.permissions_for(guild.me)
            if not (permissions.view_channel and permissions.read_message_history):
                failed_channels.append(channel.mention)
                channels_done += 1
                await report(channel)
                return
            try:
                async for message in channel.history(
                    limit=max(1, min(message_limit, 100_000)),
                    oldest_first=False,
                ):
                    messages_scanned += 1
                    text = message_text(message)
                    if not re.search(r"missing\s*no", text, re.IGNORECASE):
                        await report(channel)
                        continue
                    catch = parse_missingno_catch(message)
                    if catch is None:
                        await report(channel)
                        continue
                    user_id = catch.user_id
                    if not str(user_id).isdecimal():
                        await report(channel)
                        continue
                    try:
                        level = catch.level if catch.level is not None else 0
                        with self._connect() as connection:
                            existing = connection.execute(
                                """
                                SELECT missingno
                                FROM catches
                                WHERE guild_id = ? AND message_id = ?
                                """,
                                (guild_id, int(message.id)),
                            ).fetchone()
                            connection.execute(
                                """
                                INSERT INTO catches (
                                    guild_id, message_id, user_id, pokemon, level,
                                    iv, gender, shiny, gmax, missingno, created_at
                                )
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                                ON CONFLICT (guild_id, message_id) DO UPDATE SET
                                    user_id = excluded.user_id,
                                    pokemon = excluded.pokemon,
                                    level = excluded.level,
                                    missingno = 1,
                                    created_at = excluded.created_at
                                """,
                                (
                                    guild_id,
                                    int(message.id),
                                    int(user_id),
                                    "MissingNo",
                                    level,
                                    None,
                                    "",
                                    0,
                                    0,
                                    1,
                                    self._message_timestamp(message),
                                ),
                            )
                        if existing is None or int(existing[0] or 0) == 0:
                            missingno_found += 1
                    except (sqlite3.Error, TypeError, ValueError, OverflowError):
                        logging.getLogger(__name__).exception(
                            "Could not record MissingNo catch %s",
                            getattr(message, "id", "unknown"),
                        )
                    await report(channel)
            except discord.HTTPException:
                logging.getLogger(__name__).exception(
                    "Could not scan MissingNo history in channel %s",
                    channel.id,
                )
                failed_channels.append(channel.mention)
            channels_done += 1
            await report(channel)

        await asyncio.gather(*(scan_channel(channel) for channel in channels))
        if channels:
            await report(channels[-1], force=True)
        return failed_channels, missingno_found

    @staticmethod
    def _record_from_row(row) -> ProfileRecord | None:
        if row is None:
            return None
        return ProfileRecord(
            pokemon=row[0],
            level=row[1],
            gender=row[2],
            iv=float(row[3]),
        )

    def _best_record(
        self,
        guild_id: int,
        user_id: int,
        *,
        table: str,
        order: str,
        shiny_only: bool = False,
    ) -> ProfileRecord | None:
        if table == "catches":
            shiny_filter = "AND shiny = 1" if shiny_only else ""
            query = f"""
                SELECT pokemon, level, gender, iv
                FROM catches
                WHERE guild_id = ? AND user_id = ?
                    AND iv IS NOT NULL AND missingno = 0 {shiny_filter}
                ORDER BY iv {order}, message_id
                LIMIT 1
            """
        else:
            query = f"""
                SELECT pokemon, level, '', iv
                FROM unboxes
                WHERE guild_id = ? AND user_id = ? AND iv IS NOT NULL
                ORDER BY iv {order}, message_id
                LIMIT 1
            """
        with self._connect() as connection:
            row = connection.execute(query, (guild_id, user_id)).fetchone()
        return self._record_from_row(row)

    def stats(self, guild_id: int, user_id: int) -> ProfileStats:
        with self._connect() as connection:
            catches = connection.execute(
                """
                SELECT
                    COUNT(*),
                    SUM(shiny),
                    SUM(CASE WHEN missingno = 0 AND iv < ? THEN 1 ELSE 0 END),
                    SUM(CASE WHEN missingno = 0 AND iv > ? THEN 1 ELSE 0 END),
                    SUM(gmax),
                    SUM(missingno)
                FROM catches
                WHERE guild_id = ? AND user_id = ?
                """,
                (LOW_IV_THRESHOLD, HIGH_IV_THRESHOLD, guild_id, user_id),
            ).fetchone()
            unboxes = connection.execute(
                """
                SELECT COUNT(*), SUM(shiny), SUM(iv < ?), SUM(iv > ?)
                FROM unboxes
                WHERE guild_id = ? AND user_id = ?
                """,
                (LOW_IV_THRESHOLD, HIGH_IV_THRESHOLD, guild_id, user_id),
            ).fetchone()

        def count(row, index):
            return int(row[index] or 0)

        return ProfileStats(
            catches=count(catches, 0),
            shiny_catches=count(catches, 1),
            low_iv_catches=count(catches, 2),
            high_iv_catches=count(catches, 3),
            gmax_catches=count(catches, 4),
            missingno_catches=count(catches, 5),
            highest_iv=self._best_record(
                guild_id,
                user_id,
                table="catches",
                order="DESC",
            ),
            lowest_iv=self._best_record(
                guild_id,
                user_id,
                table="catches",
                order="ASC",
            ),
            highest_shiny_iv=self._best_record(
                guild_id,
                user_id,
                table="catches",
                order="DESC",
                shiny_only=True,
            ),
            lowest_shiny_iv=self._best_record(
                guild_id,
                user_id,
                table="catches",
                order="ASC",
                shiny_only=True,
            ),
            pokemon_unboxed=count(unboxes, 0),
            shiny_unboxes=count(unboxes, 1),
            low_iv_unboxes=count(unboxes, 2),
            high_iv_unboxes=count(unboxes, 3),
            highest_unboxed_iv=self._best_record(
                guild_id,
                user_id,
                table="unboxes",
                order="DESC",
            ),
            lowest_unboxed_iv=self._best_record(
                guild_id,
                user_id,
                table="unboxes",
                order="ASC",
            ),
        )

    def recent_missingno_catches(
        self,
        guild_id: int,
        limit: int = 10,
    ) -> list[tuple[int, int | None, str]]:
        """Return recent MissingNo catches for a server."""
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT user_id, level, created_at
                FROM catches
                WHERE guild_id = ? AND missingno = 1
                ORDER BY message_id DESC
                LIMIT ?
                """,
                (guild_id, max(1, min(limit, 25))),
            ).fetchall()
        return [
            (
                int(row[0]),
                int(row[1]) if row[1] is not None else None,
                str(row[2]),
            )
            for row in rows
        ]
