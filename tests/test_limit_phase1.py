import asyncio
import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import aiosqlite
from telegram import Bot, Update
from telegram.ext import Application, ConversationHandler
from solders.keypair import Keypair
from solders.pubkey import Pubkey

import fund_manager
import limit_order
import limit_order_handlers
import main
import price_feed
import trade_ui


BALANCE = {"success": True, "raw_amount": 15_000_000, "decimals": 6, "ui_amount": 15.0}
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
            "mint": "test-mint", "side": side, "trade_mode": "limit",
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
        effective_user=query.from_user, effective_chat=SimpleNamespace(id=chat_id),
    )


def text_update(text):
    message = SimpleNamespace(text=text, delete=AsyncMock(), reply_text=AsyncMock())
    return SimpleNamespace(
        callback_query=None, message=message, effective_message=message,
        effective_user=SimpleNamespace(id=1), effective_chat=SimpleNamespace(id=7),
    )


class LimitUIAsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_sell_menu_shows_quantity_and_entry_routes(self):
        ctx, update = context(), callback()
        self.assertEqual(await trade_ui.show_limit_ui(update, ctx), "AWAIT_TOKEN")
        rows = update.callback_query.message.edit_text.await_args.kwargs["reply_markup"].inline_keyboard
        callbacks = [button.callback_data for row in rows for button in row]
        self.assertIn("edit_limit_sell_amount", callbacks)
        self.assertIn("edit_entry_mcap", callbacks)
        self.assertIn("refresh_ui", callbacks)

    async def test_quantity_balance_and_retry(self):
        ctx = context()
        with patch.object(trade_ui, "get_token_balance_info", new=AsyncMock(return_value=BALANCE)):
            start = callback("edit_limit_sell_amount")
            self.assertEqual(await trade_ui.limit_sell_amount_start(start, ctx), "AWAIT_LIMIT_SELL_AMOUNT")
            start.callback_query.answer.assert_awaited_once()
            self.assertIn("15.000000", start.callback_query.message.reply_text.await_args.args[0])
            for value in ("0", "-1", "NaN", "inf", "1e2", "1,2", "15.000001", "0.0000001"):
                with self.subTest(value=value):
                    self.assertEqual(
                        await trade_ui.limit_sell_amount_save(text_update(value), ctx),
                        "AWAIT_LIMIT_SELL_AMOUNT",
                    )
                    self.assertNotIn("limit_sell_amount_raw", ctx.user_data)
            with patch.object(trade_ui, "refresh_ui", new=AsyncMock(return_value="AWAIT_TOKEN")):
                self.assertEqual(
                    await trade_ui.limit_sell_amount_save(text_update("12.345678"), ctx), "AWAIT_TOKEN"
                )
            self.assertEqual(ctx.user_data["limit_sell_amount_raw"], 12_345_678)
            self.assertEqual(ctx.user_data["limit_sell_amount_ui"], "12.345678")
            self.assertEqual(ctx.user_data["limit_sell_amount_mint"], "test-mint")
            self.assertNotIn("limit_sell_amount_pending", ctx.user_data)

    async def test_quantity_uses_nine_decimals_and_rejects_excess_precision(self):
        ctx = context()
        balance = {"success": True, "raw_amount": 50_000_000_000, "decimals": 9}
        with patch.object(trade_ui, "get_token_balance_info", new=AsyncMock(return_value=balance)), \
                patch.object(trade_ui, "refresh_ui", new=AsyncMock(return_value="AWAIT_TOKEN")):
            self.assertEqual(
                await trade_ui.limit_sell_amount_save(text_update("1.2345678911"), ctx),
                "AWAIT_LIMIT_SELL_AMOUNT",
            )
            self.assertNotIn("limit_sell_amount_raw", ctx.user_data)
            self.assertEqual(
                await trade_ui.limit_sell_amount_save(text_update("1.234567891"), ctx),
                "AWAIT_TOKEN",
            )
        self.assertEqual(ctx.user_data["limit_sell_amount_raw"], 1_234_567_891)
        self.assertEqual(ctx.user_data["limit_sell_amount_decimals"], 9)

    async def test_missing_mint_does_not_call_balance_helper(self):
        ctx = context()
        ctx.user_data.pop("mint")
        with patch.object(trade_ui, "get_token_balance_info", new=AsyncMock()) as balance:
            self.assertEqual(
                await trade_ui.limit_sell_amount_save(text_update("1"), ctx), "AWAIT_TOKEN"
            )
        balance.assert_not_awaited()

    async def test_actual_balance_helper_returns_raw_units_and_decimals(self):
        wallet = str(Keypair())
        mint = str(Pubkey.new_unique())
        client = MagicMock()
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=None)
        client.get_token_account_balance = AsyncMock(return_value=SimpleNamespace(
            value=SimpleNamespace(amount="12345678", decimals=6, ui_amount=12.345678)
        ))
        with patch.object(fund_manager, "get_wallet", new=AsyncMock(return_value=wallet)), \
                patch.object(fund_manager, "AsyncClient", return_value=client):
            info = await fund_manager.get_token_balance_info(1, mint)
        self.assertEqual(info["raw_amount"], 12_345_678)
        self.assertEqual(info["decimals"], 6)

    async def test_balance_strict_mode_exposes_rpc_error(self):
        wallet = str(Keypair())
        client = MagicMock()
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=None)
        client.get_balance = AsyncMock(return_value=SimpleNamespace(value=0))
        client.get_token_account_balance = AsyncMock(side_effect=RuntimeError("RPC unavailable"))
        with patch.object(fund_manager, "get_wallet", new=AsyncMock(return_value=wallet)), \
                patch.object(fund_manager, "AsyncClient", return_value=client), \
                patch.object(fund_manager, "get_pending_rewards", new=AsyncMock(return_value=0)):
            self.assertEqual((await fund_manager.get_balances(1))["usdc"], 0)
            with self.assertRaises(RuntimeError):
                await fund_manager.get_balances(1, strict=True)

    async def test_token_feed_strict_mode_exposes_api_error(self):
        session = MagicMock()
        session.__aenter__ = AsyncMock(return_value=session)
        session.__aexit__ = AsyncMock(return_value=None)
        request = MagicMock()
        request.__aenter__ = AsyncMock(return_value=SimpleNamespace(status=503))
        request.__aexit__ = AsyncMock(return_value=None)
        session.get.return_value = request
        with patch.object(price_feed.aiohttp, "ClientSession", return_value=session):
            self.assertEqual((await price_feed.get_token_data("mint"))["mcap"], 0)
            with self.assertRaises(ValueError):
                await price_feed.get_token_data("mint", raise_on_error=True)

    async def test_quantity_balance_failure_and_timeout_allow_retry(self):
        ctx = context()
        with patch.object(trade_ui, "get_token_balance_info", new=AsyncMock(return_value={"success": False})):
            self.assertEqual(
                await trade_ui.limit_sell_amount_start(callback("edit_limit_sell_amount"), ctx), "AWAIT_TOKEN"
            )
            self.assertEqual(
                await trade_ui.limit_sell_amount_save(text_update("1"), ctx), "AWAIT_LIMIT_SELL_AMOUNT"
            )

        async def slow(*args):
            await asyncio.sleep(1)

        with patch.object(trade_ui, "BALANCE_TIMEOUT", 0.001), \
                patch.object(trade_ui, "get_token_balance_info", side_effect=slow):
            self.assertFalse((await trade_ui.read_token_balance(1, "mint"))["success"])

    async def test_entry_mcap_route_and_invalid_retry(self):
        ctx = context()
        start = callback("edit_entry_mcap")
        self.assertEqual(await trade_ui.edit_entry_mcap_start(start, ctx), "AWAIT_ENTRY_MCAP")
        start.callback_query.answer.assert_awaited_once()
        self.assertEqual(
            await trade_ui.edit_entry_mcap_save(text_update("bad"), ctx), "AWAIT_ENTRY_MCAP"
        )
        with patch.object(trade_ui, "refresh_ui", new=AsyncMock(return_value="AWAIT_TOKEN")):
            self.assertEqual(await trade_ui.edit_entry_mcap_save(text_update("40.15"), ctx), "AWAIT_TOKEN")
        self.assertEqual(ctx.user_data["entry_mcap_value"], 40150)

    async def test_confirm_requires_values_and_preserves_menu(self):
        ctx = context()
        update = callback("confirm_limit")
        ctx.user_data.pop("entry_mcap_value")
        self.assertEqual(await trade_ui.confirm_limit(update, ctx), "AWAIT_TOKEN")
        update.callback_query.edit_message_text.assert_not_awaited()
        ctx.user_data["entry_mcap_value"] = 30000
        self.assertEqual(await trade_ui.confirm_limit(callback("confirm_limit"), ctx), "AWAIT_TOKEN")

    async def test_confirm_blocks_changed_balance_and_decimals(self):
        ctx = context()
        ctx.user_data.update(
            limit_sell_amount_raw=12_345_678, limit_sell_amount_mint="test-mint",
            limit_sell_amount_decimals=6,
        )
        for info in (dict(BALANCE, raw_amount=1), dict(BALANCE, decimals=5), {"success": False}):
            with self.subTest(info=info), \
                    patch.object(trade_ui, "get_token_balance_info", new=AsyncMock(return_value=info)), \
                    patch.object(trade_ui, "create_limit_order", new=AsyncMock()) as create:
                self.assertEqual(await trade_ui.confirm_limit(callback("confirm_limit"), ctx), "AWAIT_TOKEN")
                create.assert_not_awaited()
        ctx.user_data["limit_sell_amount_pending"] = True
        with patch.object(trade_ui, "create_limit_order", new=AsyncMock()) as create:
            self.assertEqual(await trade_ui.confirm_limit(callback("confirm_limit"), ctx), "AWAIT_TOKEN")
            create.assert_not_awaited()

    async def test_refresh_buy_and_sell_preserves_inputs(self):
        for side in ("buy", "sell"):
            with self.subTest(side=side):
                ctx, update = context(side), callback()
                ctx.user_data.update(limit_sell_amount_ui="1.25", limit_sell_amount_raw=1_250_000)
                with patch.object(trade_ui, "get_token_data", new=AsyncMock(return_value=TOKEN)), \
                        patch.object(trade_ui, "get_balances", new=AsyncMock(return_value={"usdc": 12.5})), \
                        patch.object(trade_ui, "get_token_balance_info", new=AsyncMock(return_value=BALANCE)):
                    self.assertIsNone(await trade_ui.refresh_limit_callback(update, ctx))
                    await asyncio.gather(*ctx.application.tasks)
                update.callback_query.answer.assert_awaited_once()
                update.callback_query.message.edit_text.assert_awaited_once()
                ctx.bot.send_message.assert_not_awaited()
                self.assertEqual(ctx.user_data["side"], side)
                self.assertEqual(ctx.user_data["trade_mode"], "limit")
                self.assertEqual(ctx.user_data["mint"], "test-mint")
                self.assertEqual(ctx.user_data["entry_mcap_value"], 30000)
                self.assertEqual(ctx.user_data["limit_sell_amount_raw"], 1_250_000)
                self.assertEqual(ctx.user_data["tps"][0]["pct"], "+20%")
                self.assertEqual(ctx.user_data["sl"], "-10%")
                self.assertEqual(ctx.user_data["mcap"], 25000)
                self.assertEqual(ctx.user_data["balance_text"], "$12.50")
                if side == "sell":
                    self.assertEqual(ctx.user_data["limit_sell_balance"], "15.000000")

    async def test_refresh_errors_and_unchanged_message(self):
        ctx, update = context(), callback()
        update.callback_query.message.edit_text.side_effect = Exception("Message is not modified")
        with patch.object(trade_ui, "get_token_data", new=AsyncMock(side_effect=TimeoutError("API"))), \
                patch.object(trade_ui, "get_balances", new=AsyncMock(side_effect=TimeoutError("RPC"))), \
                patch.object(trade_ui, "get_token_balance_info", new=AsyncMock(return_value={"success": False})):
            await trade_ui.refresh_limit_callback(update, ctx)
            await asyncio.gather(*ctx.application.tasks)
        self.assertIn("token data", ctx.user_data["limit_refresh_error"])
        self.assertIn("USDC balance", ctx.user_data["limit_refresh_error"])
        self.assertIn("token balance", ctx.user_data["limit_refresh_error"])
        update.callback_query.answer.assert_awaited_once()
        ctx.bot.send_message.assert_not_awaited()

    async def test_refresh_updates_existing_preview_without_replacing_it(self):
        ctx, update = context("buy"), callback()
        ctx.user_data["token_preview_message_id"] = 55
        settings = SimpleNamespace(token_preview=False)
        with patch.object(trade_ui, "get_token_data", new=AsyncMock(return_value=TOKEN)), \
                patch.object(trade_ui, "get_balances", new=AsyncMock(return_value={"usdc": 1})), \
                patch.object(trade_ui, "get_settings", new=AsyncMock(return_value=settings)):
            await trade_ui.refresh_limit_callback(update, ctx)
            await asyncio.gather(*ctx.application.tasks)
        ctx.bot.edit_message_text.assert_awaited_once()
        self.assertEqual(ctx.bot.edit_message_text.await_args.kwargs["message_id"], 55)
        ctx.bot.delete_message.assert_not_awaited()
        ctx.bot.send_message.assert_not_awaited()

    async def test_stale_refresh_callback_does_not_update_current_menu(self):
        ctx, update = context("buy"), callback(message_id=41)
        with patch.object(trade_ui, "get_token_data", new=AsyncMock()) as token_data, \
                patch.object(trade_ui, "get_balances", new=AsyncMock()) as balances:
            self.assertIsNone(await trade_ui.refresh_limit_callback(update, ctx))

        update.callback_query.answer.assert_awaited_once()
        token_data.assert_not_awaited()
        balances.assert_not_awaited()
        self.assertEqual(ctx.application.tasks, [])
        update.callback_query.message.edit_text.assert_not_awaited()
        ctx.bot.send_message.assert_not_awaited()

    async def test_concurrent_refreshes_are_isolated_by_user(self):
        first_ctx, second_ctx = context("buy"), context("buy")
        second_ctx.user_data.update(
            mint="second-mint", trade_message_id=84, trade_chat_id=8
        )
        first_update = callback(user_id=1, chat_id=7, message_id=42)
        second_update = callback(user_id=2, chat_id=8, message_id=84)
        started = set()
        both_started = asyncio.Event()
        release = asyncio.Event()

        async def get_token(mint, **kwargs):
            started.add(mint)
            if len(started) == 2:
                both_started.set()
            await release.wait()
            return dict(TOKEN, mcap=111 if mint == "test-mint" else 222)

        async def get_balance(user_id, **kwargs):
            return {"usdc": 11 if user_id == 1 else 22}

        with patch.object(trade_ui, "get_token_data", side_effect=get_token), \
                patch.object(trade_ui, "get_balances", side_effect=get_balance):
            await trade_ui.refresh_limit_callback(first_update, first_ctx)
            await trade_ui.refresh_limit_callback(second_update, second_ctx)
            await asyncio.wait_for(both_started.wait(), timeout=1)
            self.assertFalse(first_ctx.application.tasks[0].done())
            self.assertFalse(second_ctx.application.tasks[0].done())
            release.set()
            await asyncio.gather(
                *first_ctx.application.tasks, *second_ctx.application.tasks
            )

        self.assertEqual(first_ctx.user_data["mcap"], 111)
        self.assertEqual(second_ctx.user_data["mcap"], 222)
        self.assertEqual(first_ctx.user_data["balance_text"], "$11.00")
        self.assertEqual(second_ctx.user_data["balance_text"], "$22.00")
        first_update.callback_query.message.edit_text.assert_awaited_once()
        second_update.callback_query.message.edit_text.assert_awaited_once()
        self.assertIn(
            "$11.00",
            first_update.callback_query.message.edit_text.await_args.kwargs["text"],
        )
        self.assertIn(
            "$22.00",
            second_update.callback_query.message.edit_text.await_args.kwargs["text"],
        )

    async def test_repeated_refresh_and_navigation_during_pending_refresh(self):
        ctx, first, second = context(), callback(), callback()
        started, release = asyncio.Event(), asyncio.Event()

        async def slow_token(*args, **kwargs):
            started.set()
            await release.wait()
            return TOKEN

        with patch.object(trade_ui, "get_token_data", side_effect=slow_token) as fetch, \
                patch.object(trade_ui, "get_balances", new=AsyncMock(return_value={"usdc": 1})), \
                patch.object(trade_ui, "get_token_balance_info", new=AsyncMock(return_value=BALANCE)):
            pending = asyncio.create_task(trade_ui.refresh_limit_callback(first, ctx))
            await started.wait()
            self.assertTrue(pending.done())
            self.assertEqual(len(ctx.application.tasks), 1)
            self.assertFalse(ctx.application.tasks[0].done())
            await trade_ui.refresh_limit_callback(second, ctx)
            back = callback("back")
            await main.back_to_menu(back, ctx)
            release.set()
            await pending
            results = await asyncio.gather(*ctx.application.tasks, return_exceptions=True)
        fetch.assert_awaited_once()
        self.assertTrue(any(isinstance(result, asyncio.CancelledError) for result in results))
        first.callback_query.answer.assert_awaited_once()
        second.callback_query.answer.assert_awaited_once()
        first.callback_query.message.edit_text.assert_not_awaited()
        ctx.bot.send_message.assert_not_awaited()

    async def test_pending_refresh_does_not_restore_confirmed_order_menu(self):
        ctx, refresh, confirm = context(), callback(), callback("confirm_limit")
        ctx.user_data.update(
            limit_sell_amount_raw=1_000_000, limit_sell_amount_ui="1",
            limit_sell_amount_mint="test-mint", limit_sell_amount_decimals=6,
        )
        started, release = asyncio.Event(), asyncio.Event()

        async def slow_token(*args, **kwargs):
            started.set()
            await release.wait()
            return TOKEN

        with patch.object(trade_ui, "get_token_data", side_effect=slow_token), \
                patch.object(trade_ui, "get_balances", new=AsyncMock(return_value={"usdc": 1})), \
                patch.object(trade_ui, "get_token_balance_info", new=AsyncMock(return_value=BALANCE)), \
                patch.object(trade_ui, "create_limit_order", new=AsyncMock(return_value={"success": True})):
            await trade_ui.refresh_limit_callback(refresh, ctx)
            await started.wait()
            self.assertEqual(await trade_ui.confirm_limit(confirm, ctx), ConversationHandler.END)
            release.set()
            results = await asyncio.gather(*ctx.application.tasks, return_exceptions=True)
        self.assertTrue(any(isinstance(result, asyncio.CancelledError) for result in results))
        refresh.callback_query.message.edit_text.assert_not_awaited()


class LimitDatabaseTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.temp.name, "test.db")
        self.db_patch = patch.object(limit_order, "DB_PATH", self.db)
        self.db_patch.start()
        await limit_order.init_limit_db()

    async def asyncTearDown(self):
        self.db_patch.stop()
        self.temp.cleanup()

    async def test_confirmation_idempotency_and_execution_quantity(self):
        ctx, update = context(), callback("confirm_limit")
        ctx.user_data.update(
            limit_sell_amount_raw=12_345_678, limit_sell_amount_ui="12.345678",
            limit_sell_amount_mint="test-mint", limit_sell_amount_decimals=6,
        )
        with patch.object(trade_ui, "get_token_balance_info", new=AsyncMock(return_value=BALANCE)):
            self.assertEqual(await trade_ui.confirm_limit(update, ctx), ConversationHandler.END)
            self.assertIn("not executed", update.callback_query.edit_message_text.await_args.args[0])
            self.assertEqual(
                await trade_ui.confirm_limit(callback("confirm_limit"), ctx), ConversationHandler.END
            )
        async with aiosqlite.connect(self.db) as db:
            async with db.execute(
                "SELECT amount_tokens, status, tp_data, sl_price, sl_token_pct FROM limit_orders"
            ) as cursor:
                self.assertEqual(
                    await cursor.fetchall(),
                    [(12_345_678, "active", '[{"pct": "+20%", "token": "50%"}]', "-10%", "100%")],
                )
        sell = AsyncMock(return_value={"success": True, "signature": "test-signature"})
        with patch.object(limit_order, "get_token_data", new=AsyncMock(return_value={"mcap": 40000})), \
                patch.object(limit_order, "get_token_balance_info", new=AsyncMock(return_value=BALANCE)), \
                patch.object(limit_order, "sell_to_usdc", new=sell), \
                patch.object(limit_order, "notify", new=AsyncMock()):
            await limit_order.limit_engine._check_all()
            await limit_order.limit_engine._check_all()
        sell.assert_awaited_once_with(user_id=1, token_mint="test-mint", amount_tokens=12_345_678)
        async with aiosqlite.connect(self.db) as db:
            async with db.execute("SELECT status, tx_signature FROM limit_orders") as cursor:
                self.assertEqual(await cursor.fetchone(), ("submitted", "test-signature"))

    async def test_engine_skips_sell_when_balance_falls_below_saved_quantity(self):
        await limit_order.create_limit_order(
            user_id=1, side="sell", token_mint="test-mint", token_symbol="TOK",
            entry_mcap=30_000, amount_tokens=12_345_678, request_id="low-balance",
        )
        balance = AsyncMock(return_value={
            "success": True, "raw_amount": 12_345_677, "decimals": 6,
        })
        sell = AsyncMock(return_value={"success": True, "signature": "should-not-submit"})
        with patch.object(limit_order, "get_token_data", new=AsyncMock(return_value={"mcap": 40_000})), \
                patch.object(limit_order, "get_token_balance_info", balance, create=True), \
                patch.object(limit_order, "sell_to_usdc", sell), \
                patch.object(limit_order, "notify", new=AsyncMock()):
            await limit_order.limit_engine._check_all()

        balance.assert_awaited_once_with(1, "test-mint")
        sell.assert_not_awaited()
        async with aiosqlite.connect(self.db) as db:
            async with db.execute(
                "SELECT status, error_msg FROM limit_orders WHERE request_id = 'low-balance'"
            ) as cursor:
                status, error = await cursor.fetchone()
        self.assertEqual(status, "needs_review")
        self.assertIn("balance", error.lower())

    async def test_engine_marks_balance_lookup_failures_needs_review_without_selling(self):
        scenarios = (
            ("failed-lookup", AsyncMock(return_value={"success": False, "error": "RPC failure"})),
            ("raised-lookup", AsyncMock(side_effect=RuntimeError("RPC failure"))),
        )
        for request_id, balance_lookup in scenarios:
            with self.subTest(request_id=request_id):
                await limit_order.create_limit_order(
                    user_id=1, side="sell", token_mint="test-mint", token_symbol="TOK",
                    entry_mcap=30_000, amount_tokens=12_345_678, request_id=request_id,
                )
                sell = AsyncMock(return_value={"success": True, "signature": "must-not-submit"})
                with patch.object(limit_order, "get_token_data",
                                  new=AsyncMock(return_value={"mcap": 40_000})), \
                        patch.object(limit_order, "get_token_balance_info", balance_lookup), \
                        patch.object(limit_order, "sell_to_usdc", sell), \
                        patch.object(limit_order, "notify", new=AsyncMock()):
                    await limit_order.limit_engine._check_all()

                balance_lookup.assert_awaited_once_with(1, "test-mint")
                sell.assert_not_awaited()
                async with aiosqlite.connect(self.db) as db:
                    async with db.execute(
                        "SELECT status FROM limit_orders WHERE request_id = ?", (request_id,)
                    ) as cursor:
                        self.assertEqual(await cursor.fetchone(), ("needs_review",))

    async def test_needs_review_order_is_not_rechecked_next_engine_cycle(self):
        await limit_order.create_limit_order(
            user_id=1, side="sell", token_mint="test-mint", token_symbol="TOK",
            entry_mcap=30_000, amount_tokens=12_345_678, request_id="no-retry",
        )
        token_data = AsyncMock(return_value={"mcap": 40_000})
        balance = AsyncMock(return_value={"success": False, "error": "RPC failure"})
        sell = AsyncMock(return_value={"success": True, "signature": "must-not-submit"})
        with patch.object(limit_order, "get_token_data", token_data), \
                patch.object(limit_order, "get_token_balance_info", balance), \
                patch.object(limit_order, "sell_to_usdc", sell), \
                patch.object(limit_order, "notify", new=AsyncMock()):
            await limit_order.limit_engine._check_all()
            await limit_order.limit_engine._check_all()

        token_data.assert_awaited_once_with("test-mint")
        balance.assert_awaited_once_with(1, "test-mint")
        sell.assert_not_awaited()
        async with aiosqlite.connect(self.db) as db:
            async with db.execute(
                "SELECT status FROM limit_orders WHERE request_id = 'no-retry'"
            ) as cursor:
                self.assertEqual(await cursor.fetchone(), ("needs_review",))

    async def test_orders_interface_lists_needs_review_with_status(self):
        await limit_order.create_limit_order(
            user_id=1, side="sell", token_mint="test-mint", token_symbol="TOK",
            entry_mcap=30_000, amount_tokens=12_345_678, request_id="visible-review",
        )
        async with aiosqlite.connect(self.db) as db:
            await db.execute(
                "UPDATE limit_orders SET status = 'needs_review' WHERE request_id = ?",
                ("visible-review",),
            )
            await db.commit()

        query = SimpleNamespace(
            from_user=SimpleNamespace(id=1),
            answer=AsyncMock(),
            edit_message_text=AsyncMock(),
        )
        update = SimpleNamespace(callback_query=query)
        with patch.object(limit_order_handlers, "DB_PATH", self.db):
            await limit_order_handlers.limits_command(update, SimpleNamespace())

        query.answer.assert_awaited_once()
        displayed_text = query.edit_message_text.await_args.args[0]
        self.assertIn("#1 SELL TOK", displayed_text)
        self.assertIn("Status: needs_review", displayed_text)

    async def test_concurrent_confirmation_only_creates_once(self):
        ctx, first, second = context(), callback("confirm_limit"), callback("confirm_limit")
        ctx.user_data.update(
            limit_sell_amount_raw=1_000_000, limit_sell_amount_ui="1",
            limit_sell_amount_mint="test-mint", limit_sell_amount_decimals=6,
        )
        started, release = asyncio.Event(), asyncio.Event()

        async def create(**kwargs):
            started.set()
            await release.wait()
            return {"success": True}

        with patch.object(trade_ui, "get_token_balance_info", new=AsyncMock(return_value=BALANCE)), \
                patch.object(trade_ui, "create_limit_order", side_effect=create) as create_order:
            pending = asyncio.create_task(trade_ui.confirm_limit(first, ctx))
            await started.wait()
            self.assertIsNone(await trade_ui.confirm_limit(second, ctx))
            release.set()
            self.assertEqual(await pending, ConversationHandler.END)
        create_order.assert_awaited_once()
        first.callback_query.answer.assert_awaited_once()
        second.callback_query.answer.assert_awaited_once()

    async def test_concurrent_duplicate_creations_are_atomic(self):
        values = dict(user_id=1, side="sell", token_mint="mint", token_symbol="T",
                      entry_mcap=1000, amount_tokens=123, request_id="same-request")
        results = await asyncio.gather(
            limit_order.create_limit_order(**values), limit_order.create_limit_order(**values)
        )
        self.assertEqual(sorted(result["already_created"] for result in results), [False, True])
        async with aiosqlite.connect(self.db) as db:
            async with db.execute("SELECT count(*) FROM limit_orders") as cursor:
                self.assertEqual((await cursor.fetchone())[0], 1)

    async def test_retry_after_confirmation_message_failure_does_not_duplicate(self):
        ctx, update = context(), callback("confirm_limit")
        ctx.user_data.update(
            limit_sell_amount_raw=1_000_000, limit_sell_amount_ui="1",
            limit_sell_amount_mint="test-mint", limit_sell_amount_decimals=6,
        )
        update.callback_query.edit_message_text.side_effect = RuntimeError("Telegram unavailable")
        with patch.object(trade_ui, "get_token_balance_info", new=AsyncMock(return_value=BALANCE)):
            self.assertEqual(await trade_ui.confirm_limit(update, ctx), "AWAIT_TOKEN")
            retry = callback("confirm_limit")
            self.assertEqual(await trade_ui.confirm_limit(retry, ctx), ConversationHandler.END)
        self.assertIn("already created", retry.callback_query.edit_message_text.await_args.args[0])
        async with aiosqlite.connect(self.db) as db:
            async with db.execute("SELECT COUNT(*) FROM limit_orders") as cursor:
                self.assertEqual((await cursor.fetchone())[0], 1)

    async def test_new_order_after_success_gets_new_request_id(self):
        ctx = context()
        ctx.user_data.update(
            limit_sell_amount_raw=1_000_000, limit_sell_amount_ui="1",
            limit_sell_amount_mint="test-mint", limit_sell_amount_decimals=6,
        )
        with patch.object(trade_ui, "get_token_balance_info", new=AsyncMock(return_value=BALANCE)):
            self.assertEqual(
                await trade_ui.confirm_limit(callback("confirm_limit"), ctx), ConversationHandler.END
            )
            first_id = ctx.user_data["limit_order_request_id"]

            await trade_ui.trade_menu(callback("trade_menu"), ctx)
            ctx.user_data.update(
                mint="test-mint", symbol="TOK", side="sell", trade_mode="limit",
                entry_mcap="30.00K", entry_mcap_value=30000,
                limit_sell_amount_raw=2_000_000, limit_sell_amount_ui="2",
                limit_sell_amount_mint="test-mint", limit_sell_amount_decimals=6,
            )
            self.assertEqual(
                await trade_ui.confirm_limit(callback("confirm_limit"), ctx), ConversationHandler.END
            )
        self.assertNotEqual(ctx.user_data["limit_order_request_id"], first_id)
        async with aiosqlite.connect(self.db) as db:
            async with db.execute("SELECT request_id, amount_tokens FROM limit_orders ORDER BY id") as cursor:
                rows = await cursor.fetchall()
        self.assertEqual(len(rows), 2)
        self.assertNotEqual(rows[0][0], rows[1][0])
        self.assertEqual([row[1] for row in rows], [1_000_000, 2_000_000])

    async def test_existing_orders_survive_idempotency_migration(self):
        legacy = os.path.join(self.temp.name, "legacy.db")
        async with aiosqlite.connect(legacy) as db:
            await db.execute("""
                CREATE TABLE limit_orders (
                    id INTEGER PRIMARY KEY, user_id INTEGER, side TEXT,
                    token_mint TEXT, token_symbol TEXT, amount_usdc REAL,
                    amount_tokens INTEGER, limit_price_usd REAL, status TEXT,
                    tx_signature TEXT, error_msg TEXT, expires_at TEXT, created_at TEXT
                )
            """)
            await db.execute("""
                INSERT INTO limit_orders (id, user_id, side, amount_tokens, status, created_at)
                VALUES (1, 1, 'sell', 123, 'active', '2026-01-01')
            """)
            await db.commit()
        with patch.object(limit_order, "DB_PATH", legacy):
            await limit_order.init_limit_db()
            await limit_order.init_limit_db()
        async with aiosqlite.connect(legacy) as db:
            async with db.execute("SELECT amount_tokens, status, request_id FROM limit_orders") as cursor:
                self.assertEqual(await cursor.fetchone(), (123, "active", None))


