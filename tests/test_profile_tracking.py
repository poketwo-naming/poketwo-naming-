import unittest
from datetime import datetime, timezone
from tempfile import TemporaryDirectory
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord

from bot import PokéTwoNamingBot
from profile_tracking import ProfileTrackingService, build_profile_embed


POKETWO_BOT_ID = 716390085896962058


class ProfileTrackingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temporary_directory = TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)
        self.service = ProfileTrackingService(
            POKETWO_BOT_ID,
            Path(self.temporary_directory.name) / "profiles.sqlite3",
        )
        self.service.set_known_pokemon_names(
            ("Pikachu", "Bulbasaur", "Meowth", "Alolan Meowth")
        )
        self.guild = SimpleNamespace(id=123)
        self.channel = SimpleNamespace(id=456, mention="<#456>")

    def message(
        self,
        message_id,
        content="",
        *,
        user_id=POKETWO_BOT_ID,
        bot=True,
        embed=None,
        reference=None,
    ):
        return SimpleNamespace(
            id=message_id,
            content=content,
            author=SimpleNamespace(id=user_id, bot=bot),
            guild=self.guild,
            channel=self.channel,
            created_at=datetime.now(timezone.utc),
            embeds=[embed] if embed is not None else [],
            reference=reference,
        )

    def test_records_catches_and_updates_shiny_edits_without_duplicates(self):
        catch = self.message(
            100,
            "Congratulations <@999>! You caught a Level 22 Charizard "
            "(92.47%)!\nWoah! It seems that this pokémon has the Gigantamax "
            "Factor...",
        )
        self.service.record_message(catch)
        catch.content += "\nThese colors seem unusual... ✨"
        self.service.record_message(catch)
        self.service.record_message(
            self.message(
                101,
                "Congratulations <@999>! You caught a Level 4 Pikachu (9.99%)!",
            )
        )
        self.service.record_message(
            self.message(
                102,
                "Congratulations <@999>! You caught a Level 5 MissingNo (0.00%)!",
            )
        )

        stats = self.service.stats(123, 999)
        self.assertEqual(stats.catches, 3)
        self.assertEqual(stats.shiny_catches, 1)
        self.assertEqual(stats.low_iv_catches, 1)
        self.assertEqual(stats.high_iv_catches, 1)
        self.assertEqual(stats.gmax_catches, 1)
        self.assertEqual(stats.missingno_catches, 1)
        self.assertEqual(stats.highest_iv.pokemon, "Charizard")
        self.assertEqual(stats.highest_shiny_iv.iv, 92.47)

    def test_records_shiny_high_and_low_iv_box_rewards(self):
        command = self.message(
            200,
            f"<@{POKETWO_BOT_ID}> o u 2",
            user_id=999,
            bot=False,
        )
        self.service.record_message(command)
        embed = discord.Embed(
            title="Opening 2 Ultra Mystery Boxes...",
            description=(
                "Rewards Received\n"
                "✨ Alolan Meowth (95.00%)\n"
                "Bulbasaur (5.00%)"
            ),
        )
        opening = self.message(201, embed=embed)
        self.service.record_message(opening)

        stats = self.service.stats(123, 999)
        self.assertEqual(stats.pokemon_unboxed, 2)
        self.assertEqual(stats.shiny_unboxes, 1)
        self.assertEqual(stats.low_iv_unboxes, 1)
        self.assertEqual(stats.high_iv_unboxes, 1)
        self.assertEqual(stats.highest_unboxed_iv.pokemon, "Alolan Meowth")
        self.assertEqual(stats.lowest_unboxed_iv.pokemon, "Bulbasaur")

    async def test_history_is_imported_once_per_channel(self):
        historical_catch = self.message(
            300,
            "Congratulations <@999>! You caught a Level 22 Pikachu (50.00%)!",
        )

        class HistoryChannel:
            id = 456
            mention = "<#456>"

            def __init__(self):
                self.history_calls = 0

            async def history(self, *, limit, oldest_first):
                self.history_calls += 1
                self.assert_history_options(limit, oldest_first)
                yield historical_catch

            @staticmethod
            def assert_history_options(limit, oldest_first):
                assert limit is None
                assert oldest_first is True

        channel = HistoryChannel()
        guild = SimpleNamespace(id=123, text_channels=[channel])

        self.assertEqual(await self.service.backfill_guild(guild), [])
        self.assertEqual(await self.service.backfill_guild(guild), [])
        self.assertEqual(channel.history_calls, 1)
        self.assertEqual(self.service.stats(123, 999).catches, 1)

    def test_profile_embed_shows_user_identity_and_requested_categories(self):
        stats = self.service.stats(123, 999)
        user = SimpleNamespace(
            display_name="Trainer",
            display_avatar=SimpleNamespace(url="https://example.com/avatar.png"),
        )

        embed = build_profile_embed(user, stats)

        self.assertEqual(embed.author.name, "Trainer")
        self.assertEqual(embed.author.icon_url, "https://example.com/avatar.png")
        self.assertEqual(embed.title, "Pokémon Profile")
        self.assertEqual(len(embed.fields), 3)
        self.assertIn("Missingno", embed.fields[0].value)
        self.assertIn("Shiny", embed.fields[2].value)

    async def test_profile_command_backfills_and_sends_the_selected_member(self):
        user = SimpleNamespace(
            id=999,
            display_name="Trainer",
            display_avatar=SimpleNamespace(url="https://example.com/avatar.png"),
        )
        stats = self.service.stats(123, user.id)
        self.service.backfill_guild = AsyncMock(return_value=[])
        self.service.stats = Mock(return_value=stats)

        class TypingContext:
            async def __aenter__(self):
                return None

            async def __aexit__(self, *_):
                return False

        ctx = SimpleNamespace(
            guild=self.guild,
            author=SimpleNamespace(id=456),
            typing=lambda: TypingContext(),
            send=AsyncMock(),
        )
        cog = SimpleNamespace(profile_tracking_service=self.service)

        await PokéTwoNamingBot.profile.callback(cog, ctx, user)

        self.service.backfill_guild.assert_awaited_once_with(self.guild)
        self.service.stats.assert_called_once_with(123, 999)
        sent_embed = ctx.send.await_args.kwargs["embed"]
        self.assertEqual(sent_embed.author.name, "Trainer")


if __name__ == "__main__":
    unittest.main()
