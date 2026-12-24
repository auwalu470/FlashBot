import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import fund_handlers


class FundBalanceErrorTests(unittest.IsolatedAsyncioTestCase):
    def make_update(self):
        query = SimpleNamespace(
            from_user=SimpleNamespace(id=1),
            answer=AsyncMock(),
            edit_message_text=AsyncMock(),
        )
        return SimpleNamespace(
            callback_query=query, effective_chat=SimpleNamespace(id=7, type="private")
        ), query

    async def test_fund_menu_prompts_to_link_only_when_wallet_is_missing(self):
        update, query = self.make_update()
        with patch.object(
            fund_handlers,
            "get_balances",
            new=AsyncMock(return_value={"error": "no_wallet"}),
        ):
            await fund_handlers.fund_menu(update, SimpleNamespace())
        self.assertIn("Link a wallet first", query.edit_message_text.await_args.args[0])

    async def test_fund_menu_reports_balance_unavailable(self):
        update, query = self.make_update()
        with patch.object(
            fund_handlers,
            "get_balances",
            new=AsyncMock(return_value={"error": "balance_unavailable"}),
        ):
            await fund_handlers.fund_menu(update, SimpleNamespace())
        self.assertEqual(
            query.edit_message_text.await_args.args[0],
            "💰 **Fund**\n\n⚠️ Balance unavailable. Please try again.",
        )

    async def test_fund_menu_reports_rpc_exception_as_balance_unavailable(self):
        update, query = self.make_update()
        with patch.object(
            fund_handlers,
            "get_balances",
            new=AsyncMock(side_effect=RuntimeError("SOL RPC unavailable")),
        ):
            with self.assertLogs("fund_handlers", level="WARNING"):
                await fund_handlers.fund_menu(update, SimpleNamespace())
        self.assertIn("Balance unavailable. Please try again.", query.edit_message_text.await_args.args[0])

    async def test_deposit_prompts_to_link_only_when_wallet_is_missing(self):
        update, query = self.make_update()
        with patch.object(
            fund_handlers,
            "get_balances",
            new=AsyncMock(return_value={"error": "no_wallet"}),
        ):
            await fund_handlers.fund_deposit(update, SimpleNamespace())
        self.assertEqual(
            query.edit_message_text.await_args.args[0],
            "⚠️ Link a wallet first in Settings.",
        )

    async def test_deposit_reports_balance_unavailable(self):
        update, query = self.make_update()
        with patch.object(
            fund_handlers,
            "get_balances",
            new=AsyncMock(return_value={"error": "balance_unavailable"}),
        ):
            await fund_handlers.fund_deposit(update, SimpleNamespace())
        self.assertEqual(
            query.edit_message_text.await_args.args[0],
            "⚠️ Balance unavailable. Please try again.",
        )

    async def test_deposit_reports_rpc_exception_as_balance_unavailable(self):
        update, query = self.make_update()
        with patch.object(
            fund_handlers,
            "get_balances",
            new=AsyncMock(side_effect=RuntimeError("SOL RPC unavailable")),
        ):
            with self.assertLogs("fund_handlers", level="WARNING"):
                await fund_handlers.fund_deposit(update, SimpleNamespace())
        self.assertEqual(
            query.edit_message_text.await_args.args[0],
            "⚠️ Balance unavailable. Please try again.",
        )

    async def test_fund_menu_hides_wallet_balances_in_group_chat(self):
        update, query = self.make_update()
        update.effective_chat.type = "group"
        with patch.object(fund_handlers, "get_balances", new=AsyncMock()) as balances:
            await fund_handlers.fund_menu(update, SimpleNamespace())
        balances.assert_not_awaited()
        text = query.edit_message_text.await_args.args[0]
        self.assertIn("available in private chat only", text)
        self.assertNotIn("USDC", text)
        self.assertNotIn("SOL:", text)

    async def test_fund_deposit_hides_wallet_address_in_group_chat(self):
        update, query = self.make_update()
        update.effective_chat.type = "supergroup"
        with patch.object(fund_handlers, "get_balances", new=AsyncMock()) as balances:
            await fund_handlers.fund_deposit(update, SimpleNamespace())
        balances.assert_not_awaited()
        text = query.edit_message_text.await_args.args[0]
        self.assertIn("deposit addresses are available in private chat only", text)
        self.assertNotIn("wallet-secret-address", text)