class ConversationRoutingTests(unittest.TestCase):
    def test_limit_callbacks_and_text_handlers_in_all_trade_states(self):
        handlers = []
        original_add = Application.add_handler

        def capture(app, handler, *args, **kwargs):
            handlers.append(handler)
            return original_add(app, handler, *args, **kwargs)

        with patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "123456:TEST"}), \
                patch.object(Application, "add_handler", new=capture), \
                patch.object(Application, "run_polling"), patch.object(main.threading.Thread, "start"):
            main.main()
        trade = next(h for h in handlers if isinstance(h, ConversationHandler)
                     and "AWAIT_LIMIT_SELL_AMOUNT" in h.states)
        bot = Bot("123456:TEST")

        def update_for(data=None, text=None):
            message = {"message_id": 42, "date": 1, "chat": {"id": 7, "type": "private"},
                       "from": {"id": 1, "is_bot": False, "first_name": "T"}}
            if text is not None:
                message["text"] = text
                return Update.de_json({"update_id": 1, "message": message}, bot)
            return Update.de_json({"update_id": 1, "callback_query": {
                "id": "q", "from": message["from"], "chat_instance": "c",
                "message": message, "data": data,
            }}, bot)

        callbacks = {
            "refresh_ui": trade_ui.refresh_limit_callback,
            "edit_limit_sell_amount": trade_ui.limit_sell_amount_start,
            "edit_entry_mcap": trade_ui.edit_entry_mcap_start,
            "side_buy": trade_ui.toggle_side,
            "side_sell": trade_ui.toggle_side,
            "switch_mode_limit": trade_ui.switch_mode,
            "back_to_trade": trade_ui.back_to_trade,
        }
        for state in trade.states:
            for callback_data, expected in callbacks.items():
                with self.subTest(state=state, callback=callback_data):
                    trade._conversations[(7, 1)] = state
                    match = trade.check_update(update_for(data=callback_data))
                    self.assertIsNotNone(match)
                    self.assertIsNot(match, False)
                    self.assertIs(match[2].callback, expected)
        for state, expected in (("AWAIT_LIMIT_SELL_AMOUNT", trade_ui.limit_sell_amount_save),
                                ("AWAIT_ENTRY_MCAP", trade_ui.edit_entry_mcap_save)):
            trade._conversations[(7, 1)] = state
            match = trade.check_update(update_for(text="1.5"))
            self.assertIs(match[2].callback, expected)


if __name__ == "__main__":
    unittest.main()
