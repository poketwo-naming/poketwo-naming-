import asyncio
import unittest
from collections import OrderedDict, deque
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import aiohttp
import discord
from PIL import Image

from bot import TRAINING_REVIEW_CHANNEL_ID, PokéTwoNamingBot


class SpawnThumbnailTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        image_buffer = BytesIO()
        Image.new("RGB", (4, 4), color="green").save(image_buffer, format="PNG")
        self.image_data = image_buffer.getvalue()

        self.cog = PokéTwoNamingBot.__new__(PokéTwoNamingBot)
        self.cog.bot_state = {}
        self.cog._get_spawn_image = AsyncMock(
            return_value=(self.image_data, 0.01)
        )
        self.recognize = Mock()
        self.cog.recognize_spawn_image = self.recognize
        self.cog.shiny_hunters_for_spawn = Mock(return_value=[])
        self.cog.format_spawn_prediction = Mock(
            side_effect=lambda *args: ("prediction", discord.Embed())
        )
        self.cog.pokemon_sprite_ids = {
            "Mosslax": 143,
            "Ride Cyclizar": 967,
        }
        self.cog.spawn_response_times = deque(maxlen=100)
        self.cog.inference_times = deque(maxlen=100)
        self.cog.image_download_times = deque(maxlen=100)
        self.cog.message_send_times = deque(maxlen=100)
        self.cog.spawn_metrics = deque(maxlen=100)
        self.cog.spawn_preview_tasks = set()
        self.cog.spawn_prediction_cache = OrderedDict()
        self.cog.recognized_spawn_count = 0
        self.channel = SimpleNamespace(id=1, send=AsyncMock())
        self.message = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            channel=self.channel,
        )

    async def test_custom_variant_thumbnails_use_the_spawn_image(self):
        for pokemon_name in ("Mosslax", "Ride Cyclizar"):
            with self.subTest(pokemon_name=pokemon_name):
                self.channel.send.reset_mock()
                self.cog.spawn_prediction_cache.clear()
                self.recognize.return_value = (
                    pokemon_name,
                    99.0,
                    0.02,
                )
                with patch("bot.os.path.isfile", return_value=False):
                    await self.cog.handle_poketwo_spawn(self.message)

                self.channel.send.assert_awaited_once()
                sent = self.channel.send.await_args.kwargs
                self.assertNotIn("embed", sent)
                await asyncio.sleep(0)
                response_message = self.channel.send.return_value
                edited = response_message.edit.await_args.kwargs
                self.assertEqual(
                    edited["embed"].thumbnail.url,
                    "attachment://pokemon.webp",
                )
                self.assertEqual(edited["attachments"][0].filename, "pokemon.webp")

    async def test_custom_variant_reuses_spawn_url_without_uploading_file(self):
        self.message.attachments = []
        self.message.embeds = [
            SimpleNamespace(
                image=SimpleNamespace(url="https://cdn.example/spawn.png"),
                thumbnail=SimpleNamespace(url=None),
            )
        ]
        self.recognize.return_value = ("Mosslax", 99.0, 0.02)

        with patch("bot.os.path.isfile", return_value=False):
            await self.cog.handle_poketwo_spawn(self.message)

        sent = self.channel.send.await_args.kwargs
        self.assertNotIn("embed", sent)
        await asyncio.sleep(0)
        edited = self.channel.send.return_value.edit.await_args.kwargs
        self.assertEqual(
            edited["embed"].thumbnail.url,
            "https://cdn.example/spawn.png",
        )
        self.assertNotIn("file", sent)

    async def test_local_custom_sprite_uses_remote_url_without_uploading_file(self):
        self.recognize.return_value = ("Peakychu", 99.0, 0.02)

        with patch("bot.os.path.isfile", return_value=True):
            await self.cog.handle_poketwo_spawn(self.message)

        sent = self.channel.send.await_args.kwargs
        self.assertNotIn("embed", sent)
        await asyncio.sleep(0)
        edited = self.channel.send.return_value.edit.await_args.kwargs
        self.assertEqual(
            edited["embed"].thumbnail.url,
            (
                "https://raw.githubusercontent.com/"
                "poketwo-naming/poketwo-naming-/main/"
                "pokemon_sprites/Peakychu.png"
            ),
        )
        self.assertNotIn("file", sent)

    def test_preindexed_custom_sprite_does_not_scan_the_filesystem(self):
        self.cog.custom_sprite_files = {
            "origami kartana.png": "Origami Kartana.png",
            "shiny origami kartana.png": "shiny Origami Kartana.png",
        }
        with patch("bot.os.path.isdir") as isdir, patch(
            "bot.os.listdir"
        ) as listdir:
            url = self.cog.custom_sprite_url("Origami Kartana", shiny=True)

        self.assertTrue(url.endswith("/shiny%20Origami%20Kartana.png"))
        isdir.assert_not_called()
        listdir.assert_not_called()

    async def test_normal_spawn_records_network_timings(self):
        self.recognize.return_value = ("Pikachu", 99.0, 0.02)
        self.cog.pokemon_sprite_ids["Pikachu"] = 25
        with patch("bot.os.path.isfile", return_value=False):
            await self.cog.handle_poketwo_spawn(self.message)

        sent = self.channel.send.await_args.kwargs
        self.assertNotIn("embed", sent)
        await asyncio.sleep(0)
        edited = self.channel.send.return_value.edit.await_args.kwargs
        self.assertIn("/25.png", edited["embed"].thumbnail.url)
        self.assertEqual(list(self.cog.image_download_times), [0.01])
        self.assertEqual(len(self.cog.message_send_times), 1)
        assert self.cog.last_spawn_metrics is not None
        self.assertEqual(self.cog.last_spawn_metrics["send"], self.cog.message_send_times[0])
        self.assertEqual(list(self.cog.spawn_metrics), [self.cog.last_spawn_metrics])

    async def test_christmas_spawn_theme_uses_matching_sprite_and_falls_back(self):
        self.cog.bot_state = {
            "guild_settings": {"123": {"naming": {"sprite_theme": "christmas"}}}
        }
        self.cog.pokemon_sprite_ids.update({"Charizard": 6, "Pikachu": 25})
        for name, expected in (
            ("Charizard", "/Christmas_Sprites/charizard.png"),
            ("Pikachu", "/official-artwork/25.png"),
            ("Peakychu", "/pokemon_sprites/Peakychu.png"),
        ):
            with self.subTest(name=name):
                self.cog.spawn_prediction_cache.clear()
                self.recognize.return_value = (name, 99.0, 0.02)
                await self.cog.handle_poketwo_spawn(self.message)
                await asyncio.gather(*self.cog.spawn_preview_tasks)
                embed = self.channel.send.return_value.edit.await_args.kwargs["embed"]
                self.assertTrue(embed.thumbnail.url.endswith(expected))

        self.message.guild.id = 456
        self.cog.spawn_prediction_cache.clear()
        self.recognize.return_value = ("Charizard", 99.0, 0.02)
        await self.cog.handle_poketwo_spawn(self.message)
        await asyncio.gather(*self.cog.spawn_preview_tasks)
        embed = self.channel.send.return_value.edit.await_args.kwargs["embed"]
        self.assertTrue(embed.thumbnail.url.endswith("/official-artwork/6.png"))

    async def test_thumbnail_edit_does_not_delay_spawn_response(self):
        self.recognize.return_value = ("Pikachu", 99.0, 0.02)
        self.cog.pokemon_sprite_ids["Pikachu"] = 25
        edit_started = asyncio.Event()
        allow_edit = asyncio.Event()

        async def delayed_edit(**_kwargs):
            edit_started.set()
            await allow_edit.wait()

        self.channel.send.return_value.edit.side_effect = delayed_edit

        with patch("bot.os.path.isfile", return_value=False):
            await asyncio.wait_for(self.cog.handle_poketwo_spawn(self.message), 0.2)

        self.channel.send.assert_awaited_once()
        await asyncio.wait_for(edit_started.wait(), 0.2)
        allow_edit.set()
        await asyncio.gather(*self.cog.spawn_preview_tasks)

    async def test_spawn_image_download_uses_discord_cached_media_url(self):
        attachment = SimpleNamespace(
            content_type="image/png",
            read=AsyncMock(return_value=self.image_data),
        )
        self.message.attachments = [attachment]

        image_data, _ = await PokéTwoNamingBot._get_spawn_image(
            self.cog,
            self.message,
        )

        self.assertEqual(image_data, self.image_data)
        attachment.read.assert_awaited_once_with(use_cached=True)

    async def test_spawn_image_download_falls_back_when_cached_url_fails(self):
        attachment = SimpleNamespace(
            content_type="image/png",
            read=AsyncMock(
                side_effect=[
                    discord.HTTPException(
                        SimpleNamespace(status=404, reason="Not Found"),
                        "cached media unavailable",
                    ),
                    self.image_data,
                ]
            ),
        )
        self.message.attachments = [attachment]

        image_data, _ = await PokéTwoNamingBot._get_spawn_image(
            self.cog,
            self.message,
        )

        self.assertEqual(image_data, self.image_data)
        self.assertEqual(
            attachment.read.await_args_list[0].kwargs,
            {"use_cached": True},
        )
        self.assertEqual(attachment.read.await_args_list[1].args, ())
        self.assertEqual(attachment.read.await_args_list[1].kwargs, {})

    async def test_spawn_image_download_retries_timed_out_attachment(self):
        attachment = SimpleNamespace(
            content_type="image/png",
            read=AsyncMock(side_effect=[TimeoutError(), self.image_data]),
        )
        self.message.attachments = [attachment]

        image_data, _ = await PokéTwoNamingBot._get_spawn_image(
            self.cog,
            self.message,
        )

        self.assertEqual(image_data, self.image_data)
        self.assertEqual(attachment.read.await_count, 2)

    async def test_spawn_image_download_races_optimized_proxy_image(self):
        async def slow_download(**_kwargs):
            await asyncio.sleep(1)
            return self.image_data

        attachment = SimpleNamespace(
            content_type="image/png",
            proxy_url="https://media.discordapp.net/image.png?ex=123&is=456",
            read=AsyncMock(side_effect=slow_download),
        )
        self.cog.http_session = object()
        self.cog._read_spawn_image_url = AsyncMock(return_value=self.image_data)

        image_data, _ = await PokéTwoNamingBot._get_spawn_image(
            self.cog,
            self.message_for_attachment(attachment),
        )

        self.assertEqual(image_data, self.image_data)
        optimized_url = self.cog._read_spawn_image_url.await_args.args[0]
        self.assertIn("width=232", optimized_url)
        self.assertIn("height=232", optimized_url)
        self.assertIn("format=webp", optimized_url)
        self.assertIn("ex=123", optimized_url)
        attachment.read.assert_not_awaited()

    async def test_spawn_image_download_uses_original_url_if_proxy_fails(self):
        attachment = SimpleNamespace(
            content_type="image/png",
            proxy_url="https://media.discordapp.net/image.png?ex=123&is=456",
            read=AsyncMock(return_value=self.image_data),
        )
        self.cog.http_session = object()
        self.cog._read_spawn_image_url = AsyncMock(side_effect=TimeoutError())

        image_data, _ = await PokéTwoNamingBot._get_spawn_image(
            self.cog,
            self.message_for_attachment(attachment),
        )

        self.assertEqual(image_data, self.image_data)
        attachment.read.assert_awaited_once_with()

    async def test_spawn_image_download_uses_original_url_when_proxy_is_slow(self):
        async def slow_proxy(*_args, **_kwargs):
            await asyncio.sleep(1)
            return self.image_data

        attachment = SimpleNamespace(
            content_type="image/png",
            proxy_url="https://media.discordapp.net/image.png?ex=123&is=456",
            read=AsyncMock(return_value=self.image_data),
        )
        self.cog.http_session = object()
        self.cog._read_spawn_image_url = AsyncMock(side_effect=slow_proxy)

        image_data, _ = await PokéTwoNamingBot._get_spawn_image(
            self.cog,
            self.message_for_attachment(attachment),
        )

        self.assertEqual(image_data, self.image_data)
        attachment.read.assert_awaited_once_with()

    async def test_repeated_spawn_url_skips_download_and_inference(self):
        spawn_url = "https://media.discordapp.net/event-spawn.webp"
        self.message.attachments = [
            SimpleNamespace(
                content_type="image/webp",
                url=spawn_url,
                read=AsyncMock(return_value=self.image_data),
            )
        ]
        self.message.embeds = []
        self.recognize.return_value = ("Pikachu", 99.0, 0.02)
        self.cog.pokemon_sprite_ids["Pikachu"] = 25

        await self.cog.handle_poketwo_spawn(self.message)
        self.cog._get_spawn_image.assert_awaited_once()
        self.recognize.assert_called_once()

        await self.cog.handle_poketwo_spawn(self.message)

        self.cog._get_spawn_image.assert_awaited_once()
        self.recognize.assert_called_once()
        self.assertEqual(list(self.cog.image_download_times), [0.01, 0.0])
        self.assertEqual(list(self.cog.inference_times), [0.02, 0.0])

    async def test_embed_spawn_uses_proxy_when_original_returns_bad_request(self):
        original = "https://cdn.discordapp.com/spawn.jpg?ex=123&"
        proxy = "https://media.discordapp.net/spawn.jpg?ex=123"
        self.message.attachments = []
        self.message.embeds = [
            SimpleNamespace(
                image=SimpleNamespace(url=original, proxy_url=proxy),
                thumbnail=SimpleNamespace(url=None),
            )
        ]
        error = aiohttp.ClientResponseError(
            request_info=Mock(), history=(), status=400
        )
        self.cog.http_session = SimpleNamespace(
            get=Mock(
                side_effect=lambda url: self.spawn_http_response(
                    error=error if url == original else None
                )
            )
        )
        image_data, _ = await PokéTwoNamingBot._get_spawn_image(
            self.cog, self.message
        )

        self.assertEqual(image_data, self.image_data)
        self.cog.http_session.get.assert_any_call(proxy)
        self.cog.http_session.get.assert_any_call(original)

    async def test_embed_spawn_retries_a_transient_timeout(self):
        self.message.attachments = []
        self.message.embeds = [
            SimpleNamespace(
                image=SimpleNamespace(url="https://cdn.example/spawn.jpg"),
                thumbnail=SimpleNamespace(url=None),
            )
        ]
        self.cog.http_session = SimpleNamespace(
            get=Mock(
                side_effect=[
                    self.spawn_http_response(read_error=TimeoutError()),
                    self.spawn_http_response(),
                ]
            )
        )

        with patch("bot.asyncio.sleep", new_callable=AsyncMock):
            image_data, _ = await PokéTwoNamingBot._get_spawn_image(
                self.cog, self.message
            )

        self.assertEqual(image_data, self.image_data)
        self.assertEqual(self.cog.http_session.get.call_count, 2)

    async def test_embed_spawn_survives_multiple_transient_timeouts(self):
        self.message.attachments = []
        self.message.embeds = [
            SimpleNamespace(
                image=SimpleNamespace(url="https://cdn.example/spawn.jpg"),
                thumbnail=SimpleNamespace(url=None),
            )
        ]
        self.cog.http_session = SimpleNamespace(
            get=Mock(
                side_effect=[
                    self.spawn_http_response(read_error=TimeoutError()),
                    self.spawn_http_response(read_error=TimeoutError()),
                    self.spawn_http_response(),
                ]
            )
        )

        with patch("bot.asyncio.sleep", new_callable=AsyncMock):
            image_data, _ = await PokéTwoNamingBot._get_spawn_image(
                self.cog, self.message
            )

        self.assertEqual(image_data, self.image_data)
        self.assertEqual(self.cog.http_session.get.call_count, 3)

    async def test_embed_bad_request_is_not_retried(self):
        self.message.attachments = []
        self.message.embeds = [
            SimpleNamespace(
                image=SimpleNamespace(url="https://cdn.example/spawn.jpg"),
                thumbnail=SimpleNamespace(url=None),
            )
        ]
        error = aiohttp.ClientResponseError(
            request_info=Mock(), history=(), status=400
        )
        self.cog.http_session = SimpleNamespace(
            get=Mock(return_value=self.spawn_http_response(error=error))
        )

        with patch("builtins.print") as log:
            image_data, _ = await PokéTwoNamingBot._get_spawn_image(
                self.cog, self.message
            )

        self.assertIsNone(image_data)
        self.assertEqual(self.cog.http_session.get.call_count, 1)
        log.assert_called()

    async def test_embed_thumbnail_retries_server_error(self):
        self.message.attachments = []
        self.message.embeds = [
            SimpleNamespace(
                image=SimpleNamespace(url=None),
                thumbnail=SimpleNamespace(url="https://cdn.example/spawn.jpg"),
            )
        ]
        error = aiohttp.ClientResponseError(
            request_info=Mock(), history=(), status=503
        )
        self.cog.http_session = SimpleNamespace(
            get=Mock(
                side_effect=[
                    self.spawn_http_response(error=error),
                    self.spawn_http_response(),
                ]
            )
        )

        with patch("bot.asyncio.sleep", new_callable=AsyncMock):
            image_data, _ = await PokéTwoNamingBot._get_spawn_image(
                self.cog, self.message
            )

        self.assertEqual(image_data, self.image_data)
        self.assertEqual(self.cog.http_session.get.call_count, 2)

    def spawn_http_response(self, error=None, read_error=None):
        response = SimpleNamespace(
            raise_for_status=Mock(side_effect=error),
            read=AsyncMock(return_value=self.image_data, side_effect=read_error),
        )
        context = AsyncMock()
        context.__aenter__.return_value = response
        return context

    def message_for_attachment(self, attachment):
        return SimpleNamespace(
            attachments=[attachment],
            embeds=[],
        )

    async def test_low_confidence_spawn_still_sends_review(self):
        self.channel.id = TRAINING_REVIEW_CHANNEL_ID
        self.recognize.return_value = ("Pikachu", 20.0, 0.02)
        self.cog.pokemon_types = {"Pikachu": []}
        self.cog.reserve_user_ids = Mock(return_value=[])
        self.cog.collection_owners_for_spawn = Mock(return_value=[])

        await self.cog.handle_poketwo_spawn(self.message)

        sent = self.channel.send.await_args.kwargs
        self.assertEqual(sent["embed"].title, "Is this Pokémon correct?")
        self.assertEqual(sent["file"].filename, "spawn-review.webp")
        self.assertEqual(sent["view"].pokemon_name, "Pikachu")
        self.assertEqual(len(self.cog.message_send_times), 1)

    async def test_low_confidence_review_sends_dex_mentions_in_message_content(self):
        self.channel.id = TRAINING_REVIEW_CHANNEL_ID
        self.recognize.return_value = ("Pikachu", 20.0, 0.02)
        self.cog.pokemon_types = {"Pikachu": []}
        self.cog.pokemon_species = {"Pikachu": 25}
        self.cog.bot_state = {
            "dex_tracking": {"123": {"456": {
                "queue": [{"id": 25, "name": "Pikachu"}], "mode": 1,
            }}},
        }
        self.cog.reserve_user_ids = Mock(return_value=[])
        self.cog.collection_owners_for_spawn = Mock(return_value=[])

        await self.cog.handle_poketwo_spawn(self.message)

        self.assertEqual(
            self.channel.send.await_args.kwargs["content"], "Dex pings: <@456>"
        )

    async def test_identical_images_reuse_prediction_but_changed_images_do_not(self):
        self.recognize.side_effect = [
            ("Pikachu", 99.0, 0.02),
            ("Eevee", 88.0, 0.03),
        ]

        first = await self.cog.recognize_cached_spawn_image(b"first")
        repeated = await self.cog.recognize_cached_spawn_image(b"first")
        changed = await self.cog.recognize_cached_spawn_image(b"second")

        self.assertEqual(first[:2], repeated[:2])
        self.assertEqual(changed[:2], ("Eevee", 88.0))
        self.assertEqual(self.recognize.call_count, 2)

    async def test_prediction_cache_evicts_least_recently_used_image(self):
        for index in range(1024):
            image_hash = sha256(str(index).encode()).digest()
            self.cog.spawn_prediction_cache[image_hash] = ("Pikachu", 99.0)
        await self.cog.recognize_cached_spawn_image(b"0")
        self.recognize.return_value = ("Eevee", 88.0, 0.02)

        await self.cog.recognize_cached_spawn_image(b"new")

        self.assertEqual(len(self.cog.spawn_prediction_cache), 1024)
        self.assertIn(sha256(b"0").digest(), self.cog.spawn_prediction_cache)
        self.assertNotIn(sha256(b"1").digest(), self.cog.spawn_prediction_cache)

    async def test_api_shows_download_and_send_times(self):
        self.cog.bot = SimpleNamespace(
            user=None,
            guilds=[SimpleNamespace(name="Private Server")],
        )
        self.cog.store_times = deque(maxlen=100)
        self.cog.json_load_seconds = 0.0
        self.cog.model_load_seconds = 0.0
        self.cog.active_incense_count = Mock(return_value=0)
        self.cog.image_download_times.extend([0.1, 0.2])
        self.cog.message_send_times.extend([0.3, 0.4])
        ctx = SimpleNamespace(send=AsyncMock())

        await PokéTwoNamingBot.api_status.callback(self.cog, ctx)

        fields = {field.name: field.value for field in ctx.send.await_args.kwargs["embed"].fields}
        self.assertEqual(fields["Download Avg"], "150 ms")
        self.assertEqual(fields["Download Latest"], "200 ms")
        self.assertEqual(fields["Send Avg"], "350 ms")
        self.assertEqual(fields["Send Latest"], "400 ms")
        self.assertNotIn(
            "Servers",
            ctx.send.await_args.kwargs["embed"].footer.text,
        )
        self.assertNotIn(
            "Private Server",
            ctx.send.await_args.kwargs["embed"].footer.text,
        )

    async def test_apislow_reports_breakdown_of_slowest_recent_response(self):
        self.cog.spawn_metrics.append(
            {"download": 1.0, "inference": 1.0, "send": 1.0, "total": 9.0}
        )
        self.cog.spawn_metrics.extend(
            [{"download": 0.1, "inference": 0.02, "send": 0.3, "total": 0.5}]
            * 99
        )
        self.cog.spawn_metrics.append(
            {"download": 0.2, "inference": 0.025, "send": 5.6, "total": 5.905}
        )
        ctx = SimpleNamespace(send=AsyncMock())

        await PokéTwoNamingBot.api_slowest.callback(self.cog, ctx)

        embed = ctx.send.await_args.kwargs["embed"]
        fields = {field.name: field.value for field in embed.fields}
        self.assertEqual(
            fields,
            {
                "Download": "200 ms",
                "Inference": "25 ms",
                "Discord send": "5600 ms",
                "Other": "80 ms",
                "Total": "5905 ms",
            },
        )
        self.assertEqual(embed.footer.text, "Window: latest 100 recognitions")

    async def test_apislow_reports_when_no_response_has_been_recorded(self):
        ctx = SimpleNamespace(send=AsyncMock())

        await PokéTwoNamingBot.api_slowest.callback(self.cog, ctx)

        ctx.send.assert_awaited_once_with(
            "No spawn response timings have been recorded yet."
        )


if __name__ == "__main__":
    unittest.main()
