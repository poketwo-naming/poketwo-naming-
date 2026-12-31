import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from bot import PokéTwoNamingBot, ReserveListView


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
        self.assertEqual(embed.footer.text, "Page 1/1 | Total: 1 server(s)")
        self.assertIsNone(sent.get("view"))

    async def test_servers_paginates_six_per_page(self):
        guilds = []
        for index in range(7):
            guilds.append(
                SimpleNamespace(
                    id=index + 100,
                    name=f"Server {index + 1}",
                    member_count=index + 10,
                    owner=SimpleNamespace(
                        id=index + 200,
                        name=f"Owner {index + 1}",
                        display_name=f"Owner {index + 1}",
                    ),
                    owner_id=index + 200,
                )
            )
        self.cog.bot.guilds = guilds

        await PokéTwoNamingBot.servers.callback(self.cog, self.ctx)

        sent = self.ctx.send.await_args.kwargs
        embed = sent["embed"]
        view = sent["view"]
        self.assertEqual(embed.footer.text, "Page 1/2 | Total: 7 server(s)")
        self.assertIn("Server 6", embed.description)
        self.assertNotIn("Server 7", embed.description)
        self.assertIsInstance(view, ReserveListView)


if __name__ == "__main__":
    unittest.main()
