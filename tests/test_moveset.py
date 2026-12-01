import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch, MagicMock
import aiohttp
import discord

from bot import PokéTwoNamingBot


class MovesetCommandTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cog = PokéTwoNamingBot.__new__(PokéTwoNamingBot)
        self.cog.bot_state = {}
        self.cog.class_names = {
            "pikachu": "Pikachu",
            "eevee": "Eevee",
            "bulbasaur": "Bulbasaur",
        }
        self.cog.pokemon_aliases = {}
        self.cog.pokemon_species = {
            "Pikachu": 25,
            "Eevee": 133,
            "Bulbasaur": 1,
            "MissingNo": "MissingNo",
        }
        self.cog.http_session = AsyncMock(spec=aiohttp.ClientSession)
        self.cog.save_bot_state = Mock()
        self.ctx = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            author=SimpleNamespace(id=456),
            send=AsyncMock(),
        )

    async def test_moveset_unknown_pokemon(self):
        await PokéTwoNamingBot.moveset.callback(
            self.cog, self.ctx, pokemon_input="NotAPokemon"
        )
        self.ctx.send.assert_awaited_once()
        sent = self.ctx.send.await_args.args[0]
        self.assertIn("Unknown Pokémon", sent)

    async def test_moveset_no_input(self):
        await PokéTwoNamingBot.moveset.callback(
            self.cog, self.ctx, pokemon_input=""
        )
        self.ctx.send.assert_awaited_once()
        sent = self.ctx.send.await_args.args[0]
        self.assertIn("Usage", sent)

    async def test_moveset_missing_no(self):
        await PokéTwoNamingBot.moveset.callback(
            self.cog, self.ctx, pokemon_input="MissingNo"
        )
        self.ctx.send.assert_awaited_once()
        sent = self.ctx.send.await_args.args[0]
        self.assertIn("Unknown Pokémon", sent)

    async def test_moveset_no_http_session(self):
        self.cog.http_session = None
        await PokéTwoNamingBot.moveset.callback(
            self.cog, self.ctx, pokemon_input="Pikachu"
        )
        self.ctx.send.assert_awaited_once()
        sent = self.ctx.send.await_args.args[0]
        self.assertIn("No moves found", sent)

    async def test_moveset_fetches_and_displays_moves(self):
        mock_response = {
            "moves": [
                {
                    "move": {"name": "thunder", "url": "https://pokeapi.co/api/v2/move/24/"},
                    "version_group_details": [
                        {
                            "level_learned_at": 13,
                            "version_group": {"name": "sword-shield"},
                            "move_learn_method": {"name": "level-up"},
                        }
                    ],
                },
                {
                    "move": {"name": "quick-attack", "url": "https://pokeapi.co/api/v2/move/98/"},
                    "version_group_details": [
                        {
                            "level_learned_at": 1,
                            "version_group": {"name": "sword-shield"},
                            "move_learn_method": {"name": "level-up"},
                        }
                    ],
                },
            ]
        }

        response = AsyncMock()
        response.status = 200
        response.json = AsyncMock(return_value=mock_response)

        # Create a proper context manager mock
        mock_ctx = MagicMock()
        mock_ctx.__aenter__ = AsyncMock(return_value=response)
        mock_ctx.__aexit__ = AsyncMock(return_value=None)

        self.cog.http_session.get = MagicMock(return_value=mock_ctx)

        await PokéTwoNamingBot.moveset.callback(
            self.cog, self.ctx, pokemon_input="Pikachu"
        )

        self.ctx.send.assert_awaited_once()
        sent_kwargs = self.ctx.send.await_args.kwargs
        self.assertIn("embed", sent_kwargs)
        embed = sent_kwargs["embed"]
        self.assertIn("Pikachu", embed.title)
        self.assertIn("Moveset", embed.title)

    async def test_type_to_emoji_returns_correct_symbols(self):
        self.assertEqual(PokéTwoNamingBot._type_to_emoji("fire"), "🔥")
        self.assertEqual(PokéTwoNamingBot._type_to_emoji("water"), "💧")
        self.assertEqual(PokéTwoNamingBot._type_to_emoji("electric"), "⚡")
        self.assertEqual(PokéTwoNamingBot._type_to_emoji("unknown"), "⚪")

    async def test_build_moveset_embeds_organizes_by_level(self):
        moveset_data = [
            {
                "level": "Level 1",
                "moves": {"quick-attack": "⚪", "tail-whip": "⚪"},
            },
            {
                "level": "Level 13",
                "moves": {"thunder": "⚡"},
            },
        ]

        embeds = self.cog._build_moveset_embeds("Pikachu", moveset_data)

        self.assertEqual(len(embeds), 2)
        self.assertIn("Pikachu", embeds[0].title)
        self.assertIn("Level 1", embeds[0].description)
        self.assertIn("Thunder", embeds[1].description)


if __name__ == "__main__":
    unittest.main()
