import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from solders.keypair import Keypair
from solders.pubkey import Pubkey
from solders.rpc.errors import InvalidParamsMessage
from solana.rpc.core import RPCException
from telegram.ext import ConversationHandler

import fund_manager
import settings_handlers
import trade_ui
from keyboards import get_main_menu_keyboard


MINT = str(Pubkey.new_unique())
BALANCE = {
    "success": True, "raw_amount": 15_000_000, "decimals": 6,
    "ui_amount": 15.0, "wallet_address": str(Pubkey.new_unique()),
}
TOKEN = {
    "price": "0.02", "mcap": 25000, "volume": 400, "liquidity": 500,
    "symbol": "TOK", "name": "Token", "image": None,
}


class TestApplication:
    def __init__(self):
        self.tasks = []

    def create_task(self, coroutine, *, update):
        task = asyncio.create_task(coroutine)
        self.tasks.append(task)
        return task


def context(side="sell"):
    return SimpleNamespace(
        user_data={
            "mint": MINT, "side": side, "trade_mode": "limit",
            "trade_message_id": 42, "trade_chat_id": 7,
            "entry_mcap": "30.00K", "entry_mcap_value": 30000,
            "tps": [{"pct": "+20%", "token": "50%"}],
            "sl": "-10%", "sl_token_pct": "100%",
        },
        bot=SimpleNamespace(
            edit_message_text=AsyncMock(), edit_message_caption=AsyncMock(),
            send_message=AsyncMock(), send_photo=AsyncMock(), delete_message=AsyncMock(),
        ),
        application=TestApplication(),
    )


def callback(data="refresh_ui", *, user_id=1, chat_id=7, message_id=42):
    message = SimpleNamespace(
        message_id=message_id, chat_id=chat_id, edit_text=AsyncMock(), reply_text=AsyncMock()
    )
    query = SimpleNamespace(
        data=data, message=message, from_user=SimpleNamespace(id=user_id),
        answer=AsyncMock(), edit_message_text=AsyncMock(),
    )
    return SimpleNamespace(
        callback_query=query, message=None, effective_message=message,
        effective_user=query.from_user, effective_chat=SimpleNamespace(id=chat_id, type="private"),
    )


def text_update(text):
    message = SimpleNamespace(text=text, delete=AsyncMock(), reply_text=AsyncMock())
    return SimpleNamespace(
        callback_query=None, message=message, effective_message=message,
        effective_user=SimpleNamespace(id=1), effective_chat=SimpleNamespace(id=7, type="private"),
    )


class TradeDashboardTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.balances = patch.object(
            trade_ui, "get_balances", new=AsyncMock(return_value={"usdc": 95.123456})
        )
        self.token_balance = patch.object(
            trade_ui, "get_token_balance_info", new=AsyncMock(return_value=BALANCE)
        )
        self.settings = patch.object(
            trade_ui, "get_settings",
            new=AsyncMock(return_value=SimpleNamespace(token_preview=False)),
        )
        for item in (self.balances, self.token_balance, self.settings):
            item.start()
            self.addCleanup(item.stop)

    def make_context(self, mode, side):
        ctx = context(side)
        ctx.user_data.update(
            trade_mode=mode, token_name="Fomo Coin", symbol="FOMO",
            mint=MINT, mcap=87060, volume=24000,
            price="8.678123e-5", liquidity=28000, selected_amt="10",
        )
        return ctx

    async def test_four_dashboard_states_and_buttons(self):
        for mode in ("market", "limit"):
            for side in ("buy", "sell"):
                with self.subTest(mode=mode, side=side):
                    ctx, update = self.make_context(mode, side), callback()
                    show = trade_ui.show_market_ui if mode == "market" else trade_ui.show_limit_ui
                    await show(update, ctx)
                    kwargs = update.callback_query.message.edit_text.await_args.kwargs
                    lines = kwargs["text"].splitlines()
                    self.assertEqual(lines[0], "🪙Fomo Coin (FOMO)")
                    self.assertEqual(lines[1], f"C.A: {MINT}")
                    self.assertEqual(lines[2], "")
                    self.assertEqual(lines[3], "Mcap: $87.06K  💧 Liq.: $28.00K")
                    self.assertEqual(lines[4], "")
                    self.assertNotIn("Price:", kwargs["text"])
                    self.assertNotIn("24H.Vol", kwargs["text"])
                    if side == "buy":
                        self.assertEqual(lines[5:7], [
                            "BUY FOMO: $10.00", "Available Balance: $95.123456"
                        ])
                        self.assertNotIn("15.000000", kwargs["text"])
                    else:
                        self.assertEqual(lines[5], "SELL FOMO Token: 15.000000")
                        self.assertNotIn("95.123456", kwargs["text"])
                        if mode == "limit":
                            self.assertIn("TP/SL settings are saved but not executed", kwargs["text"])
                            self.assertNotIn("Sell: 100% of available tokens", kwargs["text"])
                            self.assertNotIn("Trigger: market cap at order creation", kwargs["text"])
                            self.assertNotIn("The order may execute on the next check.", kwargs["text"])
                    callbacks = [
                        button.callback_data
                        for row in kwargs["reply_markup"].inline_keyboard
                        for button in row if button.callback_data
                    ]
                    for callback_id in (
                        "switch_mode_market", "switch_mode_limit", "side_buy", "side_sell",
                        "edit_tp_0", "edit_tp_token_0", "edit_sl", "edit_sl_token",
                        "add_tp", "back_to_trade",
                    ):
                        self.assertIn(callback_id, callbacks)
                    if mode == "market":
                        self.assertIn("confirm_market", callbacks)
                        self.assertIn("dec_slip", callbacks)
                        self.assertIn("inc_slip", callbacks)
                        if side == "buy":
                            self.assertIn("val_$10", callbacks)
                    else:
                        self.assertIn("refresh_ui", callbacks)
                        self.assertTrue(any(c.startswith("confirm_limit_") for c in callbacks))
                        if side == "buy":
                            self.assertIn("edit_entry_mcap", callbacks)
                            self.assertIn("val_10", callbacks)
                    update.callback_query.message.edit_text.assert_awaited_once()
                    ctx.bot.send_message.assert_not_awaited()
                    ctx.bot.send_photo.assert_not_awaited()

    async def test_group_dashboard_never_displays_balances(self):
        for mode in ("market", "limit"):
            for side in ("buy", "sell"):
                ctx, update = self.make_context(mode, side), callback()
                update.effective_chat.type = "supergroup"
                show = trade_ui.show_market_ui if mode == "market" else trade_ui.show_limit_ui
                await show(update, ctx)
                text = update.callback_query.message.edit_text.await_args.kwargs["text"]
                self.assertIn("Hidden in group chats", text)
                self.assertNotIn("95.123456", text)
                self.assertNotIn("15.000000", text)

    async def test_main_menu_opens_trade_dashboard_without_a_mint(self):
        ctx, update = context(), callback("trade_menu")
        self.assertEqual(await trade_ui.trade_menu(update, ctx), "AWAIT_TOKEN")
        self.assertNotIn("mint", ctx.user_data)
        kwargs = update.callback_query.message.edit_text.await_args.kwargs
        self.assertIn("BUY TOKEN: $5.00\nAvailable Balance: $95.123456", kwargs["text"])
        self.assertNotIn("Please Send", kwargs["text"])
        callbacks = {
            button.callback_data
            for row in kwargs["reply_markup"].inline_keyboard
            for button in row if button.callback_data
        }
        self.assertTrue({
            "switch_mode_market", "switch_mode_limit", "side_buy", "side_sell",
            "val_$5", "edit_tp_0", "edit_sl", "back_to_trade", "confirm_market",
        } <= callbacks)
        update.callback_query.answer.assert_awaited_once()

    async def test_back_returns_to_main_menu_and_preserves_settings(self):
        for mode in ("market", "limit"):
            with self.subTest(mode=mode):
                ctx, update = self.make_context(mode, "buy"), callback("back_to_trade")
                saved = {
                    key: ctx.user_data[key]
                    for key in ("mint", "trade_mode", "side", "selected_amt", "tps", "sl")
                }
                self.assertEqual(await trade_ui.back_to_trade(update, ctx), ConversationHandler.END)
                kwargs = update.callback_query.edit_message_text.await_args.kwargs
                self.assertEqual(update.callback_query.edit_message_text.await_args.args[0],
                                 "🏠 **FlashBot Main Menu**")
                self.assertEqual(kwargs["reply_markup"], get_main_menu_keyboard())
                self.assertEqual({key: ctx.user_data[key] for key in saved}, saved)
                self.assertNotIn("trade_message_id", ctx.user_data)

    async def test_confirmations_reject_missing_and_invalid_mints(self):
        with patch.object(trade_ui, "get_limit_order_by_request_id", new=AsyncMock(return_value=None)), \
                patch.object(trade_ui, "create_limit_order", new=AsyncMock()) as create, \
                patch.object(trade_ui, "buy_with_usdc", new=AsyncMock()) as buy, \
                patch.object(trade_ui, "sell_to_usdc", new=AsyncMock()) as sell:
            for mode in ("market", "limit"):
                for side in ("buy", "sell"):
                    for mint in (None, "invalid-mint"):
                        with self.subTest(mode=mode, side=side, mint=mint):
                            ctx, menu = self.make_context(mode, side), callback()
                            ctx.user_data["mint"] = mint
                            if mode == "market":
                                await trade_ui.show_market_ui(menu, ctx)
                                confirm = callback("confirm_market")
                                result = await trade_ui.confirm_trade(confirm, ctx)
                                prompt = confirm.callback_query.edit_message_text.await_args.args[0]
                            else:
                                confirm = callback("confirm_limit")
                                result = await trade_ui.confirm_limit(confirm, ctx)
                                prompt = confirm.callback_query.message.reply_text.await_args.args[0]
                            self.assertEqual(result, "AWAIT_TOKEN")
                            self.assertIn("valid Solana token mint address", prompt)
            create.assert_not_awaited()
            buy.assert_not_awaited()
            sell.assert_not_awaited()

    async def test_valid_mint_limit_confirmations_create_orders(self):
        for side in ("buy", "sell"):
            with self.subTest(side=side):
                ctx, update = self.make_context("limit", side), callback("confirm_limit")
                with patch.object(trade_ui, "get_limit_order_by_request_id", new=AsyncMock(return_value=None)), \
                        patch.object(trade_ui, "get_token_data", new=AsyncMock(return_value=TOKEN)), \
                        patch.object(trade_ui, "create_limit_order", new=AsyncMock(
                            return_value={"success": True}
                        )) as create:
                    self.assertEqual(await trade_ui.confirm_limit(update, ctx), ConversationHandler.END)
                self.assertEqual(create.await_args.kwargs["token_mint"], MINT)
                self.assertEqual(create.await_args.kwargs["side"], side)

    async def test_buy_selected_amount_preserves_precision(self):
        for selected, formatted in (("$5", "$5.00"), ("10.1234", "$10.1234")):
            with self.subTest(selected=selected):
                ctx = self.make_context("market", "buy")
                ctx.user_data["selected_amt"] = selected
                header = await trade_ui.dashboard_header(callback(), ctx)
                self.assertIn(f"BUY FOMO: {formatted}\nAvailable Balance: $95.123456", header)
                self.assertEqual(ctx.user_data["selected_amt"], selected)

    async def test_market_confirm_rejects_old_message_after_failed_deletion(self):
        ctx, original = self.make_context("market", "buy"), callback(message_id=42)
        ctx.bot.delete_message.side_effect = RuntimeError("delete failed")
        ctx.bot.send_message.return_value = SimpleNamespace(message_id=100)
        await trade_ui.show_market_ui(original, ctx)
        replacement = text_update(str(Pubkey.new_unique()))
        with patch.object(trade_ui, "get_token_data", new=AsyncMock(return_value=TOKEN)):
            await trade_ui.receive_token_address(replacement, ctx)
        old = callback("confirm_market", message_id=42)
        with patch.object(trade_ui, "buy_with_usdc", new=AsyncMock()) as buy:
            self.assertEqual(await trade_ui.confirm_trade(old, ctx), "AWAIT_TOKEN")
            buy.assert_not_awaited()
        self.assertIn("stale", old.callback_query.message.reply_text.await_args.args[0])

    async def test_market_confirmation_rejects_changed_context_and_accepts_current(self):
        ctx, menu = self.make_context("market", "buy"), callback(message_id=42)
        mint = str(Pubkey.new_unique())
        ctx.user_data["mint"] = mint
        await trade_ui.show_market_ui(menu, ctx)
        ctx.user_data["selected_amt"] = "$20"
        with patch.object(trade_ui, "buy_with_usdc", new=AsyncMock(
            return_value={"success": True, "signature": "test"}
        )) as buy:
            await trade_ui.confirm_trade(callback("confirm_market"), ctx)
            buy.assert_not_awaited()
            await trade_ui.show_market_ui(menu, ctx)
            await trade_ui.confirm_trade(callback("confirm_market"), ctx)
            buy.assert_awaited_once_with(1, mint, 20.0)

    async def test_balance_errors_are_not_reported_as_zero(self):
        with patch.object(trade_ui, "get_balances", new=AsyncMock(return_value={"error": "no_wallet"})), \
                patch.object(trade_ui, "get_token_balance_info", new=AsyncMock(return_value={"success": False})):
            for side in ("buy", "sell"):
                ctx, update = self.make_context("market", side), callback()
                await trade_ui.show_market_ui(update, ctx)
                self.assertIn("Unavailable", update.callback_query.message.edit_text.await_args.kwargs["text"])

    async def test_limit_refresh_updates_only_existing_trade_message(self):
        for side in ("buy", "sell"):
            ctx, update = self.make_context("limit", side), callback()
            with patch.object(trade_ui, "get_token_data", new=AsyncMock(return_value=TOKEN)):
                await trade_ui.refresh_limit_callback(update, ctx)
                await asyncio.gather(*ctx.application.tasks)
            text = update.callback_query.message.edit_text.await_args.kwargs["text"]
            self.assertIn("Mcap: $25.00K  💧 Liq.: $500.00", text)
            self.assertNotIn("Price:", text)
            self.assertNotIn("24H.Vol", text)
            self.assertIn("$95.123456" if side == "buy" else "15.000000", text)
            update.callback_query.message.edit_text.assert_awaited_once()
            ctx.bot.send_message.assert_not_awaited()
            ctx.bot.send_photo.assert_not_awaited()

    async def test_limit_sell_refresh_without_mint_never_shows_usdc_as_tokens(self):
        ctx, update = self.make_context("limit", "sell"), callback()
        ctx.user_data.pop("mint")
        await trade_ui.refresh_limit_callback(update, ctx)
        await asyncio.gather(*ctx.application.tasks)
        text = update.callback_query.message.edit_text.await_args.kwargs["text"]
        self.assertIn("SELL FOMO Token: Unavailable", text)
        self.assertNotIn("$95.123456", text)

    async def test_market_refresh_does_not_replace_failed_edit(self):
        ctx, update = self.make_context("market", "buy"), callback()
        update.callback_query.message.edit_text.side_effect = RuntimeError("edit failed")
        await trade_ui.refresh_limit_callback(update, ctx)
        ctx.bot.send_message.assert_not_awaited()
        ctx.bot.send_photo.assert_not_awaited()

    async def test_selected_amount_changes_header_without_sending_preview(self):
        ctx, update = self.make_context("market", "buy"), callback("val_$20")
        await trade_ui.select_amount(update, ctx)
        self.assertIn("BUY FOMO: $20.00", update.callback_query.message.edit_text.await_args.kwargs["text"])
        ctx.bot.send_message.assert_not_awaited()
        ctx.bot.send_photo.assert_not_awaited()

    async def test_side_and_mode_callbacks_update_the_same_menu(self):
        ctx = self.make_context("market", "buy")
        sell = callback("side_sell")
        await trade_ui.toggle_side(sell, ctx)
        self.assertIn("SELL FOMO Token: 15.000000", sell.callback_query.message.edit_text.await_args.kwargs["text"])
        limit = callback("switch_mode_limit")
        await trade_ui.switch_mode(limit, ctx)
        self.assertIn("SELL FOMO Token: 15.000000", limit.callback_query.message.edit_text.await_args.kwargs["text"])
        buy = callback("side_buy")
        await trade_ui.toggle_side(buy, ctx)
        self.assertIn("BUY FOMO: $10.00", buy.callback_query.message.edit_text.await_args.kwargs["text"])
        ctx.bot.send_message.assert_not_awaited()
        ctx.bot.send_photo.assert_not_awaited()

    async def test_token_preview_setting_controls_only_image(self):
        mint = str(Pubkey.new_unique())
        token = dict(TOKEN, image="https://example.com/token.png")
        for enabled in (False, True):
            with self.subTest(enabled=enabled):
                ctx, update = self.make_context("market", "buy"), text_update(mint)
                ctx.user_data.pop("trade_message_id")
                ctx.bot.send_message.return_value = SimpleNamespace(message_id=100)
                ctx.bot.send_photo.return_value = SimpleNamespace(message_id=99)
                with patch.object(trade_ui, "get_settings", new=AsyncMock(
                    return_value=SimpleNamespace(token_preview=enabled)
                )), patch.object(trade_ui, "get_token_data", new=AsyncMock(return_value=token)):
                    await trade_ui.receive_token_address(update, ctx)
                ctx.bot.send_message.assert_awaited_once()
                self.assertIn("🪙Token (TOK)", ctx.bot.send_message.await_args.kwargs["text"])
                if enabled:
                    ctx.bot.send_photo.assert_awaited_once_with(chat_id=7, photo=token["image"])
                    self.assertEqual(ctx.user_data["token_preview_message_id"], 99)
                else:
                    ctx.bot.send_photo.assert_not_awaited()
                    self.assertNotIn("token_preview_message_id", ctx.user_data)

    async def test_cancel_edits_or_safely_replaces_existing_menu(self):
        for mode in ("market", "limit"):
            for fails_edit in (False, True):
                with self.subTest(mode=mode, fails_edit=fails_edit):
                    ctx, update = self.make_context(mode, "buy"), text_update("/cancel")
                    ctx.user_data.update(temp_tp_price="+20%", temp_sl_price="-10%")
                    if fails_edit:
                        ctx.bot.edit_message_text.side_effect = RuntimeError("edit failed")
                    ctx.bot.delete_message.return_value = True
                    ctx.bot.send_message.return_value = SimpleNamespace(message_id=55)
                    self.assertEqual(await trade_ui.cancel_conv(update, ctx), "AWAIT_TOKEN")
                    ctx.bot.edit_message_text.assert_awaited_once()
                    self.assertNotIn("temp_tp_price", ctx.user_data)
                    self.assertNotIn("temp_sl_price", ctx.user_data)
                    if fails_edit:
                        ctx.bot.delete_message.assert_awaited_once_with(chat_id=7, message_id=42)
                        ctx.bot.send_message.assert_awaited_once()
                        self.assertEqual(ctx.user_data["trade_message_id"], 55)
                    else:
                        ctx.bot.delete_message.assert_not_awaited()
                        ctx.bot.send_message.assert_not_awaited()
                        self.assertEqual(ctx.user_data["trade_message_id"], 42)

    async def test_cancel_never_replaces_menu_when_deletion_fails(self):
        for mode in ("market", "limit"):
            for result in (False, RuntimeError("network error")):
                ctx, update = self.make_context(mode, "buy"), text_update("/cancel")
                ctx.bot.edit_message_text.side_effect = RuntimeError("edit failed")
                if isinstance(result, Exception):
                    ctx.bot.delete_message.side_effect = result
                else:
                    ctx.bot.delete_message.return_value = result
                self.assertEqual(await trade_ui.cancel_conv(update, ctx), "AWAIT_TOKEN")
                ctx.bot.send_message.assert_awaited_once_with(
                    chat_id=7, text="❌ Could not restore the trade menu. Please try again."
                )
                self.assertEqual(ctx.user_data["trade_message_id"], 42)

    async def test_preview_toggle_during_trade_and_amount_selection(self):
        ctx, update = self.make_context("market", "buy"), callback("toggle_token_preview")
        ctx.user_data["token_image"] = "https://example.com/token.png"
        ctx.bot.send_photo.return_value = SimpleNamespace(message_id=99)
        ctx.bot.delete_message.return_value = True
        current = SimpleNamespace(token_preview=False)
        with patch.object(settings_handlers, "get_settings", new=AsyncMock(return_value=current)), \
                patch.object(settings_handlers, "update_setting", new=AsyncMock()) as save, \
                patch.object(settings_handlers, "settings_command", new=AsyncMock()):
            await settings_handlers.toggle_setting(update, ctx)
            save.assert_awaited_with(1, "token_preview", True)
            ctx.bot.send_photo.assert_awaited_once_with(chat_id=7, photo=ctx.user_data["token_image"])
            self.assertEqual(ctx.user_data["token_preview_message_id"], 99)
            with patch.object(trade_ui, "get_settings", new=AsyncMock(return_value=SimpleNamespace(token_preview=True))):
                await trade_ui.select_amount(callback("val_$20"), ctx)
            ctx.bot.send_photo.assert_awaited_once()
            current.token_preview = True
            await settings_handlers.toggle_setting(update, ctx)
            save.assert_awaited_with(1, "token_preview", False)
            ctx.bot.delete_message.assert_awaited_once_with(chat_id=7, message_id=99)
            self.assertNotIn("token_preview_message_id", ctx.user_data)
            ctx.bot.send_message.assert_not_awaited()

    async def test_preview_deletion_failure_keeps_tracking_and_does_not_duplicate(self):
        ctx, update = self.make_context("market", "buy"), callback("toggle_token_preview")
        ctx.user_data.update(
            token_image="https://example.com/token.png",
            token_preview_image="https://example.com/token.png",
            token_preview_message_id=99,
        )
        ctx.bot.delete_message.side_effect = RuntimeError("network error")
        with patch.object(settings_handlers, "get_settings", new=AsyncMock(
            return_value=SimpleNamespace(token_preview=True)
        )), patch.object(settings_handlers, "update_setting", new=AsyncMock()), \
                patch.object(settings_handlers, "settings_command", new=AsyncMock()):
            await settings_handlers.toggle_setting(update, ctx)
        self.assertEqual(ctx.user_data["token_preview_message_id"], 99)
        update.callback_query.message.reply_text.assert_awaited_once()
        ctx.bot.send_photo.assert_not_awaited()
        ctx.bot.send_message.assert_not_awaited()
        ctx.bot.delete_message.side_effect = None
        ctx.bot.delete_message.return_value = True
        await trade_ui.send_token_preview(update, ctx, enabled=False)
        self.assertNotIn("token_preview_message_id", ctx.user_data)

    async def test_failed_preview_cleanup_keeps_previous_trade_on_new_token(self):
        ctx, update = self.make_context("market", "buy"), text_update(str(Pubkey.new_unique()))
        ctx.user_data.update(token_preview_message_id=99, token_image="https://example.com/old.png")
        ctx.bot.delete_message.side_effect = RuntimeError("network error")
        with patch.object(trade_ui, "get_token_data", new=AsyncMock()) as token:
            await trade_ui.receive_token_address(update, ctx)
        token.assert_not_awaited()
        self.assertEqual(ctx.user_data["mint"], MINT)
        self.assertEqual(ctx.user_data["token_preview_message_id"], 99)
        ctx.bot.send_message.assert_not_awaited()
        ctx.bot.send_photo.assert_not_awaited()

    async def test_start_new_trade_retains_preview_tracking_on_deletion_failure(self):
        ctx, update = self.make_context("market", "buy"), callback("trade_menu")
        ctx.user_data.pop("trade_message_id")
        ctx.user_data.update(token_preview_message_id=99, token_image="https://example.com/old.png")
        ctx.bot.delete_message.side_effect = RuntimeError("network error")
        self.assertEqual(await trade_ui.trade_menu(update, ctx), ConversationHandler.END)
        self.assertEqual(ctx.user_data["token_preview_message_id"], 99)
        ctx.bot.send_photo.assert_not_awaited()
        update.callback_query.message.reply_text.assert_awaited_once()

    async def test_preview_off_cleans_tracked_image_after_leaving_trade(self):
        ctx, update = self.make_context("market", "buy"), callback("toggle_token_preview")
        ctx.user_data.pop("trade_message_id")
        ctx.user_data.update(token_preview_message_id=99, token_image="https://example.com/old.png")
        ctx.bot.delete_message.return_value = True
        with patch.object(settings_handlers, "get_settings", new=AsyncMock(
            return_value=SimpleNamespace(token_preview=True)
        )), patch.object(settings_handlers, "update_setting", new=AsyncMock()), \
                patch.object(settings_handlers, "settings_command", new=AsyncMock()):
            await settings_handlers.toggle_setting(update, ctx)
        ctx.bot.delete_message.assert_awaited_once_with(chat_id=7, message_id=99)
        self.assertNotIn("token_preview_message_id", ctx.user_data)

    async def test_preview_on_replaces_legacy_untyped_preview(self):
        ctx, update = self.make_context("market", "buy"), callback("toggle_token_preview")
        ctx.user_data.update(token_preview_message_id=99, token_image="https://example.com/new.png")
        ctx.bot.delete_message.return_value = True
        ctx.bot.send_photo.return_value = SimpleNamespace(message_id=100)
        with patch.object(settings_handlers, "get_settings", new=AsyncMock(
            return_value=SimpleNamespace(token_preview=False)
        )), patch.object(settings_handlers, "update_setting", new=AsyncMock()), \
                patch.object(settings_handlers, "settings_command", new=AsyncMock()):
            await settings_handlers.toggle_setting(update, ctx)
        ctx.bot.delete_message.assert_awaited_once_with(chat_id=7, message_id=99)
        ctx.bot.send_photo.assert_awaited_once_with(chat_id=7, photo=ctx.user_data["token_image"])
        self.assertEqual(ctx.user_data["token_preview_message_id"], 100)

    async def test_preview_toggle_racing_with_limit_refresh_uses_latest_image(self):
        ctx, refresh = self.make_context("limit", "buy"), callback()
        ctx.user_data["token_image"] = "https://example.com/old.png"
        toggle = callback("toggle_token_preview")
        token_started, release_token = asyncio.Event(), asyncio.Event()
        photo_started, release_photo = asyncio.Event(), asyncio.Event()
        state = SimpleNamespace(token_preview=False)
        async def token_data(*args, **kwargs):
            token_started.set()
            await release_token.wait()
            return dict(TOKEN, image="https://example.com/new.png")
        async def save_setting(user_id, key, value):
            state.token_preview = value
        async def send_photo(**kwargs):
            if not photo_started.is_set():
                photo_started.set()
                await release_photo.wait()
                return SimpleNamespace(message_id=99)
            return SimpleNamespace(message_id=100)
        ctx.bot.send_photo.side_effect = send_photo
        ctx.bot.delete_message.return_value = True
        with patch.object(trade_ui, "get_token_data", side_effect=token_data), \
                patch.object(trade_ui, "get_settings", new=AsyncMock(return_value=state)), \
                patch.object(settings_handlers, "get_settings", new=AsyncMock(return_value=state)), \
                patch.object(settings_handlers, "update_setting", side_effect=save_setting), \
                patch.object(settings_handlers, "settings_command", new=AsyncMock()):
            await trade_ui.refresh_limit_callback(refresh, ctx)
            await token_started.wait()
            toggle_task = asyncio.create_task(settings_handlers.toggle_setting(toggle, ctx))
            await photo_started.wait()
            release_token.set()
            release_photo.set()
            await asyncio.gather(toggle_task, *ctx.application.tasks)
            self.assertEqual(ctx.user_data["token_preview_image"], "https://example.com/new.png")
            self.assertEqual(ctx.user_data["token_preview_message_id"], 100)
            await settings_handlers.toggle_setting(toggle, ctx)
        self.assertNotIn("token_preview_message_id", ctx.user_data)
        self.assertEqual(ctx.bot.send_photo.await_count, 2)

    async def test_preview_off_wins_over_pending_limit_refresh(self):
        ctx, refresh = self.make_context("limit", "buy"), callback()
        ctx.user_data.update(token_image="old", token_preview_image="old", token_preview_message_id=99)
        started, release = asyncio.Event(), asyncio.Event()
        state = SimpleNamespace(token_preview=True)
        async def token_data(*args, **kwargs):
            started.set()
            await release.wait()
            return dict(TOKEN, image="new")
        async def save_setting(user_id, key, value):
            state.token_preview = value
        ctx.bot.delete_message.return_value = True
        with patch.object(trade_ui, "get_token_data", side_effect=token_data), \
                patch.object(trade_ui, "get_settings", new=AsyncMock(return_value=state)), \
                patch.object(settings_handlers, "get_settings", new=AsyncMock(return_value=state)), \
                patch.object(settings_handlers, "update_setting", side_effect=save_setting), \
                patch.object(settings_handlers, "settings_command", new=AsyncMock()):
            await trade_ui.refresh_limit_callback(refresh, ctx)
            await started.wait()
            await settings_handlers.toggle_setting(callback("toggle_token_preview"), ctx)
            release.set()
            await asyncio.gather(*ctx.application.tasks)
        ctx.bot.send_photo.assert_not_awaited()
        self.assertNotIn("token_preview_message_id", ctx.user_data)

    def test_price_formatting_preserves_digits_without_scientific_notation(self):
        self.assertEqual(trade_ui.format_price("1.234567890123e-9"), "$0.0₍₈₎1234567890123")
        self.assertEqual(trade_ui.format_price("0.00123456789"), "$0.00123456789")
        self.assertEqual(trade_ui.format_price("NaN"), "Unknown")


