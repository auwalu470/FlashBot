import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from solders.keypair import Keypair
from telegram.error import BadRequest
from telegram.ext import ConversationHandler

import position_handlers
import fund_handlers
import wallet_handlers


def callback_update(chat_type):
    message = SimpleNamespace(reply_text=AsyncMock(), delete=AsyncMock())
    query = SimpleNamespace(
        from_user=SimpleNamespace(id=1), message=message,
        answer=AsyncMock(), edit_message_text=AsyncMock(),
    )
    return SimpleNamespace(
        callback_query=query, message=None, effective_message=message,
        effective_user=query.from_user, effective_chat=SimpleNamespace(type=chat_type),
    )


def message_update(chat_type, text):
    message = SimpleNamespace(text=text, reply_text=AsyncMock(), delete=AsyncMock())
    return SimpleNamespace(
        callback_query=None, message=message, effective_message=message,
        effective_user=SimpleNamespace(id=1), effective_chat=SimpleNamespace(type=chat_type),
    )


class WalletPrivacyTests(unittest.IsolatedAsyncioTestCase):
    async def test_group_import_and_export_do_not_prompt_for_secrets(self):
        for chat_type in ("group", "supergroup"):
            for handler in (wallet_handlers.wallet_import_start, wallet_handlers.wallet_export_start):
                with self.subTest(chat_type=chat_type, handler=handler.__name__):
                    update = callback_update(chat_type)
                    context = SimpleNamespace(user_data={})
                    with patch.object(wallet_handlers, "get_wallet", new=AsyncMock()) as wallet, \
                            patch.object(wallet_handlers, "pin_enabled", new=AsyncMock()) as pin:
                        result = await handler(update, context)
                    self.assertEqual(result, ConversationHandler.END)
                    update.callback_query.answer.assert_awaited_once_with(
                        "Wallet import and export are available in private chat only.", show_alert=True
                    )
                    update.callback_query.edit_message_text.assert_not_awaited()
                    wallet.assert_not_awaited()
                    pin.assert_not_awaited()

    async def test_group_stale_secret_input_is_rejected_and_deleted(self):
        for chat_type in ("group", "supergroup"):
            for handler in (wallet_handlers.wallet_import_key, wallet_handlers.wallet_verify_action):
                with self.subTest(chat_type=chat_type, handler=handler.__name__):
                    update = message_update(chat_type, "sensitive input")
                    context = SimpleNamespace(user_data={"temp_priv_key": "secret", "pending_action": "export"})
                    with patch.object(wallet_handlers, "get_wallet", new=AsyncMock()) as wallet, \
                            patch.object(wallet_handlers, "verify_pin", new=AsyncMock()) as verify:
                        result = await handler(update, context)
                    self.assertEqual(result, ConversationHandler.END)
                    update.message.delete.assert_awaited_once()
                    self.assertNotIn("sensitive input", update.message.reply_text.await_args.args[0])
                    self.assertNotIn("temp_priv_key", context.user_data)
                    self.assertNotIn("pending_action", context.user_data)
                    wallet.assert_not_awaited()
                    verify.assert_not_awaited()

    async def test_group_failed_deletion_warns_without_echoing_input(self):
        for failed_delete in (False, BadRequest("Cannot delete")):
            with self.subTest(failed_delete=failed_delete):
                update = message_update("group", "sensitive input")
                if isinstance(failed_delete, Exception):
                    update.message.delete.side_effect = failed_delete
                else:
                    update.message.delete.return_value = failed_delete
                result = await wallet_handlers.wallet_import_key(update, SimpleNamespace(user_data={}))
                self.assertEqual(result, ConversationHandler.END)
                text = update.message.reply_text.await_args.args[0]
                self.assertIn("Could not", text)
                self.assertIn("delete it immediately", text)
                self.assertNotIn("sensitive input", text)

    async def test_group_cannot_directly_reveal_or_save_key(self):
        for handler in (wallet_handlers.show_private_key, wallet_handlers.save_imported_wallet):
            with self.subTest(handler=handler.__name__):
                update = message_update("supergroup", "test")
                with patch.object(wallet_handlers, "get_wallet", new=AsyncMock()) as wallet, \
                        patch.object(wallet_handlers, "encrypt_private_key") as encrypt:
                    result = await handler(update, SimpleNamespace(user_data={"temp_priv_key": "secret"}))
                self.assertEqual(result, ConversationHandler.END)
                wallet.assert_not_awaited()
                encrypt.assert_not_called()
                self.assertNotIn("secret", update.message.reply_text.await_args.args[0])

    async def test_wallet_menu_uses_public_address_only_in_private(self):
        keypair = Keypair()
        for chat_type in ("private", "group", "supergroup"):
            with self.subTest(chat_type=chat_type):
                update = callback_update(chat_type)
                with patch.object(wallet_handlers, "get_wallet", new=AsyncMock(return_value=str(keypair))) as wallet, \
                        patch.object(wallet_handlers, "pin_enabled", new=AsyncMock(return_value=False)):
                    await wallet_handlers.wallet_menu(update, SimpleNamespace(user_data={}))
                text = update.callback_query.edit_message_text.await_args.args[0]
                self.assertNotIn(str(keypair)[:6], text)
                if chat_type == "private":
                    wallet.assert_awaited_once_with(1)
                    self.assertIn(str(keypair.pubkey()), text)
                else:
                    wallet.assert_not_awaited()
                    self.assertIn("Available in private chat only", text)

    async def test_wallet_menu_handles_malformed_stored_key(self):
        for malformed_key in ("0" * 88, "1", "1" * 100):
            with self.subTest(malformed_key=malformed_key[:4], length=len(malformed_key)):
                update = callback_update("private")
                with patch.object(wallet_handlers, "get_wallet", new=AsyncMock(return_value=malformed_key)), \
                        patch.object(wallet_handlers, "pin_enabled", new=AsyncMock(return_value=False)):
                    await wallet_handlers.wallet_menu(update, SimpleNamespace(user_data={}))
                text = update.callback_query.edit_message_text.await_args.args[0]
                self.assertIn("Wallet unavailable", text)
                self.assertNotIn(malformed_key, text)

    async def test_private_import_and_export_still_work(self):
        context = SimpleNamespace(user_data={})
        update = callback_update("private")
        self.assertEqual(await wallet_handlers.wallet_import_start(update, context), wallet_handlers.AWAIT_IMPORT_KEY)
        update = message_update("private", "test-key")
        with patch.object(wallet_handlers, "pin_enabled", new=AsyncMock(return_value=True)):
            self.assertEqual(await wallet_handlers.wallet_import_key(update, context), wallet_handlers.AWAIT_VERIFY_PIN)
        self.assertEqual(context.user_data["temp_priv_key"], "test-key")
        update.message.delete.assert_awaited_once()

        update = callback_update("private")
        with patch.object(wallet_handlers, "pin_enabled", new=AsyncMock(return_value=False)), \
                patch.object(wallet_handlers, "get_wallet", new=AsyncMock(return_value="test-key")):
            self.assertEqual(await wallet_handlers.wallet_export_start(update, context), ConversationHandler.END)
        self.assertIn("test-key", update.effective_message.reply_text.await_args.args[0])


