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
                self.assertEqual(
                    sent["embed"].thumbnail.url,
                    "attachment://pokemon.webp",
                )
                self.assertEqual(sent["file"].filename, "pokemon.webp")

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
        self.assertEqual(
            sent["embed"].thumbnail.url,
            "https://cdn.example/spawn.png",
        )
        self.assertNotIn("file", sent)

    async def test_local_custom_sprite_uses_remote_url_without_uploading_file(self):
        self.recognize.return_value = ("Peakychu", 99.0, 0.02)

        with patch("bot.os.path.isfile", return_value=True):
            await self.cog.handle_poketwo_spawn(self.message)

        sent = self.channel.send.await_args.kwargs
        self.assertEqual(
            sent["embed"].thumbnail.url,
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
        self.assertIn("/25.png", sent["embed"].thumbnail.url)
        self.assertEqual(list(self.cog.image_download_times), [0.01])
        self.assertEqual(len(self.cog.message_send_times), 1)
        assert self.cog.last_spawn_metrics is not None
        self.assertEqual(self.cog.last_spawn_metrics["send"], self.cog.message_send_times[0])
        self.assertEqual(list(self.cog.spawn_metrics), [self.cog.last_spawn_metrics])

    async def test_not_assisted_spawn_sends_plain_text_without_embed_or_file(self):
        self.cog.bot_state = {
            "guild_settings": {"123": {"naming": {"mode": "not_assisted"}}}
        }
        self.recognize.return_value = ("Pikachu", 99.0, 0.02)

        with patch("bot.os.path.isfile", return_value=False):
            await self.cog.handle_poketwo_spawn(self.message)

        sent = self.channel.send.await_args.kwargs
        self.assertEqual(sent, {"content": "prediction"})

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
                embed = self.channel.send.await_args.kwargs["embed"]
                self.assertTrue(embed.thumbnail.url.endswith(expected))

        self.message.guild.id = 456
        self.cog.spawn_prediction_cache.clear()
        self.recognize.return_value = ("Charizard", 99.0, 0.02)
        await self.cog.handle_poketwo_spawn(self.message)
        embed = self.channel.send.await_args.kwargs["embed"]
        self.assertTrue(embed.thumbnail.url.endswith("/official-artwork/6.png"))

    def test_new_christmas_sprites_are_indexed_and_url_encoded(self):
        self.cog.bot_state = {
            "guild_settings": {"123": {"naming": {"sprite_theme": "christmas"}}}
        }
        self.cog.christmas_sprite_files = PokéTwoNamingBot.load_sprite_files(
            "Christmas_Sprites"
        )

        for pokemon_name, filename in (
            ("Angel chimecho", "Angel chimecho.png"),
            ("Butterfree", "butterfree.png"),
            ("Candygast", "Candygast.png"),
            ("Helper morgrem", "Helper morgrem.png"),
            ("Helper munchlax", "Helper munchlax.png"),
            ("Iron Boulder", "iron boulder.png"),
            ("Iron Crown", "iron crown.png"),
            ("Kakuna", "kakuna.png"),
            ("Marshadow", "marshadow.png"),
            ("Metapod", "metapod.png"),
            ("Ornament pineco", "Ornament pineco.png"),
            ("Ribbon tarountula", "Ribbon tarountula.png"),
            ("Santa drampa", "Santa drampa.png"),
            ("Sparkler hatterene", "Sparkler hatterene.png"),
            ("Terastal Terapagos", "Terastal Terapagos.png"),
            ("Weedle", "weedle.png"),
        ):
            with self.subTest(pokemon_name=pokemon_name):
                self.assertEqual(
                    self.cog.christmas_sprite_url(pokemon_name, 123),
                    f"https://raw.githubusercontent.com/poketwo-naming/"
                    f"poketwo-naming-/main/Christmas_Sprites/"
                    f"{filename.replace(' ', '%20')}",
                )

    async def test_spawn_preview_is_included_in_the_initial_response(self):
        self.recognize.return_value = ("Pikachu", 99.0, 0.02)
        self.cog.pokemon_sprite_ids["Pikachu"] = 25

        with patch("bot.os.path.isfile", return_value=False):
            await self.cog.handle_poketwo_spawn(self.message)

        self.channel.send.assert_awaited_once()
        sent = self.channel.send.await_args.kwargs
        self.assertIn("/25.png", sent["embed"].thumbnail.url)
        self.channel.send.return_value.edit.assert_not_awaited()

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

    async def test_spawn_image_download_falls_back_after_cached_timeout(self):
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

    async def test_spawn_image_download_prefers_original_url(self):
        attachment = SimpleNamespace(
            content_type="image/png",
            proxy_url="https://media.discordapp.net/image.png?ex=123&is=456",
            read=AsyncMock(),
            url="https://cdn.discordapp.com/image.png?ex=123&is=456",
        )
        self.cog.http_session = object()
        self.cog._read_spawn_image_url = AsyncMock(return_value=self.image_data)

        image_data, _ = await PokéTwoNamingBot._get_spawn_image(
            self.cog,
            self.message_for_attachment(attachment),
        )

        self.assertEqual(image_data, self.image_data)
        self.assertEqual(
            self.cog._read_spawn_image_url.await_args.args[0],
            attachment.url,
        )
        attachment.read.assert_not_awaited()
        self.cog._read_spawn_image_url.assert_awaited_once()

    async def test_spawn_image_download_falls_back_to_proxy_if_original_fails(self):
        attachment = SimpleNamespace(
            content_type="image/png",
            proxy_url="https://media.discordapp.net/image.png?ex=123&is=456",
            read=AsyncMock(),
            url="https://cdn.discordapp.com/image.png?ex=123&is=456",
        )
        self.cog.http_session = object()
        self.cog._read_spawn_image_url = AsyncMock(
            side_effect=[TimeoutError(), self.image_data]
        )

        image_data, _ = await PokéTwoNamingBot._get_spawn_image(
            self.cog,
            self.message_for_attachment(attachment),
        )

        self.assertEqual(image_data, self.image_data)
        self.assertEqual(self.cog._read_spawn_image_url.await_count, 2)
        self.assertEqual(
            self.cog._read_spawn_image_url.await_args_list[0].args[0],
            attachment.url,
        )
        self.assertEqual(
            self.cog._read_spawn_image_url.await_args_list[1].args[0],
            "https://media.discordapp.net/image.png?ex=123&is=456"
            "&width=232&height=232&format=webp",
        )

    async def test_spawn_image_download_falls_back_to_discord_reader(self):
        attachment = SimpleNamespace(
            content_type="image/png",
            proxy_url="https://media.discordapp.net/image.png?ex=123&is=456",
            read=AsyncMock(return_value=self.image_data),
            url="https://cdn.discordapp.com/image.png?ex=123&is=456",
        )
        self.cog.http_session = object()
        self.cog._read_spawn_image_url = AsyncMock(
            side_effect=[TimeoutError(), TimeoutError()]
        )

        with patch("builtins.print") as log:
            image_data, _ = await PokéTwoNamingBot._get_spawn_image(
                self.cog,
                self.message_for_attachment(attachment),
            )

        self.assertEqual(image_data, self.image_data)
        attachment.read.assert_awaited_once_with()
        self.assertEqual(self.cog._read_spawn_image_url.await_count, 2)
        log.assert_not_called()

    async def test_spawn_image_download_does_not_fetch_proxy_after_original(self):
        attachment = SimpleNamespace(
            content_type="image/png",
            proxy_url="https://media.discordapp.net/image.png?ex=123&is=456",
            read=AsyncMock(),
            url="https://cdn.discordapp.com/image.png?ex=123&is=456",
        )
        self.cog.http_session = object()
        self.cog._read_spawn_image_url = AsyncMock(return_value=self.image_data)

        image_data, _ = await PokéTwoNamingBot._get_spawn_image(
            self.cog,
            self.message_for_attachment(attachment),
        )

        self.assertEqual(image_data, self.image_data)
        self.cog._read_spawn_image_url.assert_awaited_once()

    async def test_reused_spawn_url_downloads_each_image(self):
        spawn_url = "https://media.discordapp.net/event-spawn.webp"
        self.message.attachments = [
            SimpleNamespace(
                content_type="image/webp",
                url=spawn_url,
                read=AsyncMock(return_value=self.image_data),
            )
        ]
        self.message.embeds = []
        self.recognize.side_effect = [
            ("Shaymin", 97.53, 0.02),
            ("Venipede", 96.0, 0.02),
        ]
        self.cog._get_spawn_image.side_effect = [
            (b"first spawn", 0.01),
            (b"second spawn", 0.01),
        ]

        await self.cog.handle_poketwo_spawn(self.message)
        await self.cog.handle_poketwo_spawn(self.message)

        self.assertEqual(self.cog._get_spawn_image.await_count, 2)
        self.assertEqual(self.recognize.call_count, 2)
        self.assertEqual(
            [call.args[0] for call in self.cog.format_spawn_prediction.call_args_list],
            ["Shaymin", "Venipede"],
        )

    async def test_embed_spawn_prefers_original_url(self):
        original = "https://cdn.discordapp.com/spawn.jpg?ex=123&"
        proxy = "https://media.discordapp.net/spawn.jpg?ex=123"
        self.message.attachments = []
        self.message.embeds = [
            SimpleNamespace(
                image=SimpleNamespace(url=original, proxy_url=proxy),
                thumbnail=SimpleNamespace(url=None),
            )
        ]
        self.cog.http_session = SimpleNamespace(
            get=Mock(return_value=self.spawn_http_response())
        )
        image_data, _ = await PokéTwoNamingBot._get_spawn_image(
            self.cog, self.message
        )

        self.assertEqual(image_data, self.image_data)
        self.assertEqual(self.cog.http_session.get.call_count, 1)
        requested_url = self.cog.http_session.get.call_args.args[0]
        self.assertEqual(requested_url, original)

    async def test_embed_spawn_falls_back_to_proxy_after_original_fails(self):
        self.message.attachments = []
        self.message.embeds = [
            SimpleNamespace(
                image=SimpleNamespace(
                    url="https://cdn.example/spawn.jpg",
                    proxy_url="https://media.example/spawn.jpg",
                ),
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

        image_data, _ = await PokéTwoNamingBot._get_spawn_image(
            self.cog, self.message
        )

        self.assertEqual(image_data, self.image_data)
        self.assertEqual(self.cog.http_session.get.call_count, 2)
        self.assertEqual(
            self.cog.http_session.get.call_args_list[0].args[0],
            "https://cdn.example/spawn.jpg",
        )
        self.assertEqual(
            self.cog.http_session.get.call_args_list[1].args[0],
            "https://media.example/spawn.jpg?width=232&height=232&format=webp",
        )

    async def test_embed_spawn_attempts_each_media_route_only_once(self):
        self.message.attachments = []
        self.message.embeds = [
            SimpleNamespace(
                image=SimpleNamespace(
                    url="https://cdn.example/spawn.jpg",
                    proxy_url="https://media.example/spawn.jpg",
                ),
                thumbnail=SimpleNamespace(url=None),
            )
        ]
        self.cog.http_session = SimpleNamespace(
            get=Mock(
                side_effect=[
                    self.spawn_http_response(read_error=TimeoutError()),
                    self.spawn_http_response(read_error=TimeoutError()),
                ]
            )
        )

        with patch("builtins.print") as log:
            image_data, _ = await PokéTwoNamingBot._get_spawn_image(
                self.cog, self.message
            )

        self.assertIsNone(image_data)
        self.assertEqual(self.cog.http_session.get.call_count, 2)
        log.assert_called()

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

    async def test_embed_server_error_is_not_retried(self):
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
            get=Mock(return_value=self.spawn_http_response(error=error))
        )

        with patch("builtins.print") as log:
            image_data, _ = await PokéTwoNamingBot._get_spawn_image(
                self.cog, self.message
            )

        self.assertIsNone(image_data)
        self.assertEqual(self.cog.http_session.get.call_count, 1)
        log.assert_called()

    async def test_slow_original_does_not_block_proxy_fallback(self):
        started = asyncio.Event()
        cancelled = asyncio.Event()

        async def read(url):
            if url == "original":
                started.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    cancelled.set()
            return self.image_data

        self.cog._read_spawn_image_url = AsyncMock(side_effect=read)
        download = asyncio.create_task(
            self.cog._read_first_spawn_image(["original", "proxy"])
        )
        await started.wait()
        result = await asyncio.wait_for(download, timeout=0.8)

        self.assertEqual(result, self.image_data)
        self.assertEqual(self.cog._read_spawn_image_url.await_count, 2)
        self.assertTrue(cancelled.is_set())

    async def test_failed_proxy_does_not_cancel_pending_original(self):
        release_original = asyncio.Event()

        async def read(url):
            if url == "original":
                await release_original.wait()
                return self.image_data
            release_original.set()
            raise TimeoutError()

        self.cog._read_spawn_image_url = AsyncMock(side_effect=read)
        result = await asyncio.wait_for(
            self.cog._read_first_spawn_image(["original", "proxy"]),
            timeout=0.8,
        )

        self.assertEqual(result, self.image_data)

    async def test_cancelling_download_cleans_up_both_routes(self):
        started = asyncio.Event()
        cancelled = []

        async def read(url):
            if url == "proxy":
                started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.append(url)

        self.cog._read_spawn_image_url = AsyncMock(side_effect=read)
        download = asyncio.create_task(
            self.cog._read_first_spawn_image(["original", "proxy"])
        )
        await asyncio.wait_for(started.wait(), timeout=0.8)
        download.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await download

        self.assertCountEqual(cancelled, ["original", "proxy"])

    async def test_failed_download_logs_hosts_without_signed_urls(self):
        self.cog._read_spawn_image_url = AsyncMock(side_effect=TimeoutError())
        with patch("builtins.print") as log:
            result = await self.cog._read_first_spawn_image(
                ["https://cdn.example/image?signature=secret",
                 "https://media.example/image?signature=secret"]
            )

        self.assertIsNone(result)
        message = log.call_args.args[0]
        self.assertIn("cdn.example: TimeoutError", message)
        self.assertIn("media.example: TimeoutError", message)
        self.assertNotIn("signature", message)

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

    async def test_low_confidence_review_sends_event_quest_mentions(self):
        self.channel.id = TRAINING_REVIEW_CHANNEL_ID
        self.recognize.return_value = ("Pikachu", 20.0, 0.02)
        self.cog.pokemon_types = {"Pikachu": []}
        self.cog.reserve_user_ids = Mock(return_value=[])
        self.cog.collection_owners_for_spawn = Mock(return_value=[])
        self.cog.event_quest_ping_owners = Mock(return_value=["456"])

        await self.cog.handle_poketwo_spawn(self.message)

        self.assertEqual(
            self.channel.send.await_args.kwargs["content"],
            "Event quest pings: <@456>",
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

    async def test_api_restores_original_layout(self):
        self.cog.bot = SimpleNamespace(
            user=None,
            guilds=[SimpleNamespace(name="Private Server")],
        )
        self.cog.store_times = deque(maxlen=100)
        self.cog.json_load_seconds = 0.0
        self.cog.model_load_seconds = 0.161
        self.cog.active_incense_count = Mock(return_value=0)
        self.cog.spawn_response_times.extend([20.976, 27.01])
        self.cog.inference_times.extend([0.042, 0.562])
        self.cog.image_download_times.extend([11.501, 15.084])
        self.cog.message_send_times.extend([7.391, 10.416])
        ctx = SimpleNamespace(send=AsyncMock())

        await PokéTwoNamingBot.api_status.callback(self.cog, ctx)

        embed = ctx.send.await_args.kwargs["embed"]
        fields = {field.name: field.value for field in embed.fields}
        self.assertEqual(fields["Activity"], "🟡 Active")
        self.assertEqual(fields["Download Avg"], "13292 ms")
        self.assertEqual(fields["Download Latest"], "15084 ms")
        self.assertEqual(fields["Send Latest"], "10416 ms")
        self.assertEqual(fields["Response Avg"], "23993.00 ms")
        self.assertEqual(fields["CSV load"], "161 ms")
        self.assertEqual(fields["Pokémons Named"], "0")
        self.assertTrue(all(field.inline for field in embed.fields))
        self.assertIsNone(embed.description)
        self.assertNotIn(
            "Servers",
            embed.footer.text,
        )
        self.assertNotIn(
            "Private Server",
            embed.footer.text,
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