class MissingAccountTests(unittest.IsolatedAsyncioTestCase):
    async def test_balance_helpers_query_only_the_asset_associated_accounts(self):
        wallet = str(Keypair())
        owner = Keypair.from_base58_string(wallet).pubkey()
        mint = Pubkey.new_unique()
        usdc_ata = fund_manager.get_associated_token_address(
            owner, Pubkey.from_string(fund_manager.USDC_MINT)
        )
        token_ata = fund_manager.get_associated_token_address(owner, mint)
        client = MagicMock()
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=None)
        client.get_balance = AsyncMock(return_value=SimpleNamespace(value=0))
        client.get_token_account_balance = AsyncMock(return_value=SimpleNamespace(
            value=SimpleNamespace(
                amount="240000000", decimals=6, ui_amount=240.0,
                ui_amount_string="240",
            )
        ))

        with patch.object(fund_manager, "get_wallet", new=AsyncMock(return_value=wallet)), \
                patch.object(fund_manager, "AsyncClient", return_value=client), \
                patch.object(fund_manager, "get_pending_rewards", new=AsyncMock(return_value=0)):
            usdc = await fund_manager.get_balances(1, strict=True)
            client.get_token_account_balance.assert_awaited_once_with(usdc_ata)
            self.assertEqual(usdc["usdc_exact"], "240.000000")

            client.get_token_account_balance.reset_mock()
            client.get_token_account_balance.return_value = SimpleNamespace(
                value=SimpleNamespace(
                    amount="1234500000", decimals=9, ui_amount=1.2345
                )
            )
            token = await fund_manager.get_token_balance_info(
                1, str(mint), missing_as_zero=True
            )
            client.get_token_account_balance.assert_awaited_once_with(token_ata)
            self.assertEqual(token["raw_amount"], 1_234_500_000)
            self.assertEqual(token["decimals"], 9)

        client.get_token_accounts_by_owner.assert_not_called()

    async def test_missing_and_failed_accounts_across_dashboard_states(self):
        wallet = str(Keypair())
        mint = str(Pubkey.new_unique())
        client = MagicMock()
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=None)
        client.get_balance = AsyncMock(return_value=SimpleNamespace(value=0))
        client.get_account_info = AsyncMock()
        client.get_token_account_balance = AsyncMock()
        with patch.object(fund_manager, "get_wallet", new=AsyncMock(return_value=wallet)), \
                patch.object(fund_manager, "AsyncClient", return_value=client), \
                patch.object(fund_manager, "get_pending_rewards", new=AsyncMock(return_value=0)), \
                patch.object(trade_ui, "get_settings", new=AsyncMock(
                    return_value=SimpleNamespace(token_preview=False)
                )):
            for mode in ("market", "limit"):
                for side in ("buy", "sell"):
                    for account_state in ("missing", "network", "balance_error"):
                        with self.subTest(mode=mode, side=side, account_state=account_state):
                            client.get_account_info.reset_mock(side_effect=True, return_value=True)
                            client.get_token_account_balance.reset_mock(side_effect=True, return_value=True)
                            if account_state == "network":
                                client.get_token_account_balance.side_effect = TimeoutError("RPC timeout")
                            else:
                                client.get_account_info.return_value = SimpleNamespace(
                                    value=None if account_state == "missing" else object()
                                )
                                client.get_token_account_balance.side_effect = (
                                    RPCException(InvalidParamsMessage("Invalid param: could not find account"))
                                    if account_state == "missing" else RuntimeError("RPC failure")
                                )
                            ctx, update = context(side), callback()
                            ctx.user_data.update(trade_mode=mode, mint=mint, symbol="TOK")
                            show = trade_ui.show_market_ui if mode == "market" else trade_ui.show_limit_ui
                            await show(update, ctx)
                            text = update.callback_query.message.edit_text.await_args.kwargs["text"]
                            expected = ("Available Balance: $0.00" if side == "buy" else "SELL TOK Token: 0")
                            if account_state == "missing":
                                self.assertIn(expected, text)
                                client.get_account_info.assert_awaited_once()
                            else:
                                self.assertIn("Unavailable", text)
                                self.assertNotIn(expected, text)

    async def test_usdc_exact_amount_and_missing_vs_rpc_failure(self):
        wallet = str(Keypair())
        client = MagicMock()
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=None)
        client.get_balance = AsyncMock(return_value=SimpleNamespace(value=0))
        client.get_account_info = AsyncMock(return_value=SimpleNamespace(value=None))
        client.get_token_account_balance = AsyncMock(return_value=SimpleNamespace(
            value=SimpleNamespace(ui_amount=None, ui_amount_string="10000000000.123456",
                                  amount="10000000000123456", decimals=6)
        ))
        with patch.object(fund_manager, "get_wallet", new=AsyncMock(return_value=wallet)), \
                patch.object(fund_manager, "AsyncClient", return_value=client), \
                patch.object(fund_manager, "get_pending_rewards", new=AsyncMock(return_value=0)):
            balance = await fund_manager.get_balances(1, strict=True)
            self.assertEqual(balance["usdc_exact"], "10000000000.123456")
            client.get_account_info.assert_not_awaited()
            client.get_token_account_balance.return_value.value.ui_amount_string = None
            self.assertEqual((await fund_manager.get_balances(1, strict=True))["usdc_exact"], "10000000000.123456")
            client.get_token_account_balance.return_value.value.amount = None
            client.get_token_account_balance.return_value.value.ui_amount_string = "123.456789"
            self.assertEqual((await fund_manager.get_balances(1, strict=True))["usdc_exact"], "123.456789")
            client.get_token_account_balance.return_value.value.ui_amount_string = None
            with self.assertRaises(ValueError):
                await fund_manager.get_balances(1, strict=True)
            client.get_token_account_balance.return_value.value.amount = "bad"
            with self.assertRaises(ValueError):
                await fund_manager.get_balances(1, strict=True)
            client.get_token_account_balance.return_value.value = None
            with self.assertRaises(ValueError):
                await fund_manager.get_balances(1, strict=True)
            client.get_token_account_balance.side_effect = RuntimeError("RPC unavailable")
            with self.assertRaises(RuntimeError):
                await fund_manager.get_balances(1, strict=True)
            client.get_account_info.assert_not_awaited()

    async def test_limit_refresh_shows_missing_accounts_as_zero(self):
        wallet = str(Keypair())
        mint = str(Pubkey.new_unique())
        client = MagicMock()
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=None)
        client.get_balance = AsyncMock(return_value=SimpleNamespace(value=0))
        client.get_account_info = AsyncMock(return_value=SimpleNamespace(value=None))
        client.get_token_account_balance = AsyncMock(
            side_effect=RPCException(InvalidParamsMessage("Invalid param: could not find account"))
        )
        with patch.object(fund_manager, "get_wallet", new=AsyncMock(return_value=wallet)), \
                patch.object(fund_manager, "AsyncClient", return_value=client), \
                patch.object(fund_manager, "get_pending_rewards", new=AsyncMock(return_value=0)), \
                patch.object(trade_ui, "get_token_data", new=AsyncMock(return_value=TOKEN)):
            for side in ("buy", "sell"):
                ctx, update = context(side), callback()
                ctx.user_data["mint"] = mint
                await trade_ui.refresh_limit_callback(update, ctx)
                await asyncio.gather(*ctx.application.tasks)
                text = update.callback_query.message.edit_text.await_args.kwargs["text"]
                self.assertIn("Available Balance: $0.00" if side == "buy" else "SELL TOK Token: 0", text)
                self.assertNotIn("Could not refresh", text)
                ctx.bot.send_message.assert_not_awaited()
        self.assertGreater(client.get_token_account_balance.await_count, 0)


if __name__ == "__main__":
    unittest.main()
