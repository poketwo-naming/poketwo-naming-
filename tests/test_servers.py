import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from bot import PokéTwoNamingBot


class ServerListTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cog = PokéTwoNamingBot.__new__(PokéTwoNamingBot)
        self.cog.has_restricted_permission = Mock(return_value=True)
        self.owner = SimpleNamespace(
            id=101,
            name="Jade",
            display_name="Jade",
        )
        self.guild = SimpleNamespace(
            id=123,
            name="Vivillon Server",
            member_count=246,
            owner=self.owner,
            owner_id=101,
        )
        self.cog.bot = SimpleNamespace(guilds=[self.guild])
        self.ctx = SimpleNamespace(
            send=AsyncMock(),
            author=SimpleNamespace(id=999),
        )

    async def test_servers_embed_shows_member_count_and_owner(self):
        await PokéTwoNamingBot.servers.callback(self.cog, self.ctx)

        sent = self.ctx.send.await_args.kwargs
        embed = sent["embed"]
        self.assertEqual(embed.title, "Bot Servers (1)")
        self.assertIn("**Vivillon Server** (246 members)", embed.description)
        self.assertIn("Owner: Jade (<@101>)", embed.description)
        self.assertEqual(embed.footer.text, "Total: 1 server(s)")


if __name__ == "__main__":
    unittest.main()