class PositionPrivacyTests(unittest.IsolatedAsyncioTestCase):
    async def test_group_positions_do_not_fetch_or_display_portfolio(self):
        for chat_type in ("group", "supergroup"):
            for factory in (callback_update, lambda kind: message_update(kind, "/positions")):
                with self.subTest(chat_type=chat_type, callback=factory is callback_update):
                    update = factory(chat_type)
                    with patch.object(position_handlers, "get_portfolio_summary", new=AsyncMock()) as summary:
                        await position_handlers.positions_command(update, SimpleNamespace())
                    summary.assert_not_awaited()
                    sent = update.callback_query.edit_message_text if update.callback_query else update.message.reply_text
                    self.assertEqual(sent.await_args.args[0], "Positions are available in private chat only.")

    async def test_private_positions_remain_visible(self):
        update = callback_update("private")
        portfolio = {
            "positions": [{"token_symbol": "TOK", "amount_ui": 12.5,
                           "unrealized_pnl_usdc": 7.5, "pnl_pct": 10.0}],
            "total_pnl": 7.5,
        }
        with patch.object(position_handlers, "get_portfolio_summary", new=AsyncMock(return_value=portfolio)) as summary:
            await position_handlers.positions_command(update, SimpleNamespace())
        summary.assert_awaited_once_with(1)
        text = update.callback_query.edit_message_text.await_args.args[0]
        self.assertIn("Amount: `12.5000`", text)
        self.assertIn("$7.50", text)


