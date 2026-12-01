import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from bot import PokéTwoNamingBot


class GlobalSyncTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cog = PokéTwoNamingBot.__new__(PokéTwoNamingBot)
        self.cog.bot_state = {
            "shiny_hunts": {
                "123": {"456": {"pokemon": "Pikachu", "all_forms": True}},
                "789": {"456": {"pokemon": "Eevee"}, "999": {"pokemon": "Eevee"}},
            },
            "collections": {
                "123": {"456": ["Pikachu", "Eevee"]},
                "789": {"456": ["Eevee"], "999": ["Eevee"]},
            },
            "categories": {},
            "afk": {},
        }
        self.cog.bot = SimpleNamespace(
            guilds=[SimpleNamespace(id=123), SimpleNamespace(id=789)]
        )
        self.cog.class_names = {"pikachu": "Pikachu", "eevee": "Eevee"}
        self.cog.pokemon_aliases = {}
        self.cog.pokemon_species = {"Pikachu": 25, "Eevee": 133}
        self.cog.save_bot_state = Mock()
        self.ctx = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            author=SimpleNamespace(id=456),
            invoked_subcommand=None,
            send=AsyncMock(),
        )

    async def test_commands_copy_and_sync_changes_independently(self):
        await PokéTwoNamingBot.global_shiny_hunt.callback(self.cog, self.ctx)
        await PokéTwoNamingBot.global_collection.callback(self.cog, self.ctx)
        state = self.cog.bot_state
        self.assertEqual(state["shiny_hunts"]["789"]["456"], state["shiny_hunts"]["123"]["456"])
        self.assertEqual(state["collections"]["789"]["456"], ["Pikachu", "Eevee"])
        self.assertEqual(state["collections"]["789"]["999"], ["Eevee"])
        self.assertIsNot(state["collections"]["789"]["456"], state["collections"]["123"]["456"])

        self.ctx.guild.id = 789
        await PokéTwoNamingBot.shiny_hunt.callback(self.cog, self.ctx, pokemon_name="Eevee")
        view = self.ctx.send.await_args.kwargs["view"]
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=456),
            response=SimpleNamespace(edit_message=AsyncMock()),
        )
        await view.confirm_switch.callback(interaction)
        self.assertEqual(state["shiny_hunts"]["123"]["456"]["pokemon"], "Eevee")
        self.assertFalse(state["shiny_hunts"]["123"]["456"]["all_forms"])

        await PokéTwoNamingBot.remove_collection.callback(self.cog, self.ctx, pokemon_input="Pikachu")
        self.assertEqual(state["collections"]["123"]["456"], ["Eevee"])
        await PokéTwoNamingBot.add_collection.callback(self.cog, self.ctx, pokemon_input="Pikachu")
        self.assertEqual(state["collections"]["123"]["456"], ["Eevee", "Pikachu"])
        await PokéTwoNamingBot.clear_collection.callback(self.cog, self.ctx)
        await PokéTwoNamingBot.clear_shiny_hunt.callback(self.cog, self.ctx)
        self.assertNotIn("456", state["collections"]["123"])
        self.assertNotIn("456", state["shiny_hunts"]["123"])
        self.assertEqual(state["shiny_hunts"]["789"]["999"], {"pokemon": "Eevee"})

    async def test_buttons_control_each_and_both_syncs(self):
        await PokéTwoNamingBot.global_sync_settings.callback(self.cog, self.ctx)
        view = self.ctx.send.await_args.kwargs["view"]
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=456),
            response=SimpleNamespace(edit_message=AsyncMock(), send_message=AsyncMock()),
        )
        interaction.user.id = 999
        await view.children[0].callback(interaction)
        self.assertFalse(self.cog.global_sync_enabled(456, "shiny_hunt"))
        interaction.response.send_message.assert_awaited_once()

        interaction.user.id = 456
        await view.children[0].callback(interaction)
        self.assertTrue(self.cog.global_sync_enabled(456, "shiny_hunt"))
        self.assertFalse(self.cog.global_sync_enabled(456, "collection"))
        await view.children[2].callback(interaction)
        self.assertTrue(self.cog.global_sync_enabled(456, "collection"))
        await view.children[0].callback(interaction)
        self.assertFalse(self.cog.global_sync_enabled(456, "shiny_hunt"))
        self.assertTrue(self.cog.global_sync_enabled(456, "collection"))
        self.cog.set_shiny_hunt(123, 456, "Eevee")
        self.assertEqual(self.cog.bot_state["shiny_hunts"]["789"]["456"]["pokemon"], "Pikachu")
        await view.children[3].callback(interaction)
        self.assertFalse(self.cog.global_sync_enabled(456, "collection"))
        await PokéTwoNamingBot.remove_collection.callback(self.cog, self.ctx, pokemon_input="Pikachu")
        self.assertEqual(self.cog.bot_state["collections"]["789"]["456"], ["Pikachu", "Eevee"])

    async def test_empty_source_replaces_existing_and_new_servers_are_synced(self):
        self.cog.bot_state["shiny_hunts"]["123"].pop("456")
        self.cog.bot_state["collections"]["123"].pop("456")
        await PokéTwoNamingBot.global_shiny_hunt.callback(self.cog, self.ctx)
        await PokéTwoNamingBot.global_collection.callback(self.cog, self.ctx)
        self.assertNotIn("456", self.cog.bot_state["shiny_hunts"]["789"])
        self.assertNotIn("456", self.cog.bot_state["collections"]["789"])

        self.cog.set_shiny_hunt(123, 456, "Pikachu", True)
        await PokéTwoNamingBot.add_collection.callback(self.cog, self.ctx, pokemon_input="Eevee")
        self.cog.bot.guilds.append(SimpleNamespace(id=555))
        await self.cog.on_ready()
        self.assertEqual(self.cog.bot_state["shiny_hunts"]["555"]["456"]["pokemon"], "Pikachu")
        self.assertEqual(self.cog.bot_state["collections"]["555"]["456"], ["Eevee"])
        self.cog.clear_member_server_data(555, 456)
        member = SimpleNamespace(id=456, guild=SimpleNamespace(id=555))
        await self.cog.on_member_join(member)
        self.assertEqual(self.cog.bot_state["collections"]["555"]["456"], ["Eevee"])
        self.assertTrue(self.cog.bot_state["shiny_hunts"]["555"]["456"]["all_forms"])

    async def test_new_guild_is_synced_and_only_members_are_pinged(self):
        await PokéTwoNamingBot.global_shiny_hunt.callback(self.cog, self.ctx)
        await PokéTwoNamingBot.global_collection.callback(self.cog, self.ctx)
        guild = SimpleNamespace(
            id=555,
            me=None,
            system_channel=None,
            text_channels=[],
            get_member=Mock(return_value=None),
        )
        self.cog.bot.guilds.append(guild)
        self.cog.bot.get_guild = Mock(return_value=guild)
        with patch("builtins.print"):
            await self.cog.on_guild_join(guild)
        self.assertEqual(self.cog.bot_state["collections"]["555"]["456"], ["Pikachu", "Eevee"])
        self.assertEqual(self.cog.shiny_hunters_for_spawn(555, "Pikachu"), [])
        self.assertEqual(self.cog.collection_owners_for_spawn(555, "Eevee"), [])
        guild.get_member.return_value = SimpleNamespace(id=456)
        self.assertEqual(self.cog.shiny_hunters_for_spawn(555, "Pikachu"), ["456"])
        self.assertEqual(self.cog.collection_owners_for_spawn(555, "Eevee"), ["456"])

    async def test_reenabling_uses_current_server_as_source(self):
        await PokéTwoNamingBot.global_collection.callback(self.cog, self.ctx)
        self.cog.set_global_sync(123, 456, ["collection"], False)
        await PokéTwoNamingBot.remove_collection.callback(self.cog, self.ctx, pokemon_input="Pikachu")
        self.assertEqual(self.cog.bot_state["collections"]["789"]["456"], ["Pikachu", "Eevee"])
        self.ctx.guild.id = 789
        await PokéTwoNamingBot.global_sync_settings.callback(self.cog, self.ctx)
        view = self.ctx.send.await_args.kwargs["view"]
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=456),
            response=SimpleNamespace(edit_message=AsyncMock(), send_message=AsyncMock()),
        )
        await view.children[1].callback(interaction)
        self.assertEqual(self.cog.bot_state["collections"]["123"]["456"], ["Pikachu", "Eevee"])

    async def test_settings_and_data_survive_state_reload(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            with patch("bot.BOT_STATE_FILE", str(path)):
                self.cog.save_bot_state = PokéTwoNamingBot.save_bot_state.__get__(self.cog)
                await PokéTwoNamingBot.global_collection.callback(self.cog, self.ctx)
                self.cog.bot_state = self.cog.load_bot_state()
                self.assertTrue(self.cog.global_sync_enabled(456, "collection"))
                self.ctx.guild.id = 789
                await PokéTwoNamingBot.remove_collection.callback(self.cog, self.ctx, pokemon_input="Pikachu")
                with path.open(encoding="utf-8") as file:
                    saved = json.load(file)
                self.assertEqual(saved["collections"]["123"]["456"], ["Eevee"])
                self.assertEqual(saved["global_sync"]["456"]["collection"], ["Eevee"])

    async def test_commands_reject_direct_messages(self):
        self.ctx.guild = None
        for command in (
            PokéTwoNamingBot.global_shiny_hunt,
            PokéTwoNamingBot.global_collection,
            PokéTwoNamingBot.global_sync_settings,
        ):
            await command.callback(self.cog, self.ctx)
        self.assertEqual(self.ctx.send.await_count, 3)
        self.assertNotIn("global_sync", self.cog.bot_state)
