import unittest
from datetime import datetime, timezone
from io import BytesIO
from tempfile import TemporaryDirectory
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import discord
from PIL import Image, ImageDraw

from bot import PokéTwoNamingBot
from profile_card import build_profile_card
from profile_tracking import BackfillProgress, ProfileTrackingService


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

    def avatar(self):
        image_bytes = BytesIO()
        Image.new("RGB", (128, 128), (20, 160, 220)).save(image_bytes, format="PNG")
        asset = Mock()
        asset.with_format.return_value = asset
        asset.with_size.return_value = asset
        asset.read = AsyncMock(return_value=image_bytes.getvalue())
        return asset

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

    def test_records_missingno_embed_variant_in_profile(self):
        catch = self.message(
            107,
            "",
            embed=discord.Embed(
                title="Catch",
                description=(
                    "Congratulations <@999> You caught Level 50 "
                    "Missing No. ? (0.00%)"
                ),
            ),
        )

        self.assertTrue(self.service.record_message(catch))
        stats = self.service.stats(123, 999)
        self.assertEqual(stats.missingno_catches, 1)
        self.assertEqual(stats.catches, 1)

    def test_records_unknown_missingno_for_uniquely_matched_username(self):
        self.guild.members = [
            SimpleNamespace(
                id=999,
                name="Millie",
                global_name="Millie",
                display_name="Millie",
            )
        ]
        catch = self.message(
            105,
            "Congratulations @Millie! You caught a Level ??? MissingNo. ? (???%)!",
        )

        self.assertTrue(self.service.record_message(catch))
        stats = self.service.stats(123, 999)
        self.assertEqual((stats.catches, stats.missingno_catches), (1, 1))

    def test_ambiguous_username_missingno_does_not_raise_or_get_misattributed(self):
        self.guild.members = [
            SimpleNamespace(id=999, name="Millie", global_name=None, display_name="Millie"),
            SimpleNamespace(id=1000, name="Other", global_name=None, display_name="Millie"),
        ]
        catch = self.message(
            106,
            "Congratulations @Millie! You caught a Level ??? MissingNo. ? (???%)!",
        )

        self.assertFalse(self.service.record_message(catch))
        self.assertEqual(self.service.stats(123, 999).catches, 0)
        self.assertEqual(self.service.stats(123, 1000).catches, 0)

    async def test_missingno_history_is_recovered_after_previous_scan(self):
        catch = self.message(
            103,
            "Congratulations <@999>! You caught a Level ??? MissingNo. ? (???%)!",
        )
        existing_catch = self.message(
            104,
            "Congratulations <@999>! You caught a Level 22 Pikachu (50.00%)!",
        )
        self.service.record_message(existing_catch)

        class HistoryChannel:
            id = 456
            mention = "<#456>"
            history_limit = None
            oldest_first = None

            def permissions_for(self, member):
                return SimpleNamespace(view_channel=True, read_message_history=True)

            async def history(self, *, limit, oldest_first):
                yield catch
                yield existing_catch

        self.service.mark_channel_scanned(123, 456)
        with self.service._connect() as connection:
            connection.execute("DROP TABLE profile_migrations")
        self.service = ProfileTrackingService(POKETWO_BOT_ID, self.service.database_file)
        guild = SimpleNamespace(id=123, me=object(), text_channels=[HistoryChannel()])

        self.assertEqual(await self.service.backfill_guild(guild), [])
        self.assertEqual(await self.service.backfill_guild(guild), [])
        stats = self.service.stats(123, 999)
        self.assertEqual((stats.catches, stats.missingno_catches), (2, 1))
        self.assertEqual((stats.low_iv_catches, stats.high_iv_catches), (0, 0))
        self.assertEqual(stats.highest_iv.pokemon, "Pikachu")
        self.service = ProfileTrackingService(POKETWO_BOT_ID, self.service.database_file)
        self.assertTrue(self.service.channel_scanned(123, 456))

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

            def permissions_for(self, member):
                return SimpleNamespace(view_channel=True, read_message_history=True)

            async def history(self, *, limit, oldest_first):
                self.history_calls += 1
                self.assert_history_options(limit, oldest_first)
                yield historical_catch

            @staticmethod
            def assert_history_options(limit, oldest_first):
                assert limit is None
                assert oldest_first is True

        channel = HistoryChannel()
        guild = SimpleNamespace(id=123, me=object(), text_channels=[channel])
        progress = AsyncMock()

        self.assertEqual(await self.service.backfill_guild(guild, progress), [])
        self.assertEqual(await self.service.backfill_guild(guild), [])
        self.assertEqual(channel.history_calls, 1)
        self.assertEqual(self.service.stats(123, 999).catches, 1)
        final = progress.await_args.args[0]
        self.assertEqual(final.channel, "<#456>")
        self.assertEqual((final.channels_done, final.channels_total), (1, 1))
        self.assertEqual((final.messages_scanned, final.catches_found), (1, 1))

    async def test_history_includes_active_threads_and_skips_completed_channels(self):
        catch = self.message(
            301,
            "Congratulations <@999>! You caught a Level 5 Pikachu (95.00%)!",
        )

        class HistoryChannel:
            def __init__(self, channel_id):
                self.id = channel_id
                self.mention = f"<#{channel_id}>"
                self.calls = 0

            async def history(self, *, limit, oldest_first):
                self.calls += 1
                yield catch

            def permissions_for(self, member):
                return SimpleNamespace(view_channel=True, read_message_history=True)

        channel = HistoryChannel(456)
        thread = HistoryChannel(789)
        self.service.mark_channel_scanned(self.guild.id, channel.id)
        progress = AsyncMock()

        await self.service.backfill_guild(
            SimpleNamespace(id=123, me=object(), text_channels=[channel], threads=[thread]),
            progress,
        )

        self.assertEqual((channel.calls, thread.calls), (0, 1))
        final = progress.await_args.args[0]
        self.assertEqual((final.channels_done, final.channels_total), (2, 2))
        self.assertEqual(final.channel, "<#789>")
        self.assertEqual(final.catches_found, 1)

    async def test_history_reports_channels_without_history_permission(self):
        channel = SimpleNamespace(
            id=456,
            mention="<#456>",
            permissions_for=Mock(return_value=SimpleNamespace(
                view_channel=True, read_message_history=False
            )),
        )
        guild = SimpleNamespace(id=123, me=object(), text_channels=[channel])

        self.assertEqual(await self.service.backfill_guild(guild), ["<#456>"])
        self.assertFalse(self.service.channel_scanned(123, 456))

    async def test_backfill_starts_at_selected_channel_and_continues(self):
        catch = self.message(
            300, "Congratulations <@999>! You caught a Level 22 Pikachu (50.00%)!"
        )
        self.service.record_message(catch)

        class HistoryChannel:
            def __init__(self, channel_id):
                self.id = channel_id
                self.mention = f"<#{channel_id}>"
                self.calls = 0

            def permissions_for(self, member):
                return SimpleNamespace(view_channel=True, read_message_history=True)

            async def history(self, *, limit, oldest_first):
                self.calls += 1
                yield catch

        before, selected, completed, after = (
            HistoryChannel(channel_id) for channel_id in (1, 2, 3, 4)
        )
        self.service.mark_channel_scanned(123, completed.id)
        progress = AsyncMock()
        guild = SimpleNamespace(
            id=123, me=object(), text_channels=[before, selected, completed],
            threads=[after],
        )

        self.assertEqual(await self.service.backfill_guild(
            guild, progress, start_channel_id=selected.id
        ), [])
        self.assertEqual(
            [before.calls, selected.calls, completed.calls, after.calls],
            [0, 1, 0, 1],
        )
        self.assertEqual(self.service.stats(123, 999).catches, 1)
        final = progress.await_args.args[0]
        self.assertEqual((final.channels_done, final.channels_total), (3, 3))

    async def test_backfill_rejects_unknown_start_channel(self):
        guild = SimpleNamespace(id=123, text_channels=[], threads=[])
        with self.assertRaisesRegex(ValueError, "starting channel"):
            await self.service.backfill_guild(guild, start_channel_id=999)

    def test_profile_card_matches_reference_and_shows_statistics(self):
        self.service.record_message(self.message(
            900,
            "Congratulations <@999>! You caught a Level 22 Pikachu (95.00%)!"
            "\nThese colors seem unusual... ✨",
        ))
        stats = self.service.stats(123, 999)
        avatar = self.avatar().read.return_value
        rendered_text = []
        original_text = ImageDraw.ImageDraw.text

        def capture_text(draw, xy, text, *args, **kwargs):
            rendered_text.append(text)
            return original_text(draw, xy, text, *args, **kwargs)

        with patch.object(ImageDraw.ImageDraw, "text", autospec=True, side_effect=capture_text):
            card = build_profile_card("rotten apple 11", avatar, stats)

        with Image.open(card) as image:
            self.assertEqual(image.size, (1280, 754))
            self.assertEqual(image.getpixel((0, 0)), (41, 42, 47))
            self.assertEqual(image.getpixel((600, 100)), (255, 255, 255))
            self.assertEqual(image.getpixel((108, 100)), (20, 160, 220))
        for text in (
            "rotten apple 11", "Pokemon Catches", "Total: 1", "Shiny: 1",
            "High IV: 1", "Level 22 Pikachu", "95.00%", "Box Shiny: 0",
        ):
            self.assertIn(text, rendered_text)
        self.assertNotIn("Pokemon Unboxings", rendered_text)

    async def test_profile_command_shows_saved_stats_without_scanning(self):
        user = SimpleNamespace(
            id=999,
            display_name="Trainer",
            display_avatar=self.avatar(),
        )
        stats = self.service.stats(123, user.id)
        self.service.backfill_guild = AsyncMock(return_value=[])
        self.service.stats = Mock(return_value=stats)

        ctx = SimpleNamespace(
            guild=self.guild,
            author=SimpleNamespace(id=456),
            send=AsyncMock(),
        )
        cog = SimpleNamespace(profile_tracking_service=self.service)

        await PokéTwoNamingBot.profile.callback(cog, ctx, user)

        self.service.backfill_guild.assert_not_awaited()
        self.service.stats.assert_called_once_with(123, 999)
        sent = ctx.send.await_args.kwargs
        self.assertNotIn("embed", sent)
        self.assertEqual(sent["file"].filename, "profile.png")
        with Image.open(sent["file"].fp) as image:
            self.assertEqual(image.getpixel((108, 100)), (20, 160, 220))

    async def test_profile_without_member_uses_own_stats(self):
        user = SimpleNamespace(
            id=999,
            display_name="Trainer",
            display_avatar=self.avatar(),
        )
        self.service.backfill_guild = AsyncMock()
        ctx = SimpleNamespace(guild=self.guild, author=user, send=AsyncMock())
        cog = SimpleNamespace(profile_tracking_service=self.service)

        await PokéTwoNamingBot.profile.callback(cog, ctx)

        self.service.backfill_guild.assert_not_awaited()
        self.assertEqual(ctx.send.await_args.kwargs["file"].filename, "profile.png")
        user.display_avatar.read.assert_awaited_once()

    async def test_profile_reports_unreadable_avatar(self):
        asset = self.avatar()
        asset.read.return_value = b"not an image"
        user = SimpleNamespace(id=999, display_name="Trainer", display_avatar=asset)
        ctx = SimpleNamespace(guild=self.guild, author=user, send=AsyncMock())
        cog = SimpleNamespace(profile_tracking_service=self.service)

        await PokéTwoNamingBot.profile.callback(cog, ctx)

        self.assertIn("couldn't create", ctx.send.await_args.args[0])

    async def test_profile_scan_reports_progress_and_inaccessible_channels(self):
        async def scan(guild, *, on_progress):
            self.assertEqual(guild, self.guild)
            await on_progress(BackfillProgress("<#456>", 0, 3, 42, 4))
            return ["<#456>"]

        self.service.backfill_guild = AsyncMock(side_effect=scan)
        status = SimpleNamespace(edit=AsyncMock())
        ctx = SimpleNamespace(guild=self.guild, send=AsyncMock(return_value=status))
        cog = SimpleNamespace(
            profile_tracking_service=self.service,
            profile_scans_in_progress=set(),
            has_restricted_permission=Mock(return_value=True),
        )

        await PokéTwoNamingBot.profile_scan.callback(cog, ctx)

        self.service.backfill_guild.assert_awaited_once()
        self.assertIn("started", ctx.send.await_args_list[0].args[0])
        self.assertIn("<#456>", ctx.send.await_args_list[1].args[0])
        progress_text = status.edit.await_args_list[0].kwargs["content"]
        self.assertIn("<#456>", progress_text)
        self.assertIn("0/3", progress_text)
        self.assertIn("42", progress_text)
        self.assertIn("4", progress_text)
        self.assertNotIn(self.guild.id, cog.profile_scans_in_progress)

    async def test_profile_scan_does_not_start_a_duplicate(self):
        self.service.backfill_guild = AsyncMock()
        ctx = SimpleNamespace(guild=self.guild, send=AsyncMock())
        cog = SimpleNamespace(
            profile_tracking_service=self.service,
            profile_scans_in_progress={self.guild.id},
            has_restricted_permission=Mock(return_value=True),
        )

        await PokéTwoNamingBot.profile_scan.callback(cog, ctx)

        self.service.backfill_guild.assert_not_awaited()
        self.assertIn("already", ctx.send.await_args.args[0])

    async def test_profile_scan_passes_selected_channel(self):
        channel = SimpleNamespace(id=456, name="incense", mention="<#456>")
        self.guild.text_channels = [channel]
        self.guild.threads = []
        self.service.backfill_guild = AsyncMock(return_value=[])
        ctx = SimpleNamespace(
            guild=self.guild, send=AsyncMock(return_value=SimpleNamespace(edit=AsyncMock()))
        )
        cog = SimpleNamespace(
            profile_tracking_service=self.service,
            profile_scans_in_progress=set(),
            has_restricted_permission=Mock(return_value=True),
        )

        await PokéTwoNamingBot.profile_scan.callback(cog, ctx, channel="<#456>")

        self.assertEqual(
            self.service.backfill_guild.await_args.kwargs["start_channel_id"], 456
        )
        self.assertIn("<#456>", ctx.send.await_args_list[0].args[0])

    async def test_profile_scan_rejects_invalid_channel_without_starting(self):
        self.guild.text_channels = []
        self.guild.threads = []
        self.service.backfill_guild = AsyncMock()
        ctx = SimpleNamespace(guild=self.guild, send=AsyncMock())
        cog = SimpleNamespace(
            profile_tracking_service=self.service,
            profile_scans_in_progress=set(),
            has_restricted_permission=Mock(return_value=True),
        )

        await PokéTwoNamingBot.profile_scan.callback(cog, ctx, channel="<#999>")

        self.service.backfill_guild.assert_not_awaited()
        self.assertIn("Channel not found", ctx.send.await_args.args[0])

    async def test_profile_scan_requires_restricted_permission(self):
        self.service.backfill_guild = AsyncMock()
        ctx = SimpleNamespace(guild=self.guild, send=AsyncMock())
        cog = SimpleNamespace(
            profile_tracking_service=self.service,
            profile_scans_in_progress=set(),
            has_restricted_permission=Mock(return_value=False),
        )

        await PokéTwoNamingBot.profile_scan.callback(cog, ctx)

        self.service.backfill_guild.assert_not_awaited()
        self.assertIn("permission", ctx.send.await_args.args[0])

    async def test_missingno_only_backfill_does_not_change_normal_catches(self):
        normal = self.message(
            402,
            "Congratulations <@999>! You caught a Level 22 Pikachu (50.00%)!",
        )
        missingno = self.message(
            403,
            "Congratulations <@999>! You caught a Level 5 MissingNo (0.00%)!",
        )
        self.assertTrue(self.service.record_message(normal))

        class HistoryChannel:
            id = 456
            mention = "<#456>"

            def permissions_for(self, member):
                return SimpleNamespace(view_channel=True, read_message_history=True)

            async def history(self, *, limit, oldest_first):
                self.history_limit = limit
                self.oldest_first = oldest_first
                yield missingno

        channel = HistoryChannel()
        guild = SimpleNamespace(
            id=123,
            me=object(),
            text_channels=[channel],
            threads=[],
        )
        failed, found = await self.service.backfill_missingno(
            guild,
            start_channel_id=456,
            message_limit=500,
        )

        self.assertEqual(failed, [])
        self.assertEqual(found, 1)
        self.assertEqual(channel.history_limit, 500)
        self.assertFalse(channel.oldest_first)
        stats = self.service.stats(123, 999)
        self.assertEqual((stats.catches, stats.missingno_catches), (2, 1))
        self.assertEqual(stats.low_iv_catches, 0)
        self.assertEqual(stats.high_iv_catches, 0)

    async def test_missingno_rescan_reports_already_recorded_match(self):
        missingno = self.message(
            404,
            "Congratulations <@999>! You caught a Level ??? "
            "MissingNo.![:unknown:](https://cdn.discordapp.com/emojis/1207995667788726272.webp) "
            "(???%)!",
        )
        self.assertTrue(self.service.record_message(missingno))

        class HistoryChannel:
            id = 456
            mention = "<#456>"

            def permissions_for(self, member):
                return SimpleNamespace(view_channel=True, read_message_history=True)

            async def history(self, *, limit, oldest_first):
                yield missingno

        guild = SimpleNamespace(
            id=123,
            me=object(),
            text_channels=[HistoryChannel()],
            threads=[],
        )
        failed, found = await self.service.backfill_missingno(
            guild,
            start_channel_id=456,
            message_limit=500,
        )

        self.assertEqual(failed, [])
        self.assertEqual(found, 1)
        self.assertEqual(self.service.stats(123, 999).missingno_catches, 1)

    async def test_missingno_backfill_accepts_three_selected_channels(self):
        channels = []
        for channel_id in (456, 457, 458):
            channel = SimpleNamespace(
                id=channel_id,
                name=f"rare-{channel_id}",
                mention=f"<#{channel_id}>",
                permissions_for=lambda member: SimpleNamespace(
                    view_channel=True,
                    read_message_history=True,
                ),
            )

            async def history(*, limit, oldest_first):
                if False:
                    yield None

            channel.history = history
            channels.append(channel)
        guild = SimpleNamespace(
            id=123,
            me=object(),
            text_channels=channels,
            threads=[],
        )
        status = SimpleNamespace(edit=AsyncMock())
        ctx = SimpleNamespace(
            guild=guild,
            channel=SimpleNamespace(id=999),
            send=AsyncMock(return_value=status),
        )
        service = SimpleNamespace(
            backfill_missingno=AsyncMock(return_value=([], 0)),
        )
        cog = SimpleNamespace(
            has_restricted_permission=Mock(return_value=True),
            profile_tracking_service=service,
        )

        await PokéTwoNamingBot.missingno_backfill_scan.callback(
            cog,
            ctx,
            "<#456>",
            "<#457>",
            "<#458>",
            "243",
        )

        kwargs = service.backfill_missingno.await_args.kwargs
        self.assertEqual(kwargs["start_channel_ids"], [456, 457, 458])
        self.assertEqual(kwargs["message_limit"], 243)

    async def test_missingno_backfill_resolves_emoji_prefixed_channel_name(self):
        channel = SimpleNamespace(
            id=456,
            name="💥・rare",
            mention="<#456>",
        )
        guild = SimpleNamespace(
            id=123,
            text_channels=[channel],
            threads=[],
        )
        status = SimpleNamespace(edit=AsyncMock())
        ctx = SimpleNamespace(
            guild=guild,
            channel=SimpleNamespace(id=999),
            send=AsyncMock(return_value=status),
        )
        service = SimpleNamespace(
            backfill_missingno=AsyncMock(return_value=([], 0)),
        )
        cog = SimpleNamespace(
            has_restricted_permission=Mock(return_value=True),
            profile_tracking_service=service,
        )

        await PokéTwoNamingBot.missingno_backfill_scan.callback(
            cog,
            ctx,
            channel="#💥 rare 243",
        )

        kwargs = service.backfill_missingno.await_args.kwargs
        self.assertEqual(kwargs["start_channel_ids"], [456])
        self.assertEqual(kwargs["message_limit"], 243)

    async def test_missingno_command_lists_recent_catches_without_backfill(self):
        catch = self.message(
            401,
            "Congratulations <@999>! You caught a Level 5 MissingNo (0.00%)!",
        )
        self.assertTrue(self.service.record_message(catch))
        ctx = SimpleNamespace(
            guild=self.guild,
            send=AsyncMock(),
        )
        cog = SimpleNamespace(profile_tracking_service=self.service)

        await PokéTwoNamingBot.recent_missingno.callback(cog, ctx, 10)

        sent = ctx.send.await_args.kwargs
        embed = sent["embed"]
        self.assertEqual(embed.title, "Recent MissingNo Catches (1)")
        self.assertIn("<@999>", embed.description)
        self.assertIn("Level 5", embed.description)

    async def test_new_catch_is_recorded_by_poketwo_message_listener(self):
        catch = self.message(
            400,
            "Congratulations <@999>! You caught a Level 8 Pikachu (95.00%)!"
            "\nThese colors seem unusual... ✨"
            "\nThis pokémon has the Gigantamax Factor...",
        )
        cog = PokéTwoNamingBot.__new__(PokéTwoNamingBot)
        cog.bot = SimpleNamespace(user=SimpleNamespace(id=77))
        cog.bot_state = {"guild_settings": {}}
        cog.profile_tracking_service = self.service
        cog.track_incense = Mock()
        cog.maybe_pause_after_incense_purchase = AsyncMock()
        cog.premium_tier = Mock(return_value=None)

        await PokéTwoNamingBot.on_message(cog, catch)

        stats = self.service.stats(123, 999)
        self.assertEqual((stats.catches, stats.shiny_catches), (1, 1))
        self.assertEqual((stats.gmax_catches, stats.high_iv_catches), (1, 1))


if __name__ == "__main__":
    unittest.main()
