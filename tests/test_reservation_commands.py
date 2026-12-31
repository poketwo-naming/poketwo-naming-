import asyncio
import json
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Protocol, cast
from unittest.mock import AsyncMock, Mock, patch

import discord
from discord.ext import commands

from bot import (
    GrabConfirmView,
    GrabEmojiModal,
    GrabReservesView,
    PokéTwoNamingBot,
    ReadyupView,
    SpecialReserveClaimView,
    ReleaseSpecialReserveView,
    sync_special_slot_role,
)


class CollectionCallback(Protocol):
    async def __call__(
        self, cog: PokéTwoNamingBot, ctx: commands.Context, *, pokemon_input: str
    ) -> None: ...


class ReadyupClearCallback(Protocol):
    async def __call__(
        self,
        cog: PokéTwoNamingBot,
        ctx: commands.Context,
    ) -> None: ...


class ReadyupCallback(Protocol):
    async def __call__(
        self,
        cog: PokéTwoNamingBot,
        ctx: commands.Context,
    ) -> None: ...


def button_named(view: discord.ui.View, label: str) -> discord.ui.Button:
    return next(
        child
        for child in view.children
        if isinstance(child, discord.ui.Button) and child.label == label
    )


class ReservationCommandTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.cog = PokéTwoNamingBot.__new__(PokéTwoNamingBot)
        self.cog.bot_state = {
            "categories": {"123": {"featured": ["Pikachu", "Eevee"]}},
            "collections": {},
            "reserves": {
                "123": {
                    "Pikachu": ["456", "789"],
                    "Eevee": "456",
                }
            },
        }
        self.cog.class_names = {"pikachu": "Pikachu"}
        self.cog.special_reserve_locks = {}
        self.cog.pokemon_aliases = {}
        self.cog.has_restricted_permission = lambda ctx: True
        self.cog.save_bot_state = lambda: None
        self.ctx = SimpleNamespace(
            guild=SimpleNamespace(
                id=123,
                get_member=lambda user_id: None,
            ),
            send=AsyncMock(),
        )

    async def add_to_collection(self, pokemon_input: str):
        callback = cast(CollectionCallback, PokéTwoNamingBot.add_collection.callback)
        await callback(
            self.cog, cast(commands.Context, self.ctx), pokemon_input=pokemon_input
        )

    async def remove_from_collection(self, pokemon_input: str):
        callback = cast(
            CollectionCallback,
            PokéTwoNamingBot.remove_collection.callback,
        )
        await callback(
            self.cog, cast(commands.Context, self.ctx), pokemon_input=pokemon_input
        )

    async def search_collection(self, pokemon_input: str):
        callback = cast(
            CollectionCallback,
            PokéTwoNamingBot.search_collection.callback,
        )
        await callback(
            self.cog, cast(commands.Context, self.ctx), pokemon_input=pokemon_input
        )

    async def test_remove_category_removes_all_category_reservations(self):
        await self.cog.remove_reserve(self.ctx, entry="featured")

        self.assertNotIn("Pikachu", self.cog.bot_state["reserves"]["123"])
        self.assertNotIn("Eevee", self.cog.bot_state["reserves"]["123"])
        self.ctx.send.assert_awaited_once()

    async def test_remove_multiple_categories_in_one_command(self):
        self.cog.bot_state["categories"]["123"]["paradox"] = ["Raikou", "Entei"]
        self.cog.bot_state["reserves"]["123"].update(
            {"Raikou": ["456"], "Entei": "456"}
        )

        await self.cog.remove_reserve(
            self.ctx,
            entry="featured, paradox",
        )

        self.assertEqual(self.cog.bot_state["reserves"]["123"], {})
        message = self.ctx.send.await_args.args[0]
        self.assertIn("Pikachu", message)
        self.assertIn("Raikou", message)
        self.assertNotIn("Unknown Pokémon", message)

    async def test_add_multiple_categories_in_one_command(self):
        member = SimpleNamespace(id=789, mention="<@789>")
        self.ctx.author = SimpleNamespace(id=456)
        self.ctx.guild.get_member = (
            lambda user_id: member if user_id == member.id else None
        )
        self.cog.bot_state["categories"]["123"]["rare"] = ["Raikou", "Pikachu"]
        self.cog.bot_state["reserves"]["123"] = {}

        await self.cog.add_reserve(
            self.ctx,
            entry="featured, rare <@789>",
        )

        self.assertEqual(
            self.cog.bot_state["reserves"]["123"],
            {
                "Pikachu": ["789"],
                "Eevee": ["789"],
                "Raikou": ["789"],
            },
        )
        message = self.ctx.send.await_args.args[0]
        self.assertIn("featured, rare", message)
        self.assertNotIn("Unknown Pokémon", message)

    async def test_search_shows_every_reserving_member(self):
        await self.cog.search_reserve(self.ctx, "Pikachu")

        self.ctx.send.assert_awaited_once()
        embed = self.ctx.send.await_args.kwargs["embed"]
        self.assertIsInstance(embed, discord.Embed)
        self.assertEqual(embed.title, "Pikachu Reservations")
        self.assertEqual(embed.description, "• <@456>\n• <@789>")
        self.assertEqual(embed.footer.text, "2 reserving members")

    async def test_search_shows_unreserved_result_in_an_embed(self):
        self.cog.bot_state["reserves"]["123"].pop("Pikachu")

        await self.cog.search_reserve(self.ctx, "Pikachu")

        self.ctx.send.assert_awaited_once()
        embed = self.ctx.send.await_args.kwargs["embed"]
        self.assertIsInstance(embed, discord.Embed)
        self.assertEqual(embed.title, "Pikachu Reservations")
        self.assertEqual(
            embed.description,
            "No members have reserved this Pokémon.",
        )

    async def test_category_search_shows_reservations_then_unreserved(self):
        self.cog.bot_state["categories"]["123"]["featured"].append("Meowth")
        self.cog.bot_state["reserves"]["123"].pop("Eevee")
        self.ctx.message = SimpleNamespace(content="v!r search FeAtUrEd")

        await self.cog.dispatch_reservations(self.ctx)

        embed = self.ctx.send.await_args.kwargs["embed"]
        self.assertEqual(embed.title, "featured Category Reservations")
        self.assertEqual(
            embed.description,
            "**Reserved**\n"
            "• **Pikachu** — <@456>\n"
            "• **Pikachu** — <@789>\n\n"
            "**Not reserved**\n"
            "• **Eevee**\n"
            "• **Meowth**",
        )

    async def test_category_search_handles_all_reserved_and_all_unreserved(self):
        await self.cog.search_reserve(self.ctx, "featured")
        embed = self.ctx.send.await_args.kwargs["embed"]
        self.assertIn("• **Eevee** — <@456>", embed.description)
        self.assertIn("All Pokémon in this category are reserved.", embed.description)

        self.cog.bot_state["reserves"]["123"] = {}
        await self.cog.search_reserve(self.ctx, "featured")
        embed = self.ctx.send.await_args.kwargs["embed"]
        self.assertIn("No Pokémon are reserved.", embed.description)
        self.assertIn("• **Pikachu**\n• **Eevee**", embed.description)

    async def test_category_search_paginates_without_losing_entries(self):
        pokemon = [f"Pokémon {index}" for index in range(45)]
        self.cog.bot_state["categories"]["123"]["featured"] = pokemon
        self.cog.bot_state["reserves"]["123"] = {
            name: ["456", "789"] for name in pokemon[:15]
        }
        self.ctx.author = SimpleNamespace(id=456)

        await self.cog.search_reserve(self.ctx, "featured")

        view = self.ctx.send.await_args.kwargs["view"]
        self.assertGreater(len(view.pages), 1)
        description = "\n".join(page.description for page in view.pages)
        self.assertLess(description.index("**Not reserved**"), description.index("• **Pokémon 15**"))
        for name in pokemon[:15]:
            self.assertIn(f"• **{name}** — <@456>", description)
            self.assertIn(f"• **{name}** — <@789>", description)
        for name in pokemon[15:]:
            self.assertIn(f"• **{name}**", description)
        self.assertTrue(all(len(page.description) <= 4096 for page in view.pages))
        interaction = SimpleNamespace(response=SimpleNamespace(edit_message=AsyncMock()))
        await view.next_button.callback(interaction)
        self.assertIs(interaction.response.edit_message.await_args.kwargs["embed"], view.pages[1])

    async def test_category_search_handles_empty_category(self):
        self.cog.bot_state["categories"]["123"]["empty"] = []

        await self.cog.search_reserve(self.ctx, "empty")

        self.ctx.send.assert_awaited_once_with("❌ Category **empty** is empty.")

    async def test_grab_readyup_button_adds_each_user_once(self):
        self.cog.readyup_views = {}
        view = GrabReservesView(
            self.cog,
            101,
            456,
            [
                ("456", "Pikachu", False, False, ""),
                ("456", "Eevee", False, False, ""),
                ("789", "Meowth", False, False, ""),
            ],
        )
        interaction = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            response=SimpleNamespace(send_message=AsyncMock()),
        )
        button = button_named(view, "Readyup")

        await button.callback(cast(discord.Interaction, interaction))

        self.assertEqual(
            self.cog.bot_state["readyup_queues"]["123"],
            ["456", "789"],
        )
        interaction.response.send_message.assert_awaited_once_with(
            "Added **2** user(s) to the ready-up queue.",
            ephemeral=True,
        )

    async def test_readyup_button_rejects_users_not_in_the_queue(self):
        self.cog.readyup_views = {}
        view = ReadyupView(self.cog, 123, 101, ["456", "789"])
        self.cog.readyup_views["123"] = view
        interaction = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            user=SimpleNamespace(id=111),
            response=SimpleNamespace(send_message=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()),
        )
        button = button_named(view, "Ready")

        await button.callback(cast(discord.Interaction, interaction))

        self.assertEqual(view.ready_user_ids, set())
        interaction.response.send_message.assert_awaited_once_with(
            "You are not in this ready-up queue.",
            ephemeral=True,
        )

    async def test_grab_adds_new_users_to_an_active_readyup(self):
        self.cog.readyup_views = {}
        self.cog.bot_state["readyup_queues"] = {"123": ["456"]}
        self.cog.save_bot_state = lambda: None
        readyup_view = ReadyupView(self.cog, 123, 101, ["456"])
        readyup_view.ready_user_ids.add("456")
        readyup_message = SimpleNamespace(edit=AsyncMock())
        readyup_view.message = cast(discord.Message, readyup_message)
        self.cog.readyup_views["123"] = readyup_view
        grab_view = GrabReservesView(
            self.cog,
            101,
            456,
            [("789", "Pikachu", False, False, "")],
        )
        interaction = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            response=SimpleNamespace(send_message=AsyncMock()),
        )
        button = button_named(grab_view, "Readyup")

        await button.callback(cast(discord.Interaction, interaction))

        self.assertEqual(readyup_view.user_ids, ["456", "789"])
        self.assertEqual(readyup_view.ready_user_ids, {"456"})
        self.assertIn(
            "<@789>",
            readyup_message.edit.await_args.kwargs["embed"].fields[0].value,
        )

    async def test_readyup_marks_members_and_notifies_runner_once(self):
        self.cog.readyup_views = {}
        view = ReadyupView(self.cog, 123, 101, ["456", "789"])
        self.cog.readyup_views["123"] = view
        button = button_named(view, "Ready")

        first_interaction = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            user=SimpleNamespace(id=456),
            response=SimpleNamespace(edit_message=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()),
        )
        await button.callback(cast(discord.Interaction, first_interaction))
        first_interaction.response.edit_message.assert_awaited_once()
        first_embed = first_interaction.response.edit_message.await_args.kwargs[
            "embed"
        ]
        self.assertIn("<@456>", first_embed.fields[1].value)
        first_interaction.followup.send.assert_not_awaited()

        second_interaction = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            user=SimpleNamespace(id=789),
            response=SimpleNamespace(edit_message=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()),
        )
        await button.callback(cast(discord.Interaction, second_interaction))

        embed = second_interaction.response.edit_message.await_args.kwargs["embed"]
        self.assertEqual(embed.title, "All Ready")
        self.assertEqual(embed.description, "All users are ready!")
        self.assertEqual(view.ready_user_ids, {"456", "789"})
        second_interaction.followup.send.assert_awaited_once()
        self.assertEqual(
            second_interaction.followup.send.await_args.args[0],
            "<@101> everyone is ready its time to start the org.",
        )

    async def test_readyup_clear_removes_queue_and_ends_active_message(self):
        self.cog.readyup_views = {}
        self.cog.bot_state["readyup_queues"] = {"123": ["456", "789"]}
        self.cog.save_bot_state = lambda: None
        view = ReadyupView(self.cog, 123, 101, ["456", "789"])
        readyup_message = SimpleNamespace(edit=AsyncMock())
        view.message = cast(discord.Message, readyup_message)
        self.cog.readyup_views["123"] = view
        ctx = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            send=AsyncMock(),
        )

        callback = cast(
            ReadyupClearCallback,
            PokéTwoNamingBot.clear_readyup.callback,
        )
        await callback(self.cog, cast(commands.Context, ctx))

        self.assertNotIn("123", self.cog.bot_state["readyup_queues"])
        self.assertTrue(view.ended)
        readyup_message.edit.assert_awaited_once_with(
            content="Ready-up queue cleared.",
            embed=None,
            view=None,
        )
        ctx.send.assert_awaited_once_with(
            "✅ Cleared **2** user(s) from the ready-up queue."
        )

    async def test_readyup_command_requires_restricted_permission(self):
        self.cog.has_restricted_permission = lambda ctx: False
        self.cog.readyup_views = {}
        self.cog.bot_state["readyup_queues"] = {"123": ["456"]}
        callback = cast(ReadyupCallback, PokéTwoNamingBot.readyup.callback)

        await callback(self.cog, cast(commands.Context, self.ctx))

        self.ctx.send.assert_awaited_once_with(
            "❌ You do not have permission to use ready-up."
        )
        self.assertEqual(self.cog.readyup_views, {})

    async def test_readyup_command_pings_all_queued_users(self):
        self.cog.readyup_views = {}
        self.cog.bot_state["readyup_queues"] = {"123": ["456", "789"]}
        self.ctx.author = SimpleNamespace(id=101)
        callback = cast(ReadyupCallback, PokéTwoNamingBot.readyup.callback)

        await callback(self.cog, cast(commands.Context, self.ctx))

        self.ctx.send.assert_awaited_once()
        kwargs = self.ctx.send.await_args.kwargs
        self.assertEqual(kwargs["content"], "<@456> <@789>")
        self.assertIsInstance(kwargs["embed"], discord.Embed)
        self.assertTrue(kwargs["allowed_mentions"].users)
        self.assertFalse(kwargs["allowed_mentions"].roles)
        self.assertFalse(kwargs["allowed_mentions"].everyone)

    async def test_readyup_command_chunks_large_ping_lists(self):
        user_ids = [str(100000000000000000 + index) for index in range(100)]
        self.cog.readyup_views = {}
        self.cog.bot_state["readyup_queues"] = {"123": user_ids}
        self.ctx.author = SimpleNamespace(id=101)
        callback = cast(ReadyupCallback, PokéTwoNamingBot.readyup.callback)

        await callback(self.cog, cast(commands.Context, self.ctx))

        self.assertEqual(self.ctx.send.await_count, 3)
        mention_messages = self.ctx.send.await_args_list[:2]
        self.assertTrue(
            all(len(call.kwargs["content"]) <= 1900 for call in mention_messages)
        )
        mentioned_ids = [
            user_id
            for call in mention_messages
            for user_id in re.findall(r"<@(\d+)>", call.kwargs["content"])
        ]
        self.assertEqual(mentioned_ids, user_ids)
        self.assertIn("embed", self.ctx.send.await_args_list[2].kwargs)

    async def test_readyup_clear_requires_restricted_permission(self):
        self.cog.has_restricted_permission = lambda ctx: False
        self.cog.bot_state["readyup_queues"] = {"123": ["456"]}
        self.cog.readyup_views = {}
        view = ReadyupView(self.cog, 123, 101, ["456"])
        self.cog.readyup_views["123"] = view
        callback = cast(
            ReadyupClearCallback,
            PokéTwoNamingBot.clear_readyup.callback,
        )

        await callback(self.cog, cast(commands.Context, self.ctx))

        self.ctx.send.assert_awaited_once_with(
            "❌ You do not have permission to clear ready-up."
        )
        self.assertEqual(self.cog.bot_state["readyup_queues"]["123"], ["456"])
        self.assertFalse(view.ended)
        self.assertIs(self.cog.readyup_views["123"], view)

    def configure_toxtricity_forms(self):
        self.cog.class_names = {
            "amped toxtricity": "Amped Toxtricity",
            "low key toxtricity": "Low Key Toxtricity",
        }
        self.cog.pokemon_species = {
            "Amped Toxtricity": 849,
            "Low Key Toxtricity": 849,
        }
        self.cog.pokemon_aliases = self.cog.load_pokemon_aliases()

    async def test_add_all_toxtricity_reserves_both_forms(self):
        self.configure_toxtricity_forms()
        member = SimpleNamespace(id=789, mention="<@789>")
        self.ctx.guild.get_member = lambda user_id: member if user_id == 789 else None

        await self.cog.add_reserve(self.ctx, entry="all toxtricity <@789>")

        self.assertEqual(
            self.cog.bot_state["reserves"]["123"],
            {
                "Pikachu": ["456", "789"],
                "Eevee": "456",
                "Amped Toxtricity": ["789"],
                "Low Key Toxtricity": ["789"],
            },
        )

    async def test_search_all_toxtricity_shows_both_forms(self):
        self.configure_toxtricity_forms()
        self.cog.bot_state["reserves"]["123"].update(
            {
                "Amped Toxtricity": ["456"],
                "Low Key Toxtricity": ["789"],
            }
        )

        await self.cog.search_reserve(self.ctx, "all toxtricity")

        embed = self.ctx.send.await_args.kwargs["embed"]
        self.assertEqual(embed.title, "All Toxtricity Reservations")
        self.assertIn("**Amped Toxtricity** — <@456>", embed.description)
        self.assertIn("**Low Key Toxtricity** — <@789>", embed.description)

    async def test_exchange_all_toxtricity_expands_both_forms(self):
        self.configure_toxtricity_forms()
        source = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            content="<@456> - all toxtricity",
            embeds=[],
            message_snapshots=[],
        )
        self.cog.referenced_grab_message = AsyncMock(return_value=source)
        ctx = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            author=SimpleNamespace(id=101),
            send=AsyncMock(),
        )

        await self.cog.exchange_reserves(ctx, "<@789>")

        view = ctx.send.await_args.kwargs["view"]
        self.assertEqual(
            view.entries,
            [
                ("456", "Amped Toxtricity"),
                ("456", "Low Key Toxtricity"),
            ],
        )

    async def test_collection_add_accepts_woguru_for_braviary(self):
        self.cog.class_names["braviary"] = "Braviary"
        self.cog.pokemon_aliases = self.cog.load_pokemon_aliases()
        self.cog.bot_state["collections"] = {}
        self.ctx.author = SimpleNamespace(id=456)

        for name in ("woguru", "Wōguru"):
            await self.add_to_collection(name)

        self.assertEqual(
            self.cog.bot_state["collections"]["123"]["456"], ["Braviary"]
        )
        self.assertNotIn("Unknown Pokémon", self.ctx.send.await_args.args[0])

    async def test_collection_add_expands_server_category_without_duplicates(self):
        self.cog.bot_state["categories"]["123"]["rare"] = ["Pikachu", "Eevee"]
        self.cog.bot_state["collections"]["123"] = {"456": ["Pikachu"]}
        self.ctx.author = SimpleNamespace(id=456)

        await self.add_to_collection("RARE")

        self.assertEqual(
            self.cog.bot_state["collections"]["123"]["456"],
            ["Pikachu", "Eevee"],
        )

    async def test_collection_remove_expands_server_category(self):
        self.cog.bot_state["categories"]["123"]["rare"] = ["Pikachu", "Eevee"]
        self.cog.bot_state["collections"]["123"] = {
            "456": ["Pikachu", "Eevee", "Charmander"]
        }
        self.ctx.author = SimpleNamespace(id=456)

        await self.remove_from_collection("RARE")

        self.assertEqual(
            self.cog.bot_state["collections"]["123"]["456"],
            ["Charmander"],
        )
        self.assertIn("Pikachu, Eevee", self.ctx.send.await_args.args[0])

    async def test_collection_search_finds_pokemon_for_calling_member(self):
        self.cog.bot_state["collections"]["123"] = {
            "456": ["Pikachu"],
            "789": ["Eevee"],
        }
        self.ctx.author = SimpleNamespace(id=456)

        await self.search_collection("Pikachu")

        embed = self.ctx.send.await_args.kwargs["embed"]
        self.assertEqual(embed.title, "Pikachu Collection Search")
        self.assertEqual(
            embed.description,
            "✅ **Pikachu** is in your collection.",
        )

    async def test_collection_search_does_not_find_other_members_pokemon(self):
        self.cog.bot_state["collections"]["123"] = {"789": ["Pikachu"]}
        self.ctx.author = SimpleNamespace(id=456)

        await self.search_collection("Pikachu")

        embed = self.ctx.send.await_args.kwargs["embed"]
        self.assertEqual(
            embed.description,
            "❌ **Pikachu** is not in your collection.",
        )

    async def test_collection_search_resolves_alias(self):
        self.cog.class_names["braviary"] = "Braviary"
        self.cog.pokemon_aliases = self.cog.load_pokemon_aliases()
        self.cog.bot_state["collections"]["123"] = {"456": ["Braviary"]}
        self.ctx.author = SimpleNamespace(id=456)

        await self.search_collection("Woguru")

        embed = self.ctx.send.await_args.kwargs["embed"]
        self.assertEqual(embed.title, "Braviary Collection Search")
        self.assertIn("is in your collection", embed.description)

    async def test_nidoran_gender_and_all_in_collections_and_reserves(self):
        with Path("pokemon_species.json").open(encoding="utf-8") as source:
            species = json.load(source)
        self.cog.class_names = {name.casefold(): name for name in species}
        self.cog.pokemon_species = species
        self.cog.pokemon_aliases = self.cog.load_pokemon_aliases()
        self.ctx.author = SimpleNamespace(id=456)
        member = SimpleNamespace(id=789, mention="<@789>")
        self.ctx.guild.get_member = lambda user_id: member if user_id == 789 else None

        for entered, expected in (
            ("nidoran male", ["Nidoran♂"]),
            ("NIDORAN FEMALE", ["Nidoran"]),
            ("Nidoran", ["Nidoran"]),
            ("Nidoran♂", ["Nidoran♂"]),
            ("all nidoran", ["Nidoran", "Nidoran♂"]),
        ):
            with self.subTest(entered=entered):
                self.cog.bot_state["collections"] = {}
                self.cog.bot_state["reserves"]["123"] = {}
                await self.add_to_collection(entered)
                await self.cog.add_reserve(self.ctx, entry=f"{entered} <@789>")

                self.assertEqual(
                    self.cog.bot_state["collections"]["123"]["456"], expected
                )
                self.assertEqual(
                    self.cog.bot_state["reserves"]["123"],
                    {name: ["789"] for name in expected},
                )
                for name in ("Nidoran", "Nidoran♂"):
                    self.assertEqual(
                        self.cog.collection_owners_for_spawn(123, name),
                        ["456"] if name in expected else [],
                    )
                    self.assertEqual(
                        self.cog.reserve_user_ids(123, name),
                        ["789"] if name in expected else [],
                    )

    async def test_special_reserve_claim_view_has_twenty_categories(self):
        view = SpecialReserveClaimView(self.cog, 123)
        embed = view.build_embed()
        self.assertEqual(len(view.children), 20)
        self.assertEqual(
            embed.description,
            "\n".join(
                f"<a:butterfliesred:1578010622140883058> @user **{start}-{start + 4}**\nno pokemon"
                for start in range(1, 101, 5)
            ),
        )

    async def test_special_slot_role_is_added_and_removed_with_claims(self):
        role = SimpleNamespace(id=1533118759911428196)
        member = SimpleNamespace(
            id=456,
            roles=[],
            add_roles=AsyncMock(),
            remove_roles=AsyncMock(),
        )
        guild = SimpleNamespace(
            id=123,
            get_member=lambda user_id: member if user_id == 456 else None,
            get_role=lambda role_id: role if role_id == 1533118759911428196 else None,
        )
        self.cog.bot_state["special_reserve_claims"] = {"123": {"1-5": "456"}}

        await sync_special_slot_role(self.cog, guild, 456)
        member.add_roles.assert_awaited_once()

        member.roles = [role]
        self.cog.bot_state["special_reserve_claims"]["123"] = {}
        await sync_special_slot_role(self.cog, guild, 456)
        member.remove_roles.assert_awaited_once()

    async def test_special_board_shows_claimants_and_pokemon(self):
        self.cog.bot_state["special_reserve_claims"] = {
            "123": {"1-5": "456", "6-10": "789", "11-15": "999"}
        }
        self.cog.bot_state["special_reserve_reserves"] = {
            "123": {
                "1-5": {"456": ["Pikachu", {"label": "all Meowth", "names": ["Meowth"]}]},
                "6-10": {"789": ["Eevee"]},
            }
        }
        embed = SpecialReserveClaimView(self.cog, 123).build_embed()
        self.assertEqual(
            embed.description,
            "\n".join([
                "<a:butterfliesgreen:1578011016963297330> <@456> **1-5**\nPikachu, all Meowth",
                "<a:butterfliesgreen:1578011016963297330> <@789> **6-10**\nEevee",
                "<a:butterfliesgreen:1578011016963297330> <@999> **11-15**\nno pokemon",
                *(
                    f"<a:butterfliesred:1578010622140883058> @user **{start}-{start + 4}**\nno pokemon"
                    for start in range(16, 101, 5)
                ),
            ]),
        )

    async def test_ready_refreshes_existing_active_board(self):
        panel = SimpleNamespace(edit=AsyncMock())
        channel = SimpleNamespace(fetch_message=AsyncMock(return_value=panel))
        guild = SimpleNamespace(id=123, get_channel=lambda channel_id: channel)
        self.cog.bot = SimpleNamespace(guilds=[guild], get_guild=lambda guild_id: guild)
        self.cog.sync_global_guild = Mock(return_value=False)
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_claims"] = {"123": {"1-5": "456"}}
        self.cog.bot_state["special_reserve_reserves"] = {
            "123": {"1-5": {"456": ["Pikachu"]}}
        }
        self.cog.bot_state["special_reserve_panels"] = {"123": {"100": "777"}}

        await self.cog.on_ready()

        description = panel.edit.await_args.kwargs["embed"].description
        self.assertTrue(description.startswith(
            "<a:butterfliesgreen:1578011016963297330> <@456> **1-5**\nPikachu\n"
        ))
        self.assertIn(
            "<a:butterfliesred:1578010622140883058> @user **6-10**\nno pokemon",
            description,
        )
        self.assertIn(
            "<a:butterfliesred:1578010622140883058> @user **96-100**\nno pokemon",
            description,
        )
        self.assertEqual(len(panel.edit.await_args.kwargs["view"].children), 20)

    async def test_special_list_does_not_change_regular_reserves_and_refreshes_board(self):
        panel = SimpleNamespace(edit=AsyncMock())
        channel = SimpleNamespace(fetch_message=AsyncMock(return_value=panel))
        guild = SimpleNamespace(id=123, get_channel=lambda channel_id: channel)
        self.cog.bot = SimpleNamespace(get_guild=lambda guild_id: guild)
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_claims"] = {"123": {"1-5": "456"}}
        self.cog.bot_state["special_reserve_panels"] = {"123": {"100": "777"}}
        self.cog.class_names = {"pikachu": "Pikachu", "mew": "Mew"}
        self.ctx.author = SimpleNamespace(id=456)
        original_reserves = json.loads(json.dumps(self.cog.bot_state["reserves"]))

        await self.cog.add_special_reserve(self.ctx, entry="Pikachu, Mew")
        self.assertEqual(self.cog.bot_state["reserves"], original_reserves)
        self.assertIn("Pikachu, Mew", panel.edit.await_args.kwargs["embed"].description)
        await self.cog.remove_special_reserve(self.ctx, entry="Pikachu")
        self.assertEqual(self.cog.bot_state["reserves"], original_reserves)
        self.assertIn("Mew", panel.edit.await_args.kwargs["embed"].description)
        self.assertNotIn("Pikachu", panel.edit.await_args.kwargs["embed"].description)

    async def test_start_special_resets_slots_and_uses_current_channel(self):
        old_panel = SimpleNamespace(edit=AsyncMock())
        old_release = SimpleNamespace(edit=AsyncMock())
        channel = SimpleNamespace(
            id=777, mention="<#777>", send=AsyncMock(return_value=SimpleNamespace(id=300)),
            fetch_message=AsyncMock(side_effect=lambda message_id: (
                old_panel if message_id == 100 else old_release
            )),
        )
        self.ctx.channel = channel
        self.ctx.message = SimpleNamespace(channel_mentions=[])
        self.ctx.guild.get_channel = lambda channel_id: channel
        self.cog.bot_state.update({
            "special_reserve_active": {"123": True},
            "special_reserve_claims": {"123": {"1-5": "456"}},
            "special_reserve_reserves": {"123": {"1-5": {"456": ["Pikachu"]}}},
            "special_reserve_panels": {"123": {"100": "777"}},
            "special_reserve_messages": {"123": ["100"]},
            "special_reserve_release_messages": {
                "123": {"200": {"channel_id": "777", "category": "1-5", "user_id": "456"}}
            },
        })

        await PokéTwoNamingBot.startspecial_command(self.cog, self.ctx)

        new_view = channel.send.await_args.kwargs["view"]
        self.assertTrue(all(not button.disabled for button in new_view.children))
        self.assertEqual(
            channel.send.await_args.kwargs["embed"].description,
            "\n".join(
                f"<a:butterfliesred:1578010622140883058> @user **{start}-{start + 4}**\nno pokemon"
                for start in range(1, 101, 5)
            ),
        )
        self.assertEqual(self.cog.bot_state["special_reserve_claims"]["123"], {})
        self.assertEqual(self.cog.bot_state["special_reserve_reserves"]["123"], {})
        self.assertEqual(self.cog.reserve_user_ids(123, "Pikachu"), ["456", "789"])
        self.assertTrue(self.cog.bot_state["special_reserve_active"]["123"])
        self.assertEqual(self.cog.bot_state["special_reserve_messages"]["123"], ["300"])
        self.assertIsNone(old_panel.edit.await_args.kwargs["view"])
        self.assertIn(
            "<@456> **1-5**\nPikachu",
            old_panel.edit.await_args.kwargs["embed"].description,
        )
        self.assertIsNone(old_release.edit.await_args.kwargs["view"])

    async def test_start_special_alias_uses_current_channel(self):
        channel = SimpleNamespace(
            id=777, mention="<#777>", send=AsyncMock(return_value=SimpleNamespace(id=300))
        )
        self.ctx.channel = channel
        self.ctx.message = SimpleNamespace(channel_mentions=[])
        self.ctx.guild.get_channel = lambda channel_id: channel
        await PokéTwoNamingBot.start_special_alias(self.cog, self.ctx, entry="special")
        channel.send.assert_awaited_once()
        self.assertTrue(self.cog.bot_state["special_reserve_active"]["123"])

    async def test_failed_new_panel_does_not_clear_existing_reserves(self):
        channel = SimpleNamespace(
            id=777, mention="<#777>",
            send=AsyncMock(side_effect=discord.Forbidden(
                SimpleNamespace(status=403, reason="Forbidden"), "Forbidden"
            )),
        )
        self.ctx.channel = channel
        self.ctx.message = SimpleNamespace(channel_mentions=[])
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_claims"] = {"123": {"1-5": "456"}}
        self.cog.bot_state["special_reserve_reserves"] = {
            "123": {"1-5": {"456": ["Pikachu"]}}
        }
        await PokéTwoNamingBot.startspecial_command(self.cog, self.ctx)
        self.assertEqual(self.cog.bot_state["special_reserve_claims"]["123"], {"1-5": "456"})
        self.assertEqual(self.cog.reserve_user_ids(123, "Pikachu"), ["456", "789"])
        self.assertTrue(self.cog.bot_state["special_reserve_active"]["123"])

    async def test_failed_reset_save_restores_old_board_and_reserves(self):
        new_message = SimpleNamespace(id=300, delete=AsyncMock())
        channel = SimpleNamespace(
            id=777, mention="<#777>", send=AsyncMock(return_value=new_message)
        )
        self.ctx.channel = channel
        self.ctx.message = SimpleNamespace(channel_mentions=[])
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_claims"] = {"123": {"1-5": "456"}}
        self.cog.bot_state["special_reserve_reserves"] = {
            "123": {"1-5": {"456": ["Pikachu"]}}
        }
        self.cog.save_bot_state = Mock(side_effect=OSError("disk full"))
        await PokéTwoNamingBot.startspecial_command(self.cog, self.ctx)
        self.assertEqual(self.cog.bot_state["special_reserve_claims"]["123"], {"1-5": "456"})
        self.assertEqual(self.cog.reserve_user_ids(123, "Pikachu"), ["456", "789"])
        self.assertTrue(self.cog.bot_state["special_reserve_active"]["123"])
        new_message.delete.assert_awaited_once()

    async def test_special_claims_allow_multiple_slots_with_per_user_cooldown(self):
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_panels"] = {"123": {"100": "777"}}
        destination = Mock(spec=discord.TextChannel)
        destination.id = 777
        destination.send = AsyncMock(side_effect=[
            SimpleNamespace(id=201), SimpleNamespace(id=202), SimpleNamespace(id=203)
        ])
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=456),
            message=SimpleNamespace(id=100),
            guild=SimpleNamespace(get_channel=lambda channel_id: None),
            channel=destination,
            response=SimpleNamespace(edit_message=AsyncMock(), send_message=AsyncMock()),
        )
        view = SpecialReserveClaimView(self.cog, 123)
        with patch("bot.time", return_value=100):
            await view.claim(interaction, "1-5")
        with patch("bot.time", return_value=114):
            await view.claim(interaction, "6-10")
        self.assertNotIn("6-10", self.cog.bot_state["special_reserve_claims"]["123"])
        self.assertIn("1 seconds", interaction.response.send_message.await_args.args[0])
        interaction.user = SimpleNamespace(id=789)
        with patch("bot.time", return_value=114):
            await view.claim(interaction, "11-15")
        interaction.user = SimpleNamespace(id=456)
        with patch("bot.time", return_value=115):
            await view.claim(interaction, "6-10")
        self.assertEqual(
            self.cog.bot_state["special_reserve_claims"]["123"],
            {"1-5": "456", "11-15": "789", "6-10": "456"},
        )

    async def test_claim_from_old_panel_cannot_affect_new_board(self):
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_panels"] = {"123": {"300": "777"}}
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=456),
            message=SimpleNamespace(id=100),
            response=SimpleNamespace(send_message=AsyncMock(), edit_message=AsyncMock()),
        )
        await SpecialReserveClaimView(self.cog, 123).claim(interaction, "1-5")
        self.assertNotIn("1-5", self.cog.bot_state["special_reserve_claims"]["123"])
        self.assertIn("no longer active", interaction.response.send_message.await_args.args[0])

    async def test_claim_without_usable_destination_does_not_claim_slot(self):
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_panels"] = {"123": {"100": "777"}}
        for guild in (None, SimpleNamespace(get_channel=lambda channel_id: None)):
            with self.subTest(guild=guild):
                interaction = SimpleNamespace(
                    user=SimpleNamespace(id=456),
                    message=SimpleNamespace(id=100),
                    guild=guild,
                    channel=None,
                    response=SimpleNamespace(
                        send_message=AsyncMock(), edit_message=AsyncMock()
                    ),
                )
                await SpecialReserveClaimView(self.cog, 123).claim(interaction, "1-5")
                interaction.response.send_message.assert_awaited_once()
                interaction.response.edit_message.assert_not_awaited()
                self.assertNotIn(
                    "1-5", self.cog.bot_state["special_reserve_claims"].get("123", {})
                )

    async def test_claim_uses_current_channel_when_configured_channel_cannot_send(self):
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_panels"] = {"123": {"100": "777"}}
        self.cog.bot_state["guild_settings"] = {
            "123": {"roles_channels": {"special_reserve_channel": 888}}
        }
        destination = Mock(spec=discord.TextChannel)
        destination.id = 777
        destination.send = AsyncMock(return_value=SimpleNamespace(id=201))
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=456),
            message=SimpleNamespace(id=100),
            guild=SimpleNamespace(get_channel=lambda channel_id: Mock(spec=discord.ForumChannel)),
            channel=destination,
            response=SimpleNamespace(send_message=AsyncMock(), edit_message=AsyncMock()),
        )
        await SpecialReserveClaimView(self.cog, 123).claim(interaction, "1-5")
        destination.send.assert_awaited_once()
        self.assertEqual(self.cog.bot_state["special_reserve_claims"]["123"]["1-5"], "456")
        self.assertEqual(
            self.cog.bot_state["special_reserve_release_messages"]["123"]["201"]["channel_id"],
            "777",
        )

    async def test_claim_waiting_for_end_cannot_restore_board_buttons(self):
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_panels"] = {"123": {"100": "777"}}
        panel = SimpleNamespace(edit=AsyncMock())
        channel = SimpleNamespace(fetch_message=AsyncMock(return_value=panel))
        guild = SimpleNamespace(id=123, get_channel=lambda channel_id: channel)
        destination = Mock(spec=discord.TextChannel)
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=456),
            message=SimpleNamespace(id=100),
            guild=guild,
            channel=destination,
            response=SimpleNamespace(send_message=AsyncMock(), edit_message=AsyncMock()),
        )
        lock = self.cog.special_reserve_locks.setdefault(123, asyncio.Lock())
        async with lock:
            claim = asyncio.create_task(SpecialReserveClaimView(self.cog, 123).claim(
                interaction, "1-5"
            ))
            await asyncio.sleep(0)
            await self.cog.close_special_reserve(guild)
        await claim
        interaction.response.edit_message.assert_not_awaited()
        self.assertIn("no longer active", interaction.response.send_message.await_args.args[0])
        self.assertIsNone(panel.edit.await_args.kwargs["view"])

    async def test_multiple_slots_expand_all_forms_and_remove_across_slots(self):
        self.configure_toxtricity_forms()
        self.cog.class_names.update({
            name.casefold(): name for name in ("Pikachu", "Eevee", "Bulbasaur", "Charmander")
        })
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_claims"] = {
            "123": {"1-5": "456", "6-10": "456"}
        }
        self.ctx.author = SimpleNamespace(id=456)
        await self.cog.add_special_reserve(
            self.ctx, entry="Pikachu, Eevee, Bulbasaur, Charmander, all toxtricity"
        )
        first = self.cog.special_reserve_names(123, "1-5", 456)
        second = self.cog.special_reserve_names(123, "6-10", 456)
        self.assertEqual(len(first), 6)
        self.assertEqual(len(second), 0)
        self.assertEqual(
            set(first + second),
            {"Pikachu", "Eevee", "Bulbasaur", "Charmander",
             "Amped Toxtricity", "Low Key Toxtricity"},
        )
        await self.cog.remove_special_reserve(self.ctx, entry="all toxtricity")
        self.assertEqual(len(self.cog.special_reserve_names(123, "1-5", 456)), 4)
        self.assertEqual(self.cog.special_reserve_names(123, "6-10", 456), [])

    async def test_all_forms_count_as_one_and_include_regional_forms(self):
        self.cog.class_names = {
            name.casefold(): name
            for name in ("Meowth", "Alolan Meowth", "Galarian Meowth", "Pikachu", "Eevee", "Mew")
        }
        self.cog.pokemon_species = {
            "Meowth": 52, "Alolan Meowth": 52, "Galarian Meowth": 52
        }
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_claims"] = {"123": {"1-5": "456"}}
        self.ctx.author = SimpleNamespace(id=456)
        await self.cog.add_special_reserve(self.ctx, entry="Pikachu, Eevee, Mew, all Meowth")
        self.assertEqual(
            set(self.cog.special_reserve_names(123, "1-5", 456)),
            {"Pikachu", "Eevee", "Mew", "Meowth", "Alolan Meowth", "Galarian Meowth"},
        )
        self.assertEqual(len(self.cog.bot_state["special_reserve_reserves"]["123"]["1-5"]["456"]), 4)

    async def test_reported_five_choices_count_groups_once_and_reserve_all_forms(self):
        with Path("pokemon_species.json").open(encoding="utf-8") as source:
            self.cog.pokemon_species = json.load(source)
        self.cog.class_names = {
            name.casefold(): name for name in self.cog.pokemon_species
        }
        self.cog.pokemon_aliases = self.cog.load_pokemon_aliases()
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_claims"] = {"123": {"1-5": "456"}}
        self.ctx.author = SimpleNamespace(id=456)
        vivillon = self.cog.resolve_pokemon_family("vivillon")
        eevee = self.cog.resolve_pokemon_family("eevee")

        await self.cog.add_special_reserve(
            self.ctx, entry="all vivillon, all eevee, pikachu, diancie, cosmog"
        )
        entries = self.cog.special_reserve_entries(123, "1-5", 456)
        self.assertEqual(len(entries), 5)
        self.assertGreater(len(vivillon), 1)
        self.assertGreater(len(eevee), 1)
        for name in vivillon + eevee + ["Pikachu", "Diancie", "Cosmog"]:
            self.assertIn(name, self.cog.special_reserve_names(123, "1-5", 456), name)
        self.assertNotIn("456", self.cog.reserve_user_ids(123, "Diancie"))

        self.cog.bot_state = json.loads(json.dumps(self.cog.bot_state))
        await self.cog.show_special_reserve_list(self.ctx)
        self.assertIn("all vivillon, all eevee, Pikachu, Diancie, Cosmog",
                      self.ctx.send.await_args.kwargs["embed"].description)
        await self.cog.add_special_reserve(self.ctx, entry="mew")
        self.assertIn("Max reserves", self.ctx.send.await_args.args[0])

        await self.cog.remove_special_reserve(self.ctx, entry=vivillon[0])
        self.assertIn("v!remove all vivillon", self.ctx.send.await_args.args[0])
        self.assertEqual(len(self.cog.special_reserve_entries(123, "1-5", 456)), 5)
        await self.cog.remove_special_reserve(self.ctx, entry="all vivillon")
        for name in vivillon:
            self.assertNotIn(name, self.cog.special_reserve_names(123, "1-5", 456), name)
        for name in eevee:
            self.assertIn(name, self.cog.special_reserve_names(123, "1-5", 456), name)

    async def test_grouped_reserve_rejects_other_user_and_release_removes_all_forms(self):
        self.cog.class_names = {
            name.casefold(): name for name in ("Meowth", "Alolan Meowth", "Galarian Meowth")
        }
        self.cog.pokemon_species = {
            "Meowth": 52, "Alolan Meowth": 52, "Galarian Meowth": 52
        }
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_claims"] = {
            "123": {"1-5": "456", "6-10": "789"}
        }
        self.cog.bot_state["reserves"]["123"]["Meowth"] = ["456"]
        self.ctx.author = SimpleNamespace(id=456)
        await self.cog.add_special_reserve(self.ctx, entry="all Meowth")
        self.ctx.author.id = 789
        await self.cog.add_special_reserve(self.ctx, entry="Alolan Meowth")
        self.assertIn("already reserved", self.ctx.send.await_args.args[0])
        self.assertEqual(self.cog.special_reserve_entries(123, "6-10", 789), [])

        self.cog.bot_state["special_reserve_release_messages"] = {"123": {"200": {}}}
        self.cog.refresh_special_reserve_panels = AsyncMock()
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=456), message=SimpleNamespace(id=200),
            response=SimpleNamespace(edit_message=AsyncMock(), send_message=AsyncMock()),
        )
        await ReleaseSpecialReserveView(self.cog, 123, "1-5", 456).release(interaction)
        self.cog.refresh_special_reserve_panels.assert_awaited_once_with(123)
        self.assertIn(
            "<a:butterfliesred:1578010622140883058> @user **1-5**\nno pokemon",
            SpecialReserveClaimView(self.cog, 123).build_embed().description,
        )
        self.assertIn("456", self.cog.reserve_user_ids(123, "Meowth"))
        for name in ("Alolan Meowth", "Galarian Meowth"):
            self.assertNotIn("456", self.cog.reserve_user_ids(123, name))

    async def test_end_and_reset_do_not_change_existing_regular_reserves(self):
        self.cog.class_names = {
            name.casefold(): name for name in ("Meowth", "Alolan Meowth")
        }
        self.cog.pokemon_species = {"Meowth": 52, "Alolan Meowth": 52}
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_claims"] = {"123": {"1-5": "456"}}
        self.cog.bot_state["reserves"]["123"]["Meowth"] = ["456"]
        self.ctx.author = SimpleNamespace(id=456)
        await self.cog.add_special_reserve(self.ctx, entry="all Meowth")
        await self.cog.close_special_reserve(self.ctx.guild)
        self.assertIn("456", self.cog.reserve_user_ids(123, "Meowth"))
        self.assertNotIn("456", self.cog.reserve_user_ids(123, "Alolan Meowth"))

        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_claims"] = {"123": {"1-5": "456"}}
        await self.cog.add_special_reserve(self.ctx, entry="all Meowth")
        await self.cog.close_special_reserve(self.ctx.guild)
        self.assertIn("456", self.cog.reserve_user_ids(123, "Meowth"))
        self.assertNotIn("456", self.cog.reserve_user_ids(123, "Alolan Meowth"))

    async def test_grouped_release_save_failure_preserves_group_entry(self):
        self.cog.class_names = {
            name.casefold(): name for name in ("Meowth", "Alolan Meowth")
        }
        self.cog.pokemon_species = {"Meowth": 52, "Alolan Meowth": 52}
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_claims"] = {"123": {"1-5": "456"}}
        self.cog.bot_state["special_reserve_release_messages"] = {"123": {"200": {}}}
        self.ctx.author = SimpleNamespace(id=456)
        await self.cog.add_special_reserve(self.ctx, entry="all Meowth")
        original = self.cog.special_reserve_entries(123, "1-5", 456)
        self.cog.save_bot_state = Mock(side_effect=OSError("disk full"))
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=456), message=SimpleNamespace(id=200),
            response=SimpleNamespace(edit_message=AsyncMock(), send_message=AsyncMock()),
        )
        await ReleaseSpecialReserveView(self.cog, 123, "1-5", 456).release(interaction)
        self.assertEqual(self.cog.special_reserve_entries(123, "1-5", 456), original)
        self.assertEqual(len(original), 1)
        for name in ("Meowth", "Alolan Meowth"):
            self.assertNotIn("456", self.cog.reserve_user_ids(123, name))

    async def test_special_reserve_add_and_remove_limits_to_five(self):
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_claims"] = {"123": {"1-5": "456"}}
        self.cog.bot_state["special_reserve_reserves"] = {"123": {"1-5": {"456": []}}}
        self.cog.class_names = {
            name.casefold(): name
            for name in ("Pikachu", "Eevee", "Bulbasaur", "Charmander", "Squirtle", "Mew")
        }
        self.cog.pokemon_aliases = {}
        self.ctx.author = SimpleNamespace(id=456)
        original_reserves = json.loads(json.dumps(self.cog.bot_state["reserves"]))

        await PokéTwoNamingBot.add_special_reserve(
            self.cog, cast(commands.Context, self.ctx),
            entry="Pikachu, Eevee, Bulbasaur, Charmander, Squirtle",
        )
        self.assertEqual(
            self.cog.special_reserve_names(123, "1-5", 456),
            ["Pikachu", "Eevee", "Bulbasaur", "Charmander", "Squirtle"],
        )
        self.assertEqual(self.cog.bot_state["reserves"], original_reserves)

        await PokéTwoNamingBot.add_special_reserve(
            self.cog, cast(commands.Context, self.ctx),
            entry="Mew",
        )
        response = self.ctx.send.await_args.args[0]
        self.assertIn("Max reserves", response)

        await PokéTwoNamingBot.remove_special_reserve(
            self.cog, cast(commands.Context, self.ctx),
            entry="Pikachu, Mew",
        )
        self.assertEqual(
            self.cog.special_reserve_names(123, "1-5", 456),
            ["Eevee", "Bulbasaur", "Charmander", "Squirtle"],
        )
        self.assertEqual(self.cog.bot_state["reserves"], original_reserves)

    async def test_end_special_reserve_closes_claims_and_reserves(self):
        panel_message = SimpleNamespace(
            edit=AsyncMock(),
        )
        panel_channel = SimpleNamespace(
            fetch_message=AsyncMock(return_value=panel_message),
        )
        release_message = SimpleNamespace(
            edit=AsyncMock(),
        )
        release_channel = SimpleNamespace(
            fetch_message=AsyncMock(return_value=release_message),
        )
        self.ctx.guild.get_channel = lambda channel_id: (
            panel_channel if channel_id == 777 else
            release_channel if channel_id == 888 else None
        )
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_claims"] = {"123": {"1-5": "456"}}
        self.cog.bot_state["special_reserve_reserves"] = {
            "123": {"1-5": {"456": ["Pikachu"]}}
        }
        self.cog.bot_state["reserves"] = {"123": {"Pikachu": ["456"]}}
        self.cog.bot_state["special_reserve_panels"] = {"123": {"100": "777"}}
        self.cog.bot_state["special_reserve_release_messages"] = {
            "123": {"200": {"channel_id": "888", "category": "1-5", "user_id": "456"}}
        }

        await PokéTwoNamingBot.end_special_reserve_command(
            self.cog, cast(commands.Context, self.ctx)
        )

        self.assertFalse(
            self.cog.bot_state["special_reserve_active"]["123"]
        )
        self.assertEqual(
            self.cog.bot_state["special_reserve_claims"]["123"], {}
        )
        self.assertEqual(
            self.cog.bot_state["special_reserve_reserves"]["123"], {}
        )
        self.assertEqual(self.cog.bot_state["reserves"]["123"]["Pikachu"], ["456"])
        panel_message.edit.assert_awaited_once()
        self.assertIsNone(panel_message.edit.await_args.kwargs["view"])
        final_embed = panel_message.edit.await_args.kwargs["embed"]
        self.assertIn("<@456> **1-5**\nPikachu", final_embed.description)
        release_message.edit.assert_awaited_once()
        self.assertIsNone(release_message.edit.await_args.kwargs["view"])

    async def test_special_reserve_cannot_add_already_reserved_pokemon(self):
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_claims"] = {
            "123": {"1-5": "456", "6-10": "789"}
        }
        self.cog.bot_state["special_reserve_reserves"] = {
            "123": {"1-5": {"456": ["Pikachu"]}, "6-10": {"789": []}}
        }
        self.cog.class_names = {"pikachu": "Pikachu"}
        self.cog.pokemon_aliases = {}
        self.ctx.author = SimpleNamespace(id=789)

        await PokéTwoNamingBot.add_special_reserve(
            self.cog, cast(commands.Context, self.ctx),
            entry="Pikachu",
        )
        response = self.ctx.send.await_args.args[0]
        self.assertIn("already reserved", response)

    async def test_special_reserve_list_groups_claimed_categories(self):
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_claims"] = {
            "123": {"1-5": "456", "6-10": "789"}
        }
        self.cog.bot_state["special_reserve_reserves"] = {
            "123": {
                "1-5": {"456": ["Pikachu", "Eevee", "Mew"]},
                "6-10": {"789": ["Charizard", "Blastoise"]},
            }
        }

        await PokéTwoNamingBot.show_special_reserve_list(
            self.cog, cast(commands.Context, self.ctx)
        )

        embed = self.ctx.send.await_args.kwargs["embed"]
        self.assertIn("**1-5** - <@456> - Pikachu, Eevee, Mew", embed.description)
        self.assertIn("**6-10** - <@789> - Charizard, Blastoise", embed.description)

    async def test_member_reserve_list_excludes_list_only_pokemon(self):
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_claims"] = {"123": {"1-5": "456"}}
        self.cog.bot_state["special_reserve_reserves"] = {
            "123": {"1-5": {"456": ["Mew"]}}
        }
        member = SimpleNamespace(id=456, display_name="Test")
        self.ctx.author = member
        self.ctx.guild.get_member = lambda user_id: member if user_id == 456 else None
        await self.cog.show_reserve_list(self.ctx, "<@456>")
        description = self.ctx.send.await_args.kwargs["embed"].description
        self.assertIn("Pikachu", description)
        self.assertNotIn("Mew", description)

    async def test_reserve_list_commands_show_regular_reserves_during_special_org(self):
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_claims"] = {"123": {"1-5": "456"}}
        self.cog.bot_state["special_reserve_reserves"] = {
            "123": {"1-5": {"456": ["Mew"]}}
        }
        self.cog.bot_state["reserves"]["123"]["Charmander"] = ["789"]
        author = SimpleNamespace(id=456, display_name="Author")
        other = SimpleNamespace(id=789, display_name="Other")
        self.ctx.author = author
        self.ctx.guild.get_member = lambda user_id: {456: author, 789: other}.get(user_id)

        for active in (True, False):
            self.cog.bot_state["special_reserve_active"]["123"] = active
            for command, content in (
                (PokéTwoNamingBot.reservations, "v!r list"),
                (PokéTwoNamingBot.reserve_command, "v!reserve list"),
            ):
                with self.subTest(active=active, content=content):
                    self.ctx.message = SimpleNamespace(content=content, mentions=[])
                    await command.callback(self.cog, self.ctx, entry="list")
                    embed = self.ctx.send.await_args.kwargs["embed"]
                    self.assertEqual(embed.title, "Author's Pokémon Reserves")
                    self.assertIn("Pikachu", embed.description)
                    self.assertIn("Eevee", embed.description)
                    self.assertNotIn("Mew", embed.description)
                    self.assertNotIn("Charmander", embed.description)
                    self.assertNotIn("<@789>", embed.description)

        self.cog.bot_state["special_reserve_active"]["123"] = True
        self.ctx.message = SimpleNamespace(content="v!r list <@789>", mentions=[other])
        await PokéTwoNamingBot.reservations.callback(self.cog, self.ctx, entry="list <@789>")
        embed = self.ctx.send.await_args.kwargs["embed"]
        self.assertEqual(embed.title, "Other's Pokémon Reserves")
        self.assertIn("Charmander", embed.description)
        self.assertIn("Pikachu", embed.description)
        self.assertNotIn("Eevee", embed.description)

    async def test_list_command_shows_only_special_org_and_never_regular_reserves(self):
        self.cog.bot_state["special_reserve_active"] = {"123": True}
        self.cog.bot_state["special_reserve_claims"] = {"123": {"1-5": "456"}}
        self.cog.bot_state["special_reserve_reserves"] = {
            "123": {"1-5": {"456": ["Mew"]}}
        }
        await PokéTwoNamingBot.special_list_command.callback(self.cog, self.ctx)
        embed = self.ctx.send.await_args.kwargs["embed"]
        self.assertEqual(embed.title, "Special Reserve Organization")
        self.assertIn("Mew", embed.description)
        self.assertNotIn("Pikachu", embed.description)

        self.cog.bot_state["special_reserve_active"]["123"] = False
        await PokéTwoNamingBot.special_list_command.callback(self.cog, self.ctx)
        self.assertIn("no active special reserve", self.ctx.send.await_args.args[0])

    def test_missingno_prediction_includes_reserve_ping(self):
        self.cog.bot_state["reserves"]["123"]["MissingNo"] = ["456"]
        self.cog.pokemon_types = {"MissingNo": []}
        self.cog.pokemon_best_names = {"MissingNo": "MissingNo"}

        content, embed = self.cog.format_spawn_prediction(
            "MissingNo",
            99.0,
            guild_id=123,
        )

        self.assertIn("### RESERVED: <@456>", content)
        self.assertIn("Do not catch this Pokémon.", content)
        self.assertNotIn("Click to Copy", content)
        self.assertEqual(embed.title, "MissingNo detected")

    def test_umbreon_prediction_uses_working_catch_name(self):
        with Path("pokemon_best_names.json").open(encoding="utf-8") as source:
            best_names = json.load(source)
        self.cog.pokemon_types = {"Umbreon": []}
        self.cog.pokemon_best_names = best_names

        content, embed = self.cog.format_spawn_prediction("Umbreon", 98.0)

        self.assertIn("Best name: Blacky", content)
        assert embed.description is not None
        self.assertIn("@Pokétwo#8236 c blacky", embed.description)

    def test_not_assisted_prediction_has_no_copy_paste_content(self):
        with Path("pokemon_best_names.json").open(encoding="utf-8") as source:
            best_names = json.load(source)
        self.cog.bot_state["guild_settings"] = {
            "123": {"naming": {"mode": "not_assisted"}}
        }
        self.cog.pokemon_types = {"Umbreon": []}
        self.cog.pokemon_best_names = best_names
        self.cog.pokemon_species = {"Umbreon": 197}

        content, embed = self.cog.format_spawn_prediction(
            "Umbreon",
            98.0,
            guild_id=123,
            shiny_hunters=[],
        )

        self.assertIn("Umbreon", content)
        self.assertIn("98.00%", content)
        self.assertNotIn("Best name:", content)
        self.assertNotIn("Click to Copy", content)
        self.assertNotIn("@Pokétwo#8236", content)
        self.assertIsNone(embed.description)

    def test_grab_parser_preserves_custom_emoji_and_all_forms(self):
        message = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            content=(
                "<@456> <:party_pikachu:123456789> all Pikachu"
            ),
            embeds=[],
            message_snapshots=[],
        )

        entries = self.cog.parse_grab_list(message, 123)

        self.assertEqual(
            entries,
            [
                (
                    "456",
                    "Pikachu",
                    True,
                    False,
                    "<:party_pikachu:123456789>",
                )
            ],
        )

    def test_grab_parser_ignores_numbered_heading_and_keeps_users_separate(self):
        self.cog.class_names.update({"archaludon": "Archaludon", "eevee": "Eevee"})
        self.cog.pokemon_aliases = {"booster": "Flareon", "eevee": "Eevee"}
        message = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            content="Booster 1 - <@456> - archaludon\n<@456> - Eevee <@789> - Pikachu",
            embeds=[],
            message_snapshots=[],
        )

        self.assertEqual(
            self.cog.parse_grab_list(message, 123),
            [
                ("456", "Archaludon", False, False, ""),
                ("456", "Eevee", False, False, ""),
                ("789", "Pikachu", False, False, ""),
            ],
        )
        self.assertEqual(
            self.cog.pokemon_names_from_grab_segment("Booster"),
            [("Flareon", False, "")],
        )

    def test_grab_parser_does_not_add_flareon_for_booster_heading(self):
        self.cog.class_names.update({"yamper": "Yamper", "flareon": "Flareon"})
        self.cog.pokemon_aliases = {"booster": "Flareon"}
        message = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            content=(
                "**Booster** — <@456> - Yamper\n"
                "Booster 2 — <@789> - Yamper\n"
                "Booster — <@1234>"
            ),
            embeds=[],
            message_snapshots=[],
        )

        self.assertEqual(
            self.cog.parse_grab_list(message, 123),
            [
                ("456", "Yamper", False, False, ""),
                ("789", "Yamper", False, False, ""),
                ("1234", "Flareon", False, False, ""),
            ],
        )

    def test_grab_parser_skips_booster_heading_before_multiple_users(self):
        self.cog.class_names.update({"oricorio": "Oricorio", "flareon": "Flareon"})
        self.cog.pokemon_aliases = {"booster": "Flareon"}
        message = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            content="**Booster —** <@456> - <@789> All Oricorio",
            embeds=[],
            message_snapshots=[],
        )

        self.assertEqual(
            self.cog.parse_grab_list(message, 123),
            [("789", "Oricorio", True, False, "")],
        )

    def test_grab_parser_accepts_separator_without_space_after_hyphen(self):
        self.cog.class_names.update({"ditto": "Ditto", "ho-oh": "Ho-Oh"})
        message = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            content=(
                "Rare - <@456> ditto -notapokemon\n"
                "Res 2 - <@789> Ho-Oh -pikachu"
            ),
            embeds=[],
            message_snapshots=[],
        )

        self.assertEqual(
            self.cog.parse_grab_list(message, 123),
            [
                ("456", "Ditto", False, False, ""),
                ("789", "Ho-Oh", False, False, ""),
                ("789", "Pikachu", False, False, ""),
            ],
        )

    async def test_grab_import_reserves_multiple_users_from_list(self):
        self.cog.class_names.update({
            name.casefold(): name
            for name in ("Buizel", "Miltank", "Mawile", "Absol", "Ditto", "Komala")
        })
        message = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            content=(
                "Rare- <@101> - buizel - <@102> miltank\n"
                "Res 2 - <@103> Mawile <@104> absol\n"
                "Res 3 - <@105> - ditto <@106> komala"
            ),
            embeds=[],
            message_snapshots=[],
        )

        entries = self.cog.parse_grab_list(message, 123)
        self.assertEqual(
            entries,
            [
                ("101", "Buizel", False, False, ""),
                ("102", "Miltank", False, False, ""),
                ("103", "Mawile", False, False, ""),
                ("104", "Absol", False, False, ""),
                ("105", "Ditto", False, False, ""),
                ("106", "Komala", False, False, ""),
            ],
        )
        class FakeChannel(discord.abc.Messageable):
            async def _get_channel(self):
                raise NotImplementedError

        channel = FakeChannel()
        channel.send = AsyncMock()
        guild = SimpleNamespace(
            id=123,
            get_member=lambda user_id: SimpleNamespace(id=user_id),
        )
        interaction = cast(
            discord.Interaction,
            SimpleNamespace(
                channel=channel,
                guild=guild,
                response=SimpleNamespace(edit_message=AsyncMock()),
            ),
        )
        self.cog.bot_state["reserves"]["123"] = {}
        grab_view = GrabReservesView(self.cog, 789, 101112, entries)
        confirm_view = GrabConfirmView(
            self.cog, 789, 101112, grab_view.expanded_entries(), False
        )

        await confirm_view.confirm.callback(interaction)

        self.assertEqual(
            self.cog.bot_state["reserves"]["123"],
            {
                "Buizel": ["101"],
                "Miltank": ["102"],
                "Mawile": ["103"],
                "Absol": ["104"],
                "Ditto": ["105"],
                "Komala": ["106"],
            },
        )

    async def test_grab_preview_hides_users_and_uses_source_emoji(self):
        self.cog.resolve_pokemon_family = (
            lambda name, include_regionals=True: [
            "Pikachu",
            "Cosplay Pikachu",
            ]
        )
        view = GrabReservesView(
            self.cog,
            789,
            101112,
            [
                (
                    "456",
                    "Pikachu",
                    True,
                    False,
                    "<:party_pikachu:123456789>",
                )
            ],
        )

        initial_description = view.build_embed().description or ""
        self.assertNotIn("<@456>", initial_description)
        self.assertEqual(
            initial_description,
            "all Pikachu",
        )
        view.custom_emoji = "<:my_pikachu:987654321>"
        emoji_description = view.build_embed().description or ""
        self.assertEqual(
            emoji_description,
            "<:my_pikachu:987654321> all Pikachu",
        )
        view.all_forms = False
        self.assertEqual(view.copy_text(), "<:my_pikachu:987654321> Pikachu")
        self.assertIn(
            "<@456>",
            view.format_line(
                "456",
                "Pikachu",
                custom_emoji="<:party_pikachu:123456789>",
            ),
        )

    async def test_custom_emoji_button_opens_modal(self):
        view = GrabReservesView(
            self.cog,
            789,
            101112,
            [("456", "Pikachu", False, False, "")],
        )
        send_modal = AsyncMock()
        interaction = cast(
            discord.Interaction,
            SimpleNamespace(
                response=SimpleNamespace(send_modal=send_modal),
            ),
        )

        await view.open_custom_emoji_modal(interaction)

        await_call = send_modal.await_args
        if await_call is None:
            self.fail("Custom emoji modal was not opened.")
        modal = await_call.args[0]
        self.assertIsInstance(modal, GrabEmojiModal)

    async def test_grab_confirmation_adds_all_forms_with_one_command(self):
        class FakeChannel(discord.abc.Messageable):
            async def _get_channel(self):
                raise NotImplementedError

        channel = FakeChannel()
        channel.send = AsyncMock()
        guild = SimpleNamespace(id=123)
        interaction = cast(
            discord.Interaction,
            SimpleNamespace(
                channel=channel,
                guild=guild,
                response=SimpleNamespace(edit_message=AsyncMock()),
            ),
        )
        self.cog.class_names.update({
            "articuno": "Articuno",
            "galarian articuno": "Galarian Articuno",
        })
        self.cog.add_reserve_direct = AsyncMock(return_value=True)
        view = GrabConfirmView(
            self.cog, 789, 101112, [("456", "all Articuno", False, "")], False
        )

        await view.confirm.callback(interaction)

        self.assertEqual(
            [call.args[1] for call in self.cog.add_reserve_direct.await_args_list],
            ["Articuno", "Galarian Articuno"],
        )
        channel.send.assert_awaited_once_with(
            "v!r add all Articuno <@456>\n"
            "Reserve **all Articuno** added to <@456>."
        )

    async def test_exchange_expands_all_forms_in_replied_list(self):
        self.cog.class_names = {
            "pikachu": "Pikachu",
            "cosplay pikachu": "Cosplay Pikachu",
        }
        source = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            content="Pikachu all - <@456>",
            embeds=[],
            message_snapshots=[],
        )
        self.cog.referenced_grab_message = AsyncMock(return_value=source)
        self.cog.bot_state["reserves"]["123"] = {
            "Pikachu": ["789"],
            "Cosplay Pikachu": ["789"],
        }
        ctx = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            author=SimpleNamespace(id=101),
            send=AsyncMock(),
        )

        await self.cog.exchange_reserves(ctx, "<@789>")

        view = ctx.send.await_args.kwargs["view"]
        self.assertEqual(
            view.entries,
            [("456", "Cosplay Pikachu"), ("456", "Pikachu")],
        )

    async def test_exchange_gives_duplicate_pokemon_to_every_listed_user(self):
        source = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            content="<@456> - Pikachu\n<@789> - Pikachu",
            embeds=[],
            message_snapshots=[],
        )
        self.cog.referenced_grab_message = AsyncMock(return_value=source)
        self.cog.bot_state["reserves"]["123"]["Pikachu"] = ["101"]
        ctx = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            author=SimpleNamespace(id=202),
            send=AsyncMock(),
        )

        await self.cog.exchange_reserves(ctx, "<@101>")

        view = ctx.send.await_args.kwargs["view"]
        self.assertEqual(
            view.entries,
            [("456", "Pikachu"), ("789", "Pikachu")],
        )
        interaction = cast(
            discord.Interaction,
            SimpleNamespace(
                user=SimpleNamespace(id=202),
                response=SimpleNamespace(edit_message=AsyncMock()),
            ),
        )

        await view.confirm.callback(interaction)

        self.assertEqual(
            self.cog.bot_state["reserves"]["123"]["Pikachu"],
            ["456", "789"],
        )

    async def test_exchange_all_forms_includes_regional_forms_and_moves_reserves(self):
        self.cog.class_names = {
            name.casefold(): name
            for name in (
                "Articuno",
                "Galarian Articuno",
                "Marshadow",
                "Zenith Marshadow",
                "Pikachu",
                "Zapdos",
                "Galarian Zapdos",
            )
        }
        source = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            content="",
            embeds=[],
            message_snapshots=[
                SimpleNamespace(
                    content=(
                        "<@456> - all articuno\n"
                        "<@456> - all marshadow\n"
                        "<@456> - pikachu\n"
                        "<@456> - zapdos"
                    ),
                    embeds=[],
                )
            ],
        )
        self.cog.referenced_grab_message = AsyncMock(return_value=source)
        self.cog.bot_state["reserves"]["123"] = {
            name: ["789"] for name in self.cog.class_names.values()
        }
        ctx = SimpleNamespace(
            guild=SimpleNamespace(id=123),
            author=SimpleNamespace(id=101),
            send=AsyncMock(),
        )

        await self.cog.exchange_reserves(ctx, "<@789>")

        view = ctx.send.await_args.kwargs["view"]
        self.assertEqual(
            view.entries,
            [
                ("456", "Articuno"),
                ("456", "Galarian Articuno"),
                ("456", "Marshadow"),
                ("456", "Zenith Marshadow"),
                ("456", "Pikachu"),
                ("456", "Zapdos"),
            ],
        )
        self.assertIn("Articuno, Galarian Articuno", view.build_embed().description)
        interaction = cast(
            discord.Interaction,
            SimpleNamespace(
                user=SimpleNamespace(id=101),
                response=SimpleNamespace(edit_message=AsyncMock()),
            ),
        )

        await view.confirm.callback(interaction)

        self.assertEqual(
            self.cog.bot_state["reserves"]["123"],
            {
                name: ["789"] if name == "Galarian Zapdos" else ["456"]
                for name in self.cog.class_names.values()
            },
        )

    async def test_add_reserves_to_multiple_users_in_one_command(self):
        self.cog.class_names = {"pikachu": "Pikachu", "eevee": "Eevee"}
        self.cog.pokemon_aliases = {}
        self.cog.bot_state["reserves"]["123"] = {}
        
        member1 = SimpleNamespace(id=456, mention="<@456>")
        member2 = SimpleNamespace(id=789, mention="<@789>")
        
        self.ctx = SimpleNamespace(
            guild=SimpleNamespace(
                id=123,
                get_member=lambda user_id: member1 if user_id == 456 else (member2 if user_id == 789 else None),
                fetch_member=AsyncMock(side_effect=lambda user_id: member1 if user_id == 456 else (member2 if user_id == 789 else None)),
            ),
            author=SimpleNamespace(id=101),
            send=AsyncMock(),
        )

        await self.cog.add_reserve(self.ctx, entry="Pikachu <@456> <@789>")

        self.assertEqual(self.cog.bot_state["reserves"]["123"], {"Pikachu": ["456", "789"]})
        self.ctx.send.assert_awaited_once()
        sent_message = self.ctx.send.await_args[0][0]
        self.assertIn("Pikachu", sent_message)
        self.assertIn("<@456>", sent_message)
        self.assertIn("<@789>", sent_message)


if __name__ == "__main__":
    unittest.main()
