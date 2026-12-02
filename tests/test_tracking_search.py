import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord

from bot import SEARCH_CHANNEL_ID, PokéTwoNamingBot


class TrackingSearchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.alice = SimpleNamespace(
            id=101,
            name="alice",
            display_name="Alice",
            global_name="Alice",
        )
        self.bob = SimpleNamespace(
            id=202,
            name="bob",
            display_name="Bob",
            global_name="Bob",
        )
        members = {member.id: member for member in (self.alice, self.bob)}
        guild = SimpleNamespace(
            id=123,
            members=list(members.values()),
            get_member=members.get,
        )
        self.channel_messages = [
            SimpleNamespace(
                author=self.alice,
                content=(
                    "Shinyhunt: Alolan Meowth\n"
                    "Collection: Eevee, Pikachu"
                ),
            ),
            SimpleNamespace(
                author=self.bob,
                content=(
                    "Shinyhunt: Pikachu\n"
                    "Collection: Alolan Meowth"
                ),
            ),
            SimpleNamespace(
                author=self.alice,
                content="Collection: Meowth",
            ),
        ]

        async def history(**kwargs):
            self.assertEqual(kwargs, {"limit": 500, "oldest_first": False})
            for message in self.channel_messages:
                yield message

        self.ctx = SimpleNamespace(
            guild=guild,
            channel=SimpleNamespace(id=SEARCH_CHANNEL_ID, history=history),
            author=SimpleNamespace(id=999),
            send=AsyncMock(),
        )
        self.cog = PokéTwoNamingBot.__new__(PokéTwoNamingBot)
        self.cog.bot_state = {
            "shiny_hunts": {
                "123": {
                    "101": {"pokemon": "Meowth", "all_forms": True},
                    "202": {"pokemon": "Pikachu", "all_forms": False},
                }
            },
            "collections": {
                "123": {
                    "101": ["Eevee", "Pikachu", "Raichu"],
                    "202": ["Alolan Meowth", "Raichu"],
                }
            },
            "afk": {
                "101": {"shiny_hunt": True, "collection": True},
            },
        }
        self.cog.class_names = {
            "meowth": "Meowth",
            "alolan meowth": "Alolan Meowth",
            "pikachu": "Pikachu",
            "eevee": "Eevee",
            "raichu": "Raichu",
        }
        self.cog.pokemon_aliases = {}
        self.cog.pokemon_species = {
            "Meowth": 52,
            "Alolan Meowth": 52,
            "Pikachu": 25,
            "Eevee": 133,
            "raichu": 26,
        }

    async def search(self, query: str):
        await PokéTwoNamingBot.search_tracking.callback(
            self.cog, self.ctx, query=query
        )
        return self.ctx.send.await_args.kwargs

    async def test_command_is_restricted_to_search_channel(self):
        self.ctx.channel.id = SEARCH_CHANNEL_ID + 1

        await self.search("Pikachu")

        self.ctx.send.assert_awaited_once()
        self.assertIn("can only be used", self.ctx.send.await_args.args[0])

    async def test_pokemon_search_lists_hunters_and_collectors_without_pings(self):
        sent = await self.search("Alolan Meowth")
        embed = sent["embed"]

        self.assertEqual(embed.title, "Alolan Meowth Tracking")
        self.assertEqual(
            {field.name: field.value for field in embed.fields},
            {
                "Shiny hunt": "• Alice",
                "Collection": "• Bob",
            },
        )
        self.assertIsInstance(
            sent["allowed_mentions"],
            discord.AllowedMentions,
        )
        self.assertFalse(sent["allowed_mentions"].users)
        self.assertFalse(sent["allowed_mentions"].roles)
        self.assertNotIn("<@", embed.fields[0].value)
        self.assertNotIn("<@", embed.fields[1].value)

    async def test_server_wide_tracking_is_not_included(self):
        sent = await self.search("Raichu")

        self.assertEqual(
            {field.name: field.value for field in sent["embed"].fields},
            {"Shiny hunt": "None", "Collection": "None"},
        )

    async def test_user_search_lists_shiny_hunt_and_collection(self):
        sent = await self.search("<@101>")
        embed = sent["embed"]

        self.assertEqual(embed.title, "Alice's Tracking")
        self.assertEqual(
            {field.name: field.value for field in embed.fields},
            {
                "Shiny hunt": "• Alolan Meowth",
                "Collection": "• Eevee\n• Pikachu",
            },
        )
        self.assertNotIn("Raichu", embed.fields[1].value)

    async def test_user_search_accepts_display_name(self):
        sent = await self.search("Bob")

        self.assertEqual(sent["embed"].title, "Bob's Tracking")
        self.assertIn("Alolan Meowth", sent["embed"].fields[1].value)

    async def test_latest_cleared_list_does_not_restore_older_entries(self):
        self.channel_messages.insert(
            0,
            SimpleNamespace(author=self.alice, content="Collection: none"),
        )

        sent = await self.search("Alice")

        self.assertEqual(sent["embed"].fields[1].value, "None")

    async def test_unknown_search_explains_valid_query_types(self):
        await self.search("not-a-pokemon")

        self.assertIn(
            "Pokémon or server member",
            self.ctx.send.await_args.args[0],
        )


if __name__ == "__main__":
    unittest.main()
