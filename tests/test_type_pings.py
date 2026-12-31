import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import discord
from discord.ext import commands
from discord.ext.commands.view import StringView

from bot import (
    EventQuestView,
    EventQuestCustomView,
    EventQuestReplyView,
    EventQuestCountCycleButton,
    EVENT_EVOLVE_FILTER,
    POKETWO_BOT_ID,
    PokéTwoNamingBot,
    QuestPingView,
    TYPE_EMOJIS,
    TYPE_NAMES,
    TypePingView,
)


def event_quest_count_button(view):
    container = view.children[0]
    return next(
        item.accessory
        for item in container.children
        if isinstance(item, discord.ui.Section)
        and isinstance(item.accessory, EventQuestCountCycleButton)
    )


class TypePingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cog = PokéTwoNamingBot.__new__(PokéTwoNamingBot)
        self.cog.bot_state = {
            "type_pings": {},
            "afk": {},
            "reserves": {},
            "shiny_hunts": {},
            "collections": {},
            "quest_helpers": {},
            "event_quest_snapshots": {},
            "quest_pings": {},
        }
        self.cog.pokemon_types = {
            "Bulbasaur": ["grass", "poison"],
            "Charmander": ["fire"],
        }
        self.cog.pokemon_best_names = {
            "Bulbasaur": "Bulbasaur",
            "Charmander": "Charmander",
        }
        self.cog.pokemon_species = {
            "Bulbasaur": 1,
            "Charmander": 4,
            "Alolan Raichu": 26,
        }
        self.cog.save_bot_state = Mock()
        self.user_id = 456

    def interaction(self, user_id=None):
        return SimpleNamespace(
            user=SimpleNamespace(id=user_id or self.user_id),
            response=SimpleNamespace(
                edit_message=AsyncMock(),
                send_message=AsyncMock(),
            ),
        )

    async def test_event_reply_shows_non_catch_quests_and_remaining_commands(self):
        source = SimpleNamespace(author=SimpleNamespace(id=456, bot=False))
        channel = SimpleNamespace(send=AsyncMock())
        message = SimpleNamespace(
            author=SimpleNamespace(id=POKETWO_BOT_ID),
            guild=SimpleNamespace(id=123),
            channel=channel,
            content="",
            embeds=[
                discord.Embed(
                    title="Showdown Tasks (4/6)",
                    description=(
                        "❄ Evolve 10 pokémon (2/10)\n"
                        "❄ Release 11 pokémon (0/11)"
                    ),
                )
            ],
            reference=SimpleNamespace(resolved=source),
        )

        await self.cog.handle_event_quest_message(message)

        sent = channel.send.await_args.kwargs
        self.assertIn("Evolve 10 pokémon (2/10)", sent["content"])
        self.assertIn("Release 11 pokémon (0/11)", sent["content"])
        self.assertIn("🦋", sent["content"])
        self.assertNotIn("Showdown Tasks (4/6)", sent["content"])
        self.assertIn("--lim 11", sent["content"])
        self.assertIn("--lim 8", sent["content"])
        self.assertIn("Helper On", [button.label for button in sent["view"].children])

    async def test_completed_non_catch_quests_have_no_commands(self):
        source = SimpleNamespace(author=SimpleNamespace(id=456, bot=False))
        channel = SimpleNamespace(send=AsyncMock())
        message = SimpleNamespace(
            author=SimpleNamespace(id=POKETWO_BOT_ID),
            guild=SimpleNamespace(id=123),
            channel=channel,
            content="",
            embeds=[
                discord.Embed(
                    title="Showdown Tasks (4/6)",
                    description="✅ ~~Evolve 7 pokémon (7/7)~~\n"
                    "✅ ~~Release 13 pokémon (13/13)~~",
                )
            ],
            reference=SimpleNamespace(resolved=source),
        )

        await self.cog.handle_event_quest_message(message)

        content = channel.send.await_args.kwargs["content"]
        self.assertIn("Evolve 7 pokémon (7/7)", content)
        self.assertIn("Release 13 pokémon (13/13)", content)
        self.assertNotIn("**Release:**", content)
        self.assertNotIn("**Evolve:**", content)

    async def test_quest_snapshots_are_isolated_by_user(self):
        channel = SimpleNamespace(send=AsyncMock())
        for user_id, description in (
            (456, "❄ Catch 8 pokémon from the Alola region (0/8)"),
            (789, "❄ Release 10 pokémon (7/10)"),
        ):
            message = SimpleNamespace(
                author=SimpleNamespace(id=POKETWO_BOT_ID),
                guild=SimpleNamespace(id=123),
                channel=channel,
                content="",
                embeds=[
                    discord.Embed(title="Showdown Tasks (2/6)", description=description)
                ],
                reference=SimpleNamespace(
                    resolved=SimpleNamespace(
                        author=SimpleNamespace(id=user_id, bot=False)
                    )
                ),
            )
            await self.cog.handle_event_quest_message(message)

        self.assertEqual(
            self.cog.event_helper_snapshot(123, 456)["catch_goals"][0]["requirement"],
            {"kind": "region", "value": "Alola"},
        )
        self.assertEqual(self.cog.event_helper_snapshot(123, 789)["release_remaining"], 3)
        self.assertEqual(self.cog.event_helper_snapshot(123, 789)["catch_goals"], [])

    async def test_evolve_search_result_replies_with_listed_numbers(self):
        channel = SimpleNamespace(send=AsyncMock())
        request = SimpleNamespace(
            author=SimpleNamespace(id=456, bot=False),
            content=f"<@{POKETWO_BOT_ID}> p {EVENT_EVOLVE_FILTER} --lim 2",
        )
        message = SimpleNamespace(
            channel=channel,
            content="",
            embeds=[
                discord.Embed(
                    title="Your pokémon",
                    description="`38363` Scatterbug ♀ · Lvl. 10\n"
                    "`27660` Metapod ♀ · Lvl. 34",
                )
            ],
            reference=SimpleNamespace(resolved=request),
        )

        await self.cog.handle_event_evolve_list(message)

        sent = channel.send.await_args.kwargs
        self.assertEqual(
            sent["content"],
            f"**Evolve:**\n`<@{POKETWO_BOT_ID}> evolve 38363 27660`",
        )
        self.assertIs(sent["reference"], message)

    async def test_evolve_search_result_replies_with_all_plain_list_numbers(self):
        channel = SimpleNamespace(send=AsyncMock())
        request = SimpleNamespace(
            author=SimpleNamespace(id=456, bot=False),
            content=f"<@{POKETWO_BOT_ID}> p {EVENT_EVOLVE_FILTER} --lim 5",
        )
        message = SimpleNamespace(
            channel=channel,
            content="",
            embeds=[
                discord.Embed(
                    title="Your pokémon",
                    description=(
                        "12922 Metapod\n9354 Kakuna\n9353 Kakuna\n"
                        "9349 Metapod\n9348 Blipbug\n"
                        "Showing entries 1-5 out of 5."
                    ),
                )
            ],
            reference=SimpleNamespace(resolved=request),
        )

        await self.cog.handle_event_evolve_list(message)

        sent = channel.send.await_args.kwargs
        self.assertEqual(
            sent["content"],
            f"**Evolve:**\n"
            f"`<@{POKETWO_BOT_ID}> evolve 12922 9354 9353 9349 9348`",
        )

    async def test_extract_command_returns_all_plain_pokemon_codes(self):
        source = SimpleNamespace(
            id=999001,
            author=SimpleNamespace(id=POKETWO_BOT_ID),
            content="",
            embeds=[
                discord.Embed(
                    title="Your pokémon",
                    description=(
                        "13983 Scatterbug\n11778 Scatterbug\n99851 Kakuna\n"
                        "34260 Blipbug\n"
                        "Showing entries 1-20 out of 982"
                    ),
                )
            ],
            components=[],
        )
        ctx = SimpleNamespace(
            message=SimpleNamespace(
                reference=SimpleNamespace(resolved=source)
            ),
            channel=SimpleNamespace(),
            send=AsyncMock(),
        )

        await PokéTwoNamingBot.extract_pokemon_codes.callback(self.cog, ctx)

        ctx.send.assert_awaited_once()
        self.assertEqual(
            ctx.send.await_args.args[0],
            "13983 11778 99851 34260",
        )

    async def test_unrelated_pokemon_list_does_not_send_evolve_command(self):
        channel = SimpleNamespace(send=AsyncMock())
        request = SimpleNamespace(
            author=SimpleNamespace(id=456, bot=False), content="@Pokétwo p"
        )
        message = SimpleNamespace(
            channel=channel,
            content="",
            embeds=[discord.Embed(title="Your pokémon", description="`123` Pikachu")],
            reference=SimpleNamespace(resolved=request),
        )

        await self.cog.handle_event_evolve_list(message)

        channel.send.assert_not_awaited()

    async def test_helper_on_starts_the_owners_quest_settings(self):
        self.cog.sync_global_change = Mock()
        self.cog.bot_state["event_quest_snapshots"]["123"] = {
            "456": {
                "catch_goals": [
                    {
                        "text": "Catch 1 pokémon (1/1)",
                        "target": 1,
                        "progress": 1,
                        "complete": True,
                        "requirement": {"kind": "generic", "value": None},
                    },
                    {
                        "text": "Catch 8 grass-type pokémon (0/8)",
                        "target": 8,
                        "progress": 0,
                        "complete": False,
                        "requirement": {"kind": "type", "value": "grass"},
                    }
                ]
            }
        }
        view = EventQuestReplyView(self.cog, 123, 456)
        interaction = self.interaction()

        self.assertTrue(await view.interaction_check(interaction))
        await view.helper_on.callback(interaction)

        settings = self.cog.event_helper_settings(123, 456)
        self.assertTrue(settings["enabled"])
        self.assertEqual(settings["catch_count"], 1)
        self.assertIn("Bulbasaur", self.cog.bot_state["collections"]["123"]["456"])
        interaction.response.send_message.assert_awaited_once()
        other = self.interaction(789)
        self.assertFalse(await view.interaction_check(other))
        self.assertNotIn("789", self.cog.bot_state["quest_helpers"]["123"])

    async def test_alola_helper_pings_globally_even_if_collection_is_muted(self):
        self.cog.sync_global_change = Mock()
        self.cog.pokemon_species["Rowlet"] = 722
        self.cog.pokemon_types["Rowlet"] = ["grass"]
        self.cog.pokemon_best_names["Rowlet"] = "Rowlet"
        self.cog.bot_state["afk"]["456"] = {"collection": True}
        self.cog.bot_state["event_quest_snapshots"]["123"] = {
            "456": {
                "catch_goals": self.cog.parse_event_catch_goals(
                    "❄ Catch 8 pokémon from the Alola region (0/8)"
                )
            }
        }
        self.cog.set_event_helper_count(123, 456, 1)
        self.cog.toggle_event_helper(123, 456)

        content, _ = self.cog.format_spawn_prediction("Rowlet", 90, 999)

        self.assertIn("Event quest pings: <@456>", content)

    async def test_paused_helper_does_not_ping_its_temporary_collection(self):
        self.cog.sync_global_change = Mock()
        self.cog.pokemon_species["Rowlet"] = 722
        self.cog.pokemon_types["Rowlet"] = ["grass"]
        self.cog.pokemon_best_names["Rowlet"] = "Rowlet"
        self.cog.bot_state["event_quest_snapshots"]["123"] = {
            "456": {
                "catch_goals": self.cog.parse_event_catch_goals(
                    "❄ Catch 8 pokémon from the Alola region (0/8)"
                )
            }
        }
        self.cog.set_event_helper_count(123, 456, 1)
        self.cog.toggle_event_helper(123, 456)
        self.cog.toggle_event_helper_pause(123, 456)

        content, _ = self.cog.format_spawn_prediction("Rowlet", 90, 123)

        self.assertNotIn("<@456>", content)

    async def test_event_helper_custom_view_and_block_modal(self):
        view = EventQuestView(self.cog, self.user_id, 123)
        container = view.children[0]
        labels = []
        for item in container.children:
            if isinstance(item, discord.ui.ActionRow):
                labels.extend(
                    child.label
                    for child in item.children
                    if isinstance(child, discord.ui.Button)
                )
        self.assertIn("Block Pokémon", labels)
        self.assertIn("Custom Pokémon", labels)
        custom = EventQuestCustomView(self.cog, self.user_id, 123)
        self.assertTrue(custom.to_components())

    async def test_blocked_pokemon_suppresses_event_helper_ping(self):
        self.cog.sync_global_change = Mock()
        self.cog.pokemon_species["Rowlet"] = 722
        self.cog.pokemon_types["Rowlet"] = ["grass"]
        self.cog.bot_state["event_quest_snapshots"]["123"] = {
            "456": {
                "catch_goals": self.cog.parse_event_catch_goals(
                    "❄ Catch 8 grass-type Pokémon (0/8)"
                )
            }
        }
        self.cog.set_event_helper_count(123, 456, 1)
        self.cog.toggle_event_helper(123, 456)
        self.cog.set_event_helper_blocked(123, 456, ["Rowlet"])

        owners = self.cog.event_quest_ping_owners(123, "Rowlet")

        self.assertNotIn("456", owners)

    async def test_custom_region_selection_limits_event_helper_ping(self):
        self.cog.sync_global_change = Mock()
        self.cog.pokemon_species["Rowlet"] = 722
        self.cog.pokemon_types["Rowlet"] = ["grass"]
        self.cog._get_pokemon_regions = Mock(return_value=["Alola"])
        self.cog.bot_state["event_quest_snapshots"]["123"] = {
            "456": {
                "catch_goals": self.cog.parse_event_catch_goals(
                    "❄ Catch 8 Pokémon from the Alola region (0/8)"
                )
            }
        }
        self.cog.set_event_helper_count(123, 456, 1)
        self.cog.toggle_event_helper(123, 456)
        self.cog.toggle_event_helper_custom(123, 456)
        self.cog.set_event_helper_custom_names(
            123, 456, "regions", "alola", ["Rowlet"]
        )

        self.assertIn("456", self.cog.event_quest_ping_owners(123, "Rowlet"))
        self.assertNotIn(
            "456",
            self.cog.event_quest_ping_owners(123, "Pikachu"),
        )

    async def test_disabled_helper_does_not_suppress_region_quest_pings(self):
        self.cog.bot_state["quest_pings"]["123"] = {"456": ["Alola"]}
        self.cog.toggle_event_helper(123, 456)
        self.cog.toggle_event_helper(123, 456)

        owners = self.cog.quest_ping_owners("Alolan Raichu", 123)

        self.assertIn("456", owners)

    async def test_disabled_helper_prevents_ev_q_reply(self):
        source = SimpleNamespace(author=SimpleNamespace(id=456, bot=False))
        channel = SimpleNamespace(send=AsyncMock())
        message = SimpleNamespace(
            author=SimpleNamespace(id=POKETWO_BOT_ID),
            guild=SimpleNamespace(id=123),
            channel=channel,
            content="",
            embeds=[
                discord.Embed(
                    title="Showdown Tasks (2/6)",
                    description="❄ Catch 8 pokémon from the Alola region (0/8)",
                )
            ],
            reference=SimpleNamespace(resolved=source),
        )
        self.cog.toggle_event_helper(123, 456)
        self.cog.toggle_event_helper(123, 456)

        await self.cog.handle_event_quest_message(message)

        channel.send.assert_not_awaited()

    async def test_selected_quest_count_updates_and_cleans_temporary_collection(self):
        self.cog.sync_global_change = Mock()
        self.cog.pokemon_species["Rowlet"] = 722
        self.cog.pokemon_types["Rowlet"] = ["grass"]
        self.cog.bot_state["collections"]["123"] = {"456": ["Charmander"]}
        goals = self.cog.parse_event_catch_goals(
            "❄ Catch 8 pokémon from the Alola region (0/8)\n"
            "❄ Catch 4 fire-type pokémon (0/4)\n"
            "❄ Catch 5 Female gender pokémon (0/5)"
        )
        self.cog.bot_state["event_quest_snapshots"]["123"] = {
            "456": {"catch_goals": goals}
        }
        self.cog.set_event_helper_count(123, 456, 1)
        self.cog.toggle_event_helper(123, 456)
        collection = self.cog.bot_state["collections"]["123"]["456"]
        self.assertIn("Rowlet", collection)
        self.assertNotIn("Bulbasaur", collection)

        goals[0]["complete"] = True
        self.cog.sync_event_helper_collection(123, 456)
        self.assertNotIn("Rowlet", collection)
        self.assertEqual(collection, ["Charmander"])
        goals[0]["complete"] = False
        self.cog.sync_event_helper_collection(123, 456)

        self.cog.set_event_helper_count(123, 456, 2)
        self.assertNotIn("Bulbasaur", collection)
        self.cog.set_event_helper_count(123, 456, 3)
        self.assertIn("Bulbasaur", collection)
        self.cog.set_event_helper_count(123, 456, 10)
        self.assertIn("Bulbasaur", collection)

        for goal in goals:
            goal["complete"] = True
        self.cog.sync_event_helper_collection(123, 456)
        self.assertEqual(collection, ["Charmander"])
        self.assertFalse(self.cog.event_helper_settings(123, 456)["enabled"])

    async def test_event_quest_pings_respect_membership_and_reservations(self):
        self.cog.sync_global_change = Mock()
        self.cog.pokemon_species["Rowlet"] = 722
        self.cog.pokemon_types["Rowlet"] = ["grass"]
        self.cog.pokemon_best_names["Rowlet"] = "Rowlet"
        self.cog.bot_state["event_quest_snapshots"]["123"] = {
            "456": {
                "catch_goals": self.cog.parse_event_catch_goals(
                    "❄ Catch 8 pokémon from the Alola region (0/8)"
                )
            }
        }
        self.cog.set_event_helper_count(123, 456, 1)
        self.cog.toggle_event_helper(123, 456)
        guild = SimpleNamespace(get_member=Mock(return_value=None))
        self.cog.bot = SimpleNamespace(get_guild=Mock(return_value=guild))

        content, _ = self.cog.format_spawn_prediction("Rowlet", 90, 999)
        self.assertNotIn("<@456>", content)

        guild.get_member.return_value = SimpleNamespace(id=456)
        self.cog.bot_state["reserves"]["999"] = {"Rowlet": ["789"]}
        content, _ = self.cog.format_spawn_prediction("Rowlet", 90, 999)
        self.assertNotIn("<@456>", content)
        self.assertIn("<@789>", content)

    async def test_event_ping_uses_only_selected_incomplete_quests(self):
        self.cog.sync_global_change = Mock()
        self.cog.pokemon_species["Rowlet"] = 722
        goals = self.cog.parse_event_catch_goals(
            "❄ Catch 8 pokémon from the Alola region (0/8)\n"
            "❄ Catch 4 fire-type pokémon (0/4)"
        )
        self.cog.bot_state["event_quest_snapshots"]["123"] = {
            "456": {"catch_goals": goals}
        }
        self.cog.set_event_helper_count(123, 456, 1)
        self.cog.toggle_event_helper(123, 456)
        self.assertEqual(self.cog.event_quest_ping_owners(123, "Rowlet"), ["456"])
        self.assertEqual(self.cog.event_quest_ping_owners(123, "Charmander"), [])

        self.cog.set_event_helper_count(123, 456, 2)
        self.assertEqual(self.cog.event_quest_ping_owners(123, "Charmander"), ["456"])
        self.cog.set_event_helper_count(123, 456, 1)
        goals[0]["complete"] = True
        self.cog.sync_event_helper_collection(123, 456)
        self.assertEqual(self.cog.event_quest_ping_owners(123, "Rowlet"), [])
        self.assertEqual(self.cog.event_quest_ping_owners(123, "Charmander"), ["456"])

    async def test_global_collection_sync_removes_only_temporary_entries_on_stop(self):
        self.cog.pokemon_species["Rowlet"] = 722
        self.cog.pokemon_types["Rowlet"] = ["grass"]
        self.cog.bot_state["collections"]["123"] = {"456": ["Charmander"]}
        self.cog.bot_state["global_sync"] = {"456": {"collection": ["Charmander"]}}
        self.cog.bot = SimpleNamespace(
            guilds=[SimpleNamespace(id=123), SimpleNamespace(id=999)]
        )
        self.cog.bot_state["event_quest_snapshots"]["123"] = {
            "456": {
                "catch_goals": self.cog.parse_event_catch_goals(
                    "❄ Catch 8 pokémon from the Alola region (0/8)"
                )
            }
        }
        self.cog.set_event_helper_count(123, 456, 1)
        self.cog.toggle_event_helper(123, 456)
        self.assertIn("Rowlet", self.cog.bot_state["collections"]["999"]["456"])

        self.cog.stop_event_helper(123, 456)

        self.assertEqual(self.cog.bot_state["collections"]["123"]["456"], ["Charmander"])
        self.assertEqual(self.cog.bot_state["collections"]["999"]["456"], ["Charmander"])

    async def test_confirmed_catches_advance_quests_and_update_collection(self):
        self.cog.sync_global_change = Mock()
        self.cog.pokemon_species["Rowlet"] = 722
        self.cog.pokemon_types["Rowlet"] = ["grass"]
        self.cog.class_names = {"rowlet": "Rowlet", "charmander": "Charmander"}
        self.cog.pokemon_aliases = {}
        goals = self.cog.parse_event_catch_goals(
            "❄ Catch 1 pokémon from the Alola region (0/1)\n"
            "❄ Catch 2 fire-type pokémon (0/2)"
        )
        self.cog.bot_state["event_quest_snapshots"]["123"] = {
            "456": {"catch_goals": goals}
        }
        self.cog.set_event_helper_count(123, 456, 1)
        self.cog.toggle_event_helper(123, 456)
        collection = self.cog.bot_state["collections"]["123"]["456"]
        self.assertIn("Rowlet", collection)

        message = SimpleNamespace(
            guild=SimpleNamespace(id=999),
            content="Congratulations <@456>! You caught a Level 8 Rowlet (50.00%)!",
            embeds=[],
        )
        self.cog.update_event_quests_from_catch(message)

        self.assertTrue(goals[0]["complete"])
        self.assertIn("(1/1)", goals[0]["text"])
        self.assertNotIn("Rowlet", collection)
        self.assertIn("Charmander", collection)
        self.assertTrue(self.cog.event_helper_settings(123, 456)["enabled"])

        message.content = (
            "Congratulations <@456>! You caught a Level 8 Charmander (50.00%)!"
        )
        self.cog.update_event_quests_from_catch(message)
        self.cog.update_event_quests_from_catch(message)
        self.assertTrue(goals[1]["complete"])
        self.assertEqual(collection, [])
        self.assertFalse(self.cog.event_helper_settings(123, 456)["enabled"])

    async def test_gender_quest_only_advances_for_matching_gender(self):
        self.cog.sync_global_change = Mock()
        self.cog.class_names = {"charmander": "Charmander"}
        self.cog.pokemon_aliases = {}
        goals = self.cog.parse_event_catch_goals(
            "❄ Catch 1 Female gender pokémon (0/1)"
        )
        self.cog.bot_state["event_quest_snapshots"]["123"] = {
            "456": {"catch_goals": goals}
        }
        self.cog.set_event_helper_count(123, 456, 1)
        self.cog.toggle_event_helper(123, 456)
        message = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            content="Congratulations <@456>! You caught a Level 8 Charmander ♂ (50.00%)!",
            embeds=[],
        )
        self.cog.update_event_quests_from_catch(message)
        self.assertFalse(goals[0]["complete"])

        message.content = (
            "Congratulations <@456>! You caught a Level 8 Charmander ♀ (50.00%)!"
        )
        self.cog.update_event_quests_from_catch(message)
        self.assertTrue(goals[0]["complete"])

    async def test_spawn_message_does_not_send_event_reply(self):
        channel = SimpleNamespace(send=AsyncMock())
        message = SimpleNamespace(
            author=SimpleNamespace(id=POKETWO_BOT_ID),
            guild=SimpleNamespace(id=123),
            channel=channel,
            content="",
            embeds=[
                discord.Embed(
                    title="A wild pokémon has appeared!",
                    description="Guess the pokémon and type catch to catch it!",
                )
            ],
        )

        await self.cog.handle_event_quest_message(message)

        channel.send.assert_not_awaited()

    async def test_other_task_embeds_do_not_trigger_quest_reply(self):
        channel = SimpleNamespace(send=AsyncMock())
        message = SimpleNamespace(
            author=SimpleNamespace(id=POKETWO_BOT_ID),
            guild=SimpleNamespace(id=123),
            channel=channel,
            content="",
            embeds=[
                discord.Embed(
                    title="Daily Tasks (0/6)",
                    description="Catch 5 pokémon (0/5)",
                )
            ],
            reference=SimpleNamespace(
                resolved=SimpleNamespace(author=SimpleNamespace(id=456, bot=False))
            ),
        )

        await self.cog.handle_event_quest_message(message)

        channel.send.assert_not_awaited()
        self.assertEqual(self.cog.bot_state["event_quest_snapshots"], {})

    async def test_showdown_task_text_in_unrelated_embed_is_not_a_card(self):
        channel = SimpleNamespace(send=AsyncMock())
        message = SimpleNamespace(
            author=SimpleNamespace(id=POKETWO_BOT_ID),
            guild=SimpleNamespace(id=123),
            channel=channel,
            content="",
            embeds=[
                discord.Embed(
                    title="Event news",
                    description="Showdown Tasks (0/6)\nCatch 5 pokémon (0/5)",
                )
            ],
            reference=SimpleNamespace(
                resolved=SimpleNamespace(author=SimpleNamespace(id=456, bot=False))
            ),
        )

        await self.cog.handle_event_quest_message(message)

        channel.send.assert_not_awaited()

    async def test_edited_task_page_gets_one_reply(self):
        self.cog.bot = SimpleNamespace(user=SimpleNamespace(id=999))
        self.cog.bot_state["guild_settings"] = {}
        self.cog.track_incense = Mock()
        self.cog.maybe_pause_after_incense_purchase = AsyncMock()
        channel = SimpleNamespace(send=AsyncMock())
        before = SimpleNamespace(
            content="", embeds=[discord.Embed(title="Daily Tasks (0/6)")]
        )
        after = SimpleNamespace(
            author=SimpleNamespace(id=POKETWO_BOT_ID),
            guild=SimpleNamespace(id=123),
            channel=channel,
            content="",
            embeds=[
                discord.Embed(
                    title="Showdown Tasks (2/6)",
                    description="❄ Release 10 pokémon (7/10)",
                )
            ],
            reference=SimpleNamespace(
                resolved=SimpleNamespace(author=SimpleNamespace(id=456, bot=False))
            ),
        )

        await PokéTwoNamingBot.on_message_edit(self.cog, before, after)
        await PokéTwoNamingBot.on_message_edit(self.cog, after, after)

        channel.send.assert_awaited_once()
        self.assertIn("--lim 3", channel.send.await_args.kwargs["content"])

    async def invoke_ping_command(self, command, arguments=""):
        ctx = SimpleNamespace(
            author=SimpleNamespace(id=self.user_id),
            message=SimpleNamespace(attachments=[]),
            view=StringView(arguments),
            send=AsyncMock(),
        )
        await command._parse_arguments(ctx)
        await command.callback(self.cog, *ctx.args, **ctx.kwargs)
        return ctx

    async def test_type_command_adds_names_and_menu_reflects_saved_selection(self):
        self.cog.bot_state["type_pings"]["456"] = ["grass"]
        ctx = await self.invoke_ping_command(
            PokéTwoNamingBot.type_ping_command, "Water FIRE fairy water"
        )

        self.assertEqual(
            self.cog.bot_state["type_pings"]["456"],
            ["fairy", "fire", "grass", "water"],
        )
        view = ctx.send.await_args.kwargs["view"]
        self.assertIsInstance(view, TypePingView)
        self.assertEqual(
            {option.value for option in view.children[0].options if option.default},
            {"fairy", "fire", "grass", "water"},
        )
        self.assertEqual(self.cog.type_ping_owners("Charmander"), ["456"])
        ctx = await self.invoke_ping_command(PokéTwoNamingBot.type_ping_command)
        self.assertIn("Water ✅", ctx.send.await_args.kwargs["embed"].description)
        self.cog.save_bot_state.assert_called_once()

    async def test_region_command_adds_names_and_menu_reflects_saved_selection(self):
        self.cog.bot_state["quest_pings"] = {"456": ["Alola"]}
        ctx = await self.invoke_ping_command(
            PokéTwoNamingBot.quest_ping_command, "kanto JOHTO kanto"
        )

        self.assertEqual(
            self.cog.bot_state["quest_pings"]["456"], ["Alola", "Johto", "Kanto"]
        )
        view = ctx.send.await_args.kwargs["view"]
        self.assertIsInstance(view, QuestPingView)
        self.assertEqual(
            {option.value for option in view.children[0].options if option.default},
            {"Alola", "Johto", "Kanto"},
        )
        self.assertEqual(self.cog.quest_ping_owners("Alolan Raichu"), ["456"])
        ctx = await self.invoke_ping_command(PokéTwoNamingBot.quest_ping_command)
        self.assertIn("Kanto ✅", ctx.send.await_args.kwargs["embed"].description)
        self.cog.save_bot_state.assert_called_once()

    async def test_invalid_names_do_not_change_either_selection(self):
        for command, state_key, existing, arguments in (
            (PokéTwoNamingBot.type_ping_command, "type_pings", ["grass"], "fire typo"),
            (PokéTwoNamingBot.quest_ping_command, "quest_pings", ["Alola"], "kanto typo"),
        ):
            with self.subTest(state_key=state_key):
                self.cog.bot_state[state_key] = {"456": existing}
                ctx = await self.invoke_ping_command(command, arguments)
                self.assertEqual(self.cog.bot_state[state_key]["456"], existing)
                self.assertIn("typo", ctx.send.await_args.args[0])
        self.cog.save_bot_state.assert_not_called()

    async def test_remove_names_updates_selection_and_menu(self):
        for command, state_key, existing, arguments, expected in (
            (PokéTwoNamingBot.type_ping_command, "type_pings",
             ["fire", "grass", "water"], "remove FIRE water fire", ["grass"]),
            (PokéTwoNamingBot.quest_ping_command, "quest_pings",
             ["Alola", "Johto", "Kanto"], "REMOVE kanto JOHTO kanto", ["Alola"]),
        ):
            with self.subTest(state_key=state_key):
                self.cog.bot_state[state_key] = {"456": existing}
                ctx = await self.invoke_ping_command(command, arguments)
                self.assertEqual(self.cog.bot_state[state_key]["456"], expected)
                view = ctx.send.await_args.kwargs["view"]
                self.assertEqual(
                    [option.value for option in view.children[0].options if option.default],
                    expected,
                )
        self.assertEqual(self.cog.save_bot_state.call_count, 2)

    async def test_removing_last_and_unselected_names_stops_pings(self):
        self.cog.bot_state["type_pings"]["456"] = ["fire"]
        self.cog.bot_state["quest_pings"] = {"456": ["Alola"]}

        await self.invoke_ping_command(
            PokéTwoNamingBot.type_ping_command, "remove fire water"
        )
        await self.invoke_ping_command(
            PokéTwoNamingBot.quest_ping_command, "remove alola kanto"
        )

        self.assertEqual(self.cog.bot_state["type_pings"]["456"], [])
        self.assertEqual(self.cog.bot_state["quest_pings"]["456"], [])
        self.assertEqual(self.cog.type_ping_owners("Charmander"), [])
        self.assertEqual(self.cog.quest_ping_owners("Alolan Raichu"), [])

    async def test_remove_invalid_or_missing_names_does_not_change_selection(self):
        for command, state_key, existing, arguments in (
            (PokéTwoNamingBot.type_ping_command, "type_pings", ["fire"], "remove fire typo"),
            (PokéTwoNamingBot.quest_ping_command, "quest_pings", ["Kanto"], "remove kanto typo"),
            (PokéTwoNamingBot.type_ping_command, "type_pings", ["fire"], "remove"),
            (PokéTwoNamingBot.quest_ping_command, "quest_pings", ["Kanto"], "remove"),
        ):
            with self.subTest(state_key=state_key, arguments=arguments):
                self.cog.bot_state[state_key] = {"456": existing}
                ctx = await self.invoke_ping_command(command, arguments)
                self.assertEqual(self.cog.bot_state[state_key]["456"], existing)
                self.assertTrue(ctx.send.await_args.args[0].startswith("❌"))
        self.cog.save_bot_state.assert_not_called()

    async def test_remove_save_failure_restores_previous_selection(self):
        for command, state_key, existing, arguments in (
            (PokéTwoNamingBot.type_ping_command, "type_pings", ["fire"], "remove fire"),
            (PokéTwoNamingBot.quest_ping_command, "quest_pings", ["Kanto"], "remove kanto"),
        ):
            with self.subTest(state_key=state_key):
                self.cog.bot_state[state_key] = {"456": existing}
                self.cog.save_bot_state.side_effect = OSError("disk full")
                with self.assertLogs("bot", level="ERROR"):
                    ctx = await self.invoke_ping_command(command, arguments)
                self.assertEqual(self.cog.bot_state[state_key]["456"], existing)
                self.assertIn("couldn't save", ctx.send.await_args.args[0])

    async def test_slash_ping_commands_have_add_and_remove_options(self):
        bot = commands.Bot(command_prefix="!", intents=discord.Intents.none())
        for command, name in (
            (PokéTwoNamingBot.slash_type_ping, "tp"),
            (PokéTwoNamingBot.slash_quest_ping, "qp"),
        ):
            with self.subTest(name=name):
                payload = command.to_dict(bot.tree)
                self.assertEqual(payload["name"], name)
                self.assertEqual(
                    [option["name"] for option in payload["options"]],
                    ["add", "remove"],
                )
                self.assertEqual(payload["integration_types"], [0, 1])
                self.assertEqual(payload["contexts"], [0, 1, 2])

    async def test_slash_ping_commands_register_with_cog(self):
        bot = commands.Bot(
            command_prefix="!", intents=discord.Intents.default(), help_command=None
        )
        with patch.object(PokéTwoNamingBot, "cog_load", new_callable=AsyncMock):
            await bot.add_cog(self.cog)
        self.assertIsNotNone(bot.tree.get_command("tp"))
        self.assertIsNotNone(bot.tree.get_command("qp"))

    async def test_slash_and_prefix_commands_update_same_selections(self):
        for prefix, slash, state_key, added, removed in (
            (PokéTwoNamingBot.type_ping_command, PokéTwoNamingBot.slash_type_ping,
             "type_pings", "fire", "water"),
            (PokéTwoNamingBot.quest_ping_command, PokéTwoNamingBot.slash_quest_ping,
             "quest_pings", "Kanto", "Johto"),
        ):
            with self.subTest(state_key=state_key):
                await self.invoke_ping_command(prefix, added)
                await slash.callback(self.cog, self.interaction(), remove=added)
                self.assertEqual(self.cog.bot_state[state_key]["456"], [])
                await slash.callback(self.cog, self.interaction(), add=removed)
                await self.invoke_ping_command(prefix, f"remove {removed}")
                self.assertEqual(self.cog.bot_state[state_key]["456"], [])

    async def test_slash_add_and_remove_share_prefix_selections(self):
        for command, state_key, existing, add, remove, expected in (
            (PokéTwoNamingBot.slash_type_ping, "type_pings", ["fire", "grass"],
             "water FAIRY", "FIRE", ["fairy", "grass", "water"]),
            (PokéTwoNamingBot.slash_quest_ping, "quest_pings", ["Alola", "Kanto"],
             "johto", "ALOLA", ["Johto", "Kanto"]),
        ):
            with self.subTest(state_key=state_key):
                self.cog.bot_state[state_key] = {"456": existing}
                interaction = self.interaction()
                await command.callback(self.cog, interaction, add=add, remove=remove)
                self.assertEqual(self.cog.bot_state[state_key]["456"], expected)
                response = interaction.response.send_message.await_args.kwargs
                self.assertTrue(response["ephemeral"])
                self.assertEqual(
                    {option.value for option in response["view"].children[0].options
                     if option.default},
                    set(expected),
                )
        self.assertEqual(self.cog.save_bot_state.call_count, 2)

    async def test_slash_invalid_empty_and_conflicting_options_do_not_save(self):
        for command, state_key, existing, add, remove in (
            (PokéTwoNamingBot.slash_type_ping, "type_pings", ["fire"], "water", "typo"),
            (PokéTwoNamingBot.slash_quest_ping, "quest_pings", ["Kanto"], " ", None),
            (PokéTwoNamingBot.slash_type_ping, "type_pings", ["fire"], "FIRE", "fire"),
        ):
            with self.subTest(state_key=state_key, add=add, remove=remove):
                self.cog.bot_state[state_key] = {"456": existing}
                interaction = self.interaction()
                await command.callback(self.cog, interaction, add=add, remove=remove)
                self.assertEqual(self.cog.bot_state[state_key]["456"], existing)
                self.assertTrue(
                    interaction.response.send_message.await_args.args[0].startswith("❌")
                )
        self.cog.save_bot_state.assert_not_called()

    async def test_slash_ping_menu_and_save_failure(self):
        self.cog.bot_state["type_pings"]["456"] = ["fire"]
        interaction = self.interaction()
        await PokéTwoNamingBot.slash_type_ping.callback(self.cog, interaction)
        self.assertIsInstance(
            interaction.response.send_message.await_args.kwargs["view"], TypePingView
        )
        self.cog.save_bot_state.assert_not_called()

        self.cog.save_bot_state.side_effect = OSError("disk full")
        interaction = self.interaction()
        with self.assertLogs("bot", level="ERROR"):
            await PokéTwoNamingBot.slash_type_ping.callback(
                self.cog, interaction, remove="fire"
            )
        self.assertEqual(self.cog.bot_state["type_pings"]["456"], ["fire"])
        self.assertIn(
            "couldn't save", interaction.response.send_message.await_args.args[0]
        )

    async def test_command_save_failure_restores_previous_selection(self):
        self.cog.bot_state["type_pings"]["456"] = ["grass"]
        self.cog.save_bot_state.side_effect = OSError("disk full")

        with self.assertLogs("bot", level="ERROR"):
            ctx = await self.invoke_ping_command(
                PokéTwoNamingBot.type_ping_command, "fire"
            )

        self.assertEqual(self.cog.bot_state["type_pings"]["456"], ["grass"])
        self.assertIn("couldn't save", ctx.send.await_args.args[0])

    async def test_region_menu_still_saves_and_rolls_back_on_error(self):
        view = QuestPingView(self.cog, self.user_id)
        interaction = self.interaction()
        await view.update_regions(interaction, ["Kanto", "Johto"])
        self.assertEqual(self.cog.bot_state["quest_pings"]["456"], ["Johto", "Kanto"])

        self.cog.save_bot_state.side_effect = OSError("disk full")
        with self.assertLogs("bot", level="ERROR"):
            await view.update_regions(interaction, ["Alola"])
        self.assertEqual(self.cog.bot_state["quest_pings"]["456"], ["Johto", "Kanto"])
        interaction.response.send_message.assert_awaited_once()

    async def test_quest_pings_match_selected_regions_only(self):
        self.cog.pokemon_species.update({"Chikorita": 152, "Treecko": 252})
        self.cog.pokemon_types.update({"Chikorita": ["grass"], "Treecko": ["grass"]})
        self.cog.pokemon_best_names.update({"Chikorita": "Chikorita", "Treecko": "Treecko"})
        view = QuestPingView(self.cog, self.user_id, guild_id=123)
        select = view.children[0]
        select._values = ["Kanto"]
        await select.callback(self.interaction())

        content, _ = self.cog.format_spawn_prediction("Bulbasaur", 99.0, 123)
        self.assertIn("Quest pings: <@456>", content)
        content, _ = self.cog.format_spawn_prediction("Chikorita", 99.0, 123)
        self.assertNotIn("Quest pings:", content)
        self.assertEqual(self.cog.quest_ping_owners("Treecko", 123), [])

        await view.update_regions(self.interaction(), ["Kanto", "Hoenn"])
        self.assertEqual(self.cog.quest_ping_owners("Treecko", 123), ["456"])
        self.assertEqual(self.cog.quest_ping_owners("Chikorita", 123), [])
        self.assertEqual(self.cog.quest_ping_owners("Treecko", 789), [])

        await view.children[2].callback(self.interaction())
        self.assertEqual(self.cog.quest_ping_owners("Bulbasaur", 123), [])

    def test_pokemon_origin_and_additional_quest_categories(self):
        examples = {
            "Bulbasaur": (1, {"Kanto"}),
            "Chikorita": (152, {"Johto"}),
            "Treecko": (252, {"Hoenn"}),
            "Turtwig": (387, {"Sinnoh"}),
            "Snivy": (495, {"Unova"}),
            "Chespin": (650, {"Kalos"}),
            "Rowlet": (722, {"Alola"}),
            "Grookey": (810, {"Galar"}),
            "Wyrdeer": (899, {"Hisui"}),
            "Sprigatito": (906, {"Paldea"}),
            "Dipplin": (1011, {"Paldea", "Kitakami"}),
            "Bloodmoon Ursaluna": (901, {"Hisui", "Kitakami"}),
            "Great Tusk": (984, {"Paldea", "Paradox"}),
            "Iron Leaves": (1010, {"Paldea", "Paradox"}),
            "Alolan Raichu": (26, {"Kanto", "Alola"}),
            "Blaze Breed Tauros": (128, {"Kanto", "Paldea"}),
            "MissingNo": ("MissingNo", set()),
        }
        self.cog.pokemon_species.update(
            {name: species_id for name, (species_id, _) in examples.items()}
        )
        for name, (_, expected) in examples.items():
            with self.subTest(pokemon=name):
                self.assertEqual(set(self.cog._get_pokemon_regions(name)), expected)

    async def test_pokopia_forms_only_ping_pokopia(self):
        examples = {
            "Chef Dente": 820,
            "Smearguru": 235,
            "Peakychu": 25,
            "Mosslax": 143,
            "Prof Tangrowth": 465,
            "DJ Rotom": 479,
            "Pikachu": 25,
        }
        self.cog.pokemon_species.update(examples)
        self.cog.bot_state["quest_pings"] = {
            "456": ["Pokopia"],
            "789": ["Kanto", "Johto", "Sinnoh", "Galar"],
        }
        for name in examples:
            with self.subTest(pokemon=name):
                expected = ["789"] if name == "Pikachu" else ["456"]
                self.assertEqual(self.cog.quest_ping_owners(name), expected)

        view = QuestPingView(self.cog, self.user_id)
        self.assertIn("Pokopia", [option.value for option in view.children[0].options])

    async def test_region_command_accepts_pokopia(self):
        await self.invoke_ping_command(PokéTwoNamingBot.quest_ping_command, "pokopia")
        self.assertEqual(self.cog.bot_state["quest_pings"]["456"], ["Pokopia"])

    async def test_event_helper_master_and_catch_count_cycle(self):
        self.cog.sync_global_change = Mock()
        self.cog.bot_state["collections"]["123"] = {"456": ["Pikachu"]}
        self.cog.bot_state["event_quest_snapshots"]["123"] = {
            "456": {
                "catch_goals": [
                    {
                        "text": "Catch 12 ground-type Pokémon (0/12)",
                        "target": 12,
                        "progress": 0,
                        "complete": False,
                        "requirement": {"kind": "type", "value": "ground"},
                    }
                ]
            },
        }

        view = EventQuestView(self.cog, self.user_id, 123)
        self.assertLessEqual(len(view.children[0].children), 10)
        self.assertTrue(view.to_components())
        await view.toggle_helper(self.interaction())
        cycle = event_quest_count_button(view)
        await cycle.callback(self.interaction())

        settings = self.cog.event_helper_settings(123, self.user_id)
        self.assertTrue(settings["enabled"])
        self.assertEqual(settings["catch_count"], 1)
        cycle = event_quest_count_button(view)
        await cycle.callback(self.interaction())
        self.assertEqual(
            self.cog.event_helper_settings(123, self.user_id)["catch_count"],
            2,
        )
        container = view.children[0]
        text = "\n".join(
            item.content
            for item in container.children
            if isinstance(item, discord.ui.TextDisplay)
        )
        self.assertIn("Quest Status:** Running", text)
        self.assertTrue(
            any(
                isinstance(item, discord.ui.TextDisplay)
                and "Catch Quests:" in item.content
                for item in container.children
            )
        )

        await view.stop(self.interaction())
        settings = self.cog.event_helper_settings(123, self.user_id)
        self.assertFalse(settings["enabled"])
        self.assertEqual(settings["catch_count"], 0)

    async def test_event_helper_parses_showdown_task_lines(self):
        text = """Showdown Tasks (5/6)
✅ Release 12 Pokémon (10/12)
✅ Catch 25 Pokémon (13/25)
⚪ Catch 6 ground-type Pokémon (0/6)
⚪ Catch 8 Pokémon from the Alola region (0/8)"""

        goals = self.cog.parse_event_catch_goals(text)

        self.assertEqual(len(goals), 3)
        self.assertEqual(goals[0]["target"], 25)
        self.assertEqual(goals[0]["progress"], 13)
        self.assertEqual(goals[1]["requirement"], {"kind": "type", "value": "ground"})
        self.assertEqual(goals[2]["requirement"], {"kind": "region", "value": "Alola"})

    async def test_event_helper_sends_reply_for_poketwo_quest_embed(self):
        embed = discord.Embed(
            title="Showdown Tasks (5/6)",
            description=(
                "✅ Catch 25 Pokémon (13/25)\n"
                "⚪ Catch 6 ground-type Pokémon (0/6)\n"
                "⚪ Catch 8 Pokémon from the Alola region (0/8)"
            ),
        )
        channel = SimpleNamespace(send=AsyncMock())
        guild = SimpleNamespace(id=123)
        message = SimpleNamespace(
            guild=guild,
            channel=channel,
            content="",
            embeds=[embed],
            author=SimpleNamespace(id=987654),
            reference=SimpleNamespace(
                resolved=SimpleNamespace(author=SimpleNamespace(id=456, bot=False))
            ),
        )

        await self.cog.handle_event_quest_message(message)

        channel.send.assert_awaited_once()
        sent = channel.send.await_args.kwargs
        self.assertNotIn("embed", sent)
        self.assertIsInstance(sent["view"], EventQuestReplyView)
        self.assertIs(sent["reference"], message)

    async def test_user_ev_q_sends_event_helper_immediately(self):
        self.cog.bot = SimpleNamespace(user=SimpleNamespace(id=999))
        channel = SimpleNamespace(send=AsyncMock())
        guild = SimpleNamespace(id=123)
        message = SimpleNamespace(
            author=SimpleNamespace(id=456),
            guild=guild,
            channel=channel,
            content="@Pokétwo ev q",
            embeds=[],
        )

        await PokéTwoNamingBot.on_message(self.cog, message)

        channel.send.assert_not_awaited()

    async def test_mention_id_ev_q_sends_event_helper_immediately(self):
        self.cog.bot = SimpleNamespace(user=SimpleNamespace(id=999))
        channel = SimpleNamespace(send=AsyncMock())
        guild = SimpleNamespace(id=123)
        message = SimpleNamespace(
            author=SimpleNamespace(id=456),
            guild=guild,
            channel=channel,
            content=f"<@{POKETWO_BOT_ID}> ev q",
            embeds=[],
        )

        await PokéTwoNamingBot.on_message(self.cog, message)

        channel.send.assert_not_awaited()

    async def test_poketwo_on_message_sends_event_helper_reply(self):
        self.cog.bot = SimpleNamespace(user=SimpleNamespace(id=999))
        self.cog.bot_state["guild_settings"] = {}
        self.cog.track_incense = Mock()
        self.cog.maybe_pause_after_incense_purchase = AsyncMock()
        self.cog.premium_tier = Mock(return_value=None)
        channel = SimpleNamespace(id=10, send=AsyncMock())
        guild = SimpleNamespace(id=123)
        embed = discord.Embed(
            title="Showdown Tasks (5/6)",
            description="Catch 25 Pokémon (13/25)",
        )
        message = SimpleNamespace(
            author=SimpleNamespace(id=POKETWO_BOT_ID),
            guild=guild,
            channel=channel,
            content="",
            embeds=[embed],
            reference=SimpleNamespace(
                resolved=SimpleNamespace(author=SimpleNamespace(id=456, bot=False))
            ),
        )

        await PokéTwoNamingBot.on_message(self.cog, message)

        channel.send.assert_awaited_once()
        sent = channel.send.await_args.kwargs
        self.assertNotIn("embed", sent)
        self.assertIsInstance(sent["view"], EventQuestReplyView)

    async def test_poketwo_component_task_card_sends_event_helper_reply(self):
        self.cog.bot = SimpleNamespace(user=SimpleNamespace(id=999))
        self.cog.bot_state["guild_settings"] = {}
        self.cog.track_incense = Mock()
        self.cog.maybe_pause_after_incense_purchase = AsyncMock()
        self.cog.premium_tier = Mock(return_value=None)
        channel = SimpleNamespace(id=10, send=AsyncMock())
        card = discord.components.Container(
            {
                "type": 17,
                "components": [
                    {"type": 10, "content": "## 📋 Showdown Tasks (5/6)"},
                    {
                        "type": 10,
                        "content": (
                            "✅ ~~Catch 28 pokémon (28/28)~~\n"
                            "❄️ Catch 8 pokémon from the Alola region (0/8)"
                        ),
                    },
                ],
            },
            None,
        )
        message = SimpleNamespace(
            author=SimpleNamespace(id=POKETWO_BOT_ID),
            guild=SimpleNamespace(id=123),
            channel=channel,
            content="",
            embeds=[],
            components=[card],
            reference=SimpleNamespace(
                resolved=SimpleNamespace(author=SimpleNamespace(id=456, bot=False))
            ),
        )

        await PokéTwoNamingBot.on_message(self.cog, message)

        channel.send.assert_awaited_once()
        self.assertIsInstance(
            channel.send.await_args.kwargs["view"], EventQuestReplyView
        )
        goals = self.cog.event_helper_snapshot(123, 456)["catch_goals"]
        self.assertEqual(goals[-1]["requirement"], {"kind": "region", "value": "Alola"})
        self.assertEqual(goals[-1]["progress"], 0)

    async def test_unrelated_component_message_does_not_send_event_helper(self):
        card = discord.components.Container(
            {
                "type": 17,
                "components": [{"type": 10, "content": "Catch a Pokémon!"}],
            },
            None,
        )
        channel = SimpleNamespace(send=AsyncMock())
        message = SimpleNamespace(
            author=SimpleNamespace(id=POKETWO_BOT_ID),
            guild=SimpleNamespace(id=123),
            channel=channel,
            content="",
            embeds=[],
            components=[card],
        )

        await self.cog.handle_event_quest_message(message)

        channel.send.assert_not_awaited()

    async def test_event_helper_completed_goals_disable_helper_and_keep_existing_collection(self):
        self.cog.sync_global_change = Mock()
        self.cog.bot_state["collections"]["123"] = {"456": ["Bulbasaur"]}
        self.cog.bot_state["event_quest_snapshots"]["123"] = {
            "456": {
                "catch_goals": [
                    {
                        "text": "Catch 12 Pokémon (12/12)",
                        "target": 12,
                        "progress": 12,
                        "complete": True,
                        "requirement": {"kind": "generic", "value": None},
                    }
                ]
            },
        }
        settings = self.cog.event_helper_settings(123, self.user_id)
        settings["enabled"] = True
        settings["catch_count"] = 1
        settings["temporary_additions"] = {"Bulbasaur": True}

        self.cog.sync_event_helper_collection(123, self.user_id)

        settings = self.cog.event_helper_settings(123, self.user_id)
        self.assertFalse(settings["enabled"])
        self.assertEqual(settings["catch_count"], 0)
        self.assertIn("Bulbasaur", self.cog.bot_state["collections"]["123"]["456"])

    async def test_menu_displays_all_types_and_initial_off_state(self):
        view = TypePingView(self.cog, self.user_id)

        self.assertEqual(view.build_embed().title, "Type Pings")
        self.assertIn(f"{TYPE_EMOJIS['bug']} Bug ❌", view.build_embed().description)
        self.assertEqual(len(view.children[0].options), len(TYPE_NAMES))
        self.assertEqual(
            [button.label for button in view.children[1:]],
            ["All On", "All Off"],
        )
        self.assertFalse(any(option.default for option in view.children[0].options))

    async def test_select_and_all_buttons_update_saved_types(self):
        view = TypePingView(self.cog, self.user_id)
        select = view.children[0]
        select._values = ["grass", "poison"]
        interaction = self.interaction()

        await select.callback(interaction)

        self.assertEqual(
            self.cog.bot_state["type_pings"][str(self.user_id)],
            ["grass", "poison"],
        )
        self.assertEqual(self.cog.save_bot_state.call_count, 1)
        self.assertTrue(
            all(
                option.default == (option.value in {"grass", "poison"})
                for option in view.children[0].options
            )
        )

        await view.children[1].callback(interaction)
        self.assertEqual(
            self.cog.bot_state["type_pings"][str(self.user_id)],
            list(TYPE_NAMES),
        )
        await view.children[2].callback(interaction)
        self.assertEqual(self.cog.bot_state["type_pings"][str(self.user_id)], [])

    async def test_other_user_cannot_change_settings(self):
        view = TypePingView(self.cog, self.user_id)

        await view.children[1].callback(self.interaction(user_id=789))

        self.cog.save_bot_state.assert_not_called()
        self.assertEqual(self.cog.bot_state["type_pings"], {})

    async def test_dual_type_spawn_pings_each_matching_user_once(self):
        self.cog.bot_state["type_pings"] = {
            "456": ["grass", "poison"],
            "789": ["water"],
        }

        content, _ = self.cog.format_spawn_prediction("Bulbasaur", 99.0, 123)

        self.assertIn("Type pings: <@456>", content)
        self.assertNotIn("<@789>", content)
        self.assertEqual(self.cog.type_ping_owners("Bulbasaur"), ["456"])

    async def test_type_ping_respects_user_ping_preference(self):
        self.cog.bot_state["type_pings"] = {
            "456": ["grass"],
            "789": ["grass"],
        }
        self.cog.bot_state["afk"] = {
            "789": {"typeping": True},
        }

        content, _ = self.cog.format_spawn_prediction("Bulbasaur", 99.0, 123)

        self.assertIn("Type pings: <@456>", content)
        self.assertNotIn("<@789>", content)
        self.assertEqual(self.cog.type_ping_owners("Bulbasaur"), ["456"])

    async def test_leaving_or_ban_clears_only_that_servers_member_data(self):
        self.cog.bot = SimpleNamespace(
            guilds=[SimpleNamespace(id=123), SimpleNamespace(id=789)]
        )
        self.cog.bot_state.update(
            {
                "shiny_hunts": {
                    "123": {"456": {"pokemon": "Charmander"}},
                    "789": {"456": {"pokemon": "Bulbasaur"}},
                },
                "collections": {
                    "123": {"456": ["Charmander"]},
                    "789": {"456": ["Bulbasaur"]},
                },
                "type_pings": {
                    "123": {"456": ["fire"]},
                    "789": {"456": ["grass"]},
                },
                "quest_pings": {
                    "123": {"456": ["Kanto"]},
                    "789": {"456": ["Johto"]},
                },
            }
        )

        member = SimpleNamespace(
            id=456,
            guild=SimpleNamespace(id=123),
        )
        await PokéTwoNamingBot.on_member_remove(self.cog, member)

        for state_key in (
            "shiny_hunts",
            "collections",
            "type_pings",
            "quest_pings",
        ):
            self.assertNotIn("456", self.cog.bot_state[state_key]["123"])
            self.assertIn("456", self.cog.bot_state[state_key]["789"])
        self.cog.save_bot_state.assert_called_once_with()

        self.cog.save_bot_state.reset_mock()
        await PokéTwoNamingBot.on_member_ban(
            self.cog,
            SimpleNamespace(id=789),
            SimpleNamespace(id=456),
        )

        for state_key in (
            "shiny_hunts",
            "collections",
            "type_pings",
            "quest_pings",
        ):
            self.assertNotIn("456", self.cog.bot_state[state_key]["789"])
        self.cog.save_bot_state.assert_called_once_with()

    async def test_member_cleanup_migrates_legacy_pings_to_other_servers(self):
        guild_123 = SimpleNamespace(id=123, get_member=Mock(return_value=None))
        guild_789 = SimpleNamespace(
            id=789,
            get_member=Mock(return_value=SimpleNamespace(id=456)),
        )
        guild_999 = SimpleNamespace(id=999, get_member=Mock(return_value=None))
        self.cog.bot = SimpleNamespace(
            guilds=[guild_123, guild_789, guild_999]
        )
        self.cog.bot_state["type_pings"] = {"456": ["fire"]}
        self.cog.bot_state["quest_pings"] = {"456": ["Kanto"]}

        self.cog.clear_member_server_data(123, 456)

        self.assertNotIn("456", self.cog.bot_state["type_pings"])
        self.assertNotIn("456", self.cog.bot_state["quest_pings"])
        self.assertEqual(
            self.cog.bot_state["type_pings"]["789"]["456"],
            ["fire"],
        )
        self.assertEqual(
            self.cog.bot_state["quest_pings"]["789"]["456"],
            ["Kanto"],
        )
        self.assertNotIn("999", self.cog.bot_state["type_pings"])
        self.assertNotIn("999", self.cog.bot_state["quest_pings"])

    async def test_spawn_omits_pings_for_users_who_left_the_server(self):
        guild = SimpleNamespace(
            id=123,
            get_member=Mock(
                side_effect=lambda user_id: (
                    SimpleNamespace(id=user_id) if user_id == 456 else None
                )
            ),
        )
        self.cog.bot = SimpleNamespace(
            get_guild=Mock(return_value=guild),
            guilds=[guild],
        )
        self.cog.bot_state.update(
            {
                "shiny_hunts": {
                    "123": {
                        "456": {"pokemon": "Bulbasaur"},
                        "789": {"pokemon": "Bulbasaur"},
                    }
                },
                "collections": {
                    "123": {
                        "456": ["Bulbasaur"],
                        "789": ["Bulbasaur"],
                    }
                },
                "type_pings": {
                    "123": {
                        "456": ["grass"],
                        "789": ["grass"],
                    }
                },
                "quest_pings": {
                    "123": {
                        "456": ["Kanto"],
                        "789": ["Kanto"],
                    }
                },
            }
        )

        content, _ = self.cog.format_spawn_prediction("Bulbasaur", 99.0, 123)

        self.assertIn("Shiny hunt pings: <@456>", content)
        self.assertIn("Collection pings: <@456>", content)
        self.assertIn("Type pings: <@456>", content)
        self.assertIn("Quest pings: <@456>", content)
        self.assertNotIn("<@789>", content)

    async def test_reserve_override_hides_type_pings(self):
        self.cog.bot_state["type_pings"] = {
            "456": ["grass"],
        }
        self.cog.bot_state["reserves"] = {
            "123": {
                "Bulbasaur": "789",
            }
        }

        content, _ = self.cog.format_spawn_prediction("Bulbasaur", 99.0, 123)

        self.assertIn("### RESERVED: <@789>", content)
        self.assertNotIn("Type pings:", content)


if __name__ == "__main__":
    unittest.main()