class FundTransferPrivacyTests(unittest.IsolatedAsyncioTestCase):
    def context(self):
        return SimpleNamespace(user_data={"transfer_to": "recipient", "temp_pin": "135790", "keep": True})

    async def test_group_fund_menu_hides_transfer_button(self):
        for chat_type in ("group", "supergroup"):
            update = callback_update(chat_type)
            with patch.object(fund_handlers, "get_balances", new=AsyncMock()) as balances:
                await fund_handlers.fund_menu(update, SimpleNamespace(user_data={}))
            balances.assert_not_awaited()
            buttons = update.callback_query.edit_message_text.await_args.kwargs["reply_markup"].inline_keyboard
            callbacks = [button.callback_data for row in buttons for button in row]
            self.assertNotIn("fund_transfer", callbacks)

    async def test_group_transfer_entry_and_stale_states_reject(self):
        handlers = (
            fund_handlers.fund_transfer_addr,
            fund_handlers.fund_verify_pin,
            fund_handlers.fund_transfer_amt,
        )
        for chat_type in ("group", "supergroup"):
            update = callback_update(chat_type)
            context = self.context()
            self.assertEqual(await fund_handlers.fund_transfer_start(update, context), ConversationHandler.END)
            update.callback_query.answer.assert_awaited_once_with(
                "Transfers are available in private chat only.", show_alert=True
            )
            update.callback_query.edit_message_text.assert_not_awaited()
            self.assertEqual(context.user_data, {"keep": True})

            for handler in handlers:
                with self.subTest(chat_type=chat_type, handler=handler.__name__):
                    update = message_update(chat_type, "sensitive transfer input")
                    context = self.context()
                    with patch.object(fund_handlers, "is_valid_wallet") as valid_wallet, \
                            patch.object(fund_handlers, "pin_enabled", new=AsyncMock()) as pin_enabled, \
                            patch.object(fund_handlers, "verify_pin", new=AsyncMock()) as verify_pin, \
                            patch.object(fund_handlers, "transfer_usdc", new=AsyncMock()) as transfer:
                        self.assertEqual(await handler(update, context), ConversationHandler.END)
                    update.message.delete.assert_awaited_once()
                    reply = update.message.reply_text.await_args
                    self.assertNotIn("sensitive transfer input", reply.args[0])
                    self.assertFalse(reply.kwargs["do_quote"])
                    self.assertEqual(context.user_data, {"keep": True})
                    valid_wallet.assert_not_called()
                    pin_enabled.assert_not_awaited()
                    verify_pin.assert_not_awaited()
                    transfer.assert_not_awaited()

    async def test_failed_group_pin_deletion_warns_without_echoing_pin(self):
        for chat_type in ("group", "supergroup"):
            for failure in (False, BadRequest("Cannot delete")):
                update = message_update(chat_type, "135790")
                if isinstance(failure, Exception):
                    update.message.delete.side_effect = failure
                else:
                    update.message.delete.return_value = failure
                context = self.context()
                self.assertEqual(
                    await fund_handlers.fund_verify_pin(update, context),
                    ConversationHandler.END,
                )
                text = update.message.reply_text.await_args.args[0]
                self.assertIn("delete it immediately", text)
                self.assertNotIn("135790", text)
                self.assertFalse(update.message.reply_text.await_args.kwargs["do_quote"])
                self.assertEqual(context.user_data, {"keep": True})

    async def test_private_transfer_flow_remains_available(self):
        context = SimpleNamespace(user_data={})
        update = callback_update("private")
        self.assertEqual(
            await fund_handlers.fund_transfer_start(update, context),
            fund_handlers.AWAIT_TRANSFER_ADDRESS,
        )
        update = message_update("private", "recipient")
        with patch.object(fund_handlers, "is_valid_wallet", return_value=True), \
                patch.object(fund_handlers, "pin_enabled", new=AsyncMock(return_value=True)):
            self.assertEqual(
                await fund_handlers.fund_transfer_addr(update, context),
                fund_handlers.AWAIT_FUND_PIN,
            )
        self.assertEqual(context.user_data["transfer_to"], "recipient")
