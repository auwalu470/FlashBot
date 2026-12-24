import os
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import asyncio

from telegram.error import BadRequest, NetworkError

import info_handlers
import settings_manager


class DashboardTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        db_patch = patch.object(
            settings_manager, "DB_PATH", os.path.join(self.tempdir.name, "settings.db")
        )
        db_patch.start()
        self.addCleanup(db_patch.stop)
        preview_db_patch = patch.object(info_handlers, "DB_PATH", settings_manager.DB_PATH)
        preview_db_patch.start()
        self.addCleanup(preview_db_patch.stop)
        await settings_manager.init_settings_db()
        await settings_manager.get_settings(1)

        self.events = []
        self.message_id = 50

        async def send_photo(**kwargs):
            self.message_id += 1
            self.events.append(("photo", kwargs))
            return SimpleNamespace(message_id=self.message_id)

        async def send_message(**kwargs):
            self.message_id += 1
            self.events.append(("dashboard", kwargs))
            return SimpleNamespace(message_id=self.message_id)

        self.context = SimpleNamespace(
            user_data={
                "mint": "token-mint",
                "token_image": "https://example.com/token.png",
                "token_preview_message_id": 42,
            },
            chat_data={},
            bot=SimpleNamespace(
                send_message=AsyncMock(side_effect=send_message),
                send_photo=AsyncMock(side_effect=send_photo),
                delete_message=AsyncMock(return_value=True),
                edit_message_text=AsyncMock(),
                edit_message_caption=AsyncMock(),
            ),
        )
        self.update = SimpleNamespace(
            callback_query=None,
            effective_user=SimpleNamespace(id=1),
            effective_chat=SimpleNamespace(id=7, type="private"),
        )
        for name, result in (
            ("get_portfolio_summary", {}),
            ("get_balances", {"total_usdc": 10}),
        ):
            mock = patch.object(info_handlers, name, new=AsyncMock(return_value=result))
            mock.start()
            self.addCleanup(mock.stop)

    def assert_dashboard(self, total_balance="$10.00"):
        self.assertEqual(
            self.events[-1][1]["text"],
            "⚡ **FlashBot Dashboard**\n\n"
            f"💰 **Total Balance:** `{total_balance}`\n"
            "💼 **Open Positions:** `0`\n"
            "📊 **Unrealized PnL:** 🟢 `$0.00` (+0.0%)\n\n"
            "_Use the menu below to trade._",
        )
        self.assertEqual(self.context.user_data["token_preview_message_id"], 42)
        self.context.bot.edit_message_text.assert_not_awaited()
        self.context.bot.edit_message_caption.assert_not_awaited()

    async def test_successful_zero_balance_is_displayed_as_zero(self):
        with patch.object(
            info_handlers, "get_balances", new=AsyncMock(return_value={"total_usdc": 0})
        ):
            await info_handlers.start_cmd(self.update, self.context)
        self.assert_dashboard("$0.00")

    async def test_balance_error_is_displayed_as_unavailable(self):
        with patch.object(
            info_handlers,
            "get_balances",
            new=AsyncMock(return_value={"error": "balance_unavailable"}),
        ):
            await info_handlers.start_cmd(self.update, self.context)
        self.assert_dashboard("Unavailable")

    async def test_sol_balance_rpc_exception_is_displayed_as_unavailable(self):
        with patch.object(
            info_handlers,
            "get_balances",
            new=AsyncMock(side_effect=RuntimeError("SOL RPC unavailable")),
        ):
            with self.assertLogs("info_handlers", level="WARNING"):
                await info_handlers.start_cmd(self.update, self.context)
        self.assert_dashboard("Unavailable")

    async def test_group_dashboard_hides_portfolio_without_fetching_it(self):
        for chat_type in ("group", "supergroup"):
            with self.subTest(chat_type=chat_type):
                self.update.effective_chat.type = chat_type
                with patch.object(
                    info_handlers, "get_balances",
                    new=AsyncMock(return_value={"total_usdc": 987.65}),
                ) as balances, patch.object(
                    info_handlers, "get_portfolio_summary",
                    new=AsyncMock(return_value={
                        "position_count": 17,
                        "total_unrealized_pnl": 123.45,
                        "unrealized_pnl_pct": 12.3,
                    }),
                ) as summary:
                    await info_handlers.start_cmd(self.update, self.context)
                balances.assert_not_awaited()
                summary.assert_not_awaited()
                self.assertEqual(
                    self.events[-1][1]["text"],
                    "⚡ **FlashBot Dashboard**\n\n"
                    "💰 **Total Balance:** `Hidden in group chats`\n"
                    "💼 **Open Positions:** `Hidden in group chats`\n"
                    "📊 **Unrealized PnL:** Hidden in group chats\n\n"
                    "_Use the menu below to trade._",
                )

    async def test_private_dashboard_preserves_portfolio_format(self):
        with patch.object(
            info_handlers, "get_balances",
            new=AsyncMock(return_value={"total_usdc": 987.65}),
        ) as balances, patch.object(
            info_handlers, "get_portfolio_summary",
            new=AsyncMock(return_value={
                "position_count": 17,
                "total_unrealized_pnl": -123.45,
                "unrealized_pnl_pct": -12.3,
            }),
        ) as summary:
            await info_handlers.start_cmd(self.update, self.context)
        balances.assert_awaited_once_with(1)
        summary.assert_awaited_once_with(1)
        self.assertEqual(
            self.events[-1][1]["text"],
            "⚡ **FlashBot Dashboard**\n\n"
            "💰 **Total Balance:** `$987.65`\n"
            "💼 **Open Positions:** `17`\n"
            "📊 **Unrealized PnL:** 🔴 `$123.45` (-12.3%)\n\n"
            "_Use the menu below to trade._",
        )

    async def set_preview(self, enabled):
        await settings_manager.update_setting(1, "token_preview", int(enabled))

    def preview_ids(self, chat_id=7, user_id=1):
        directory = info_handlers._preview_directory(chat_id, user_id)
        return {int(path.name) for path in directory.iterdir()} if directory.exists() else set()

    async def refresh(self, message_id):
        query = SimpleNamespace(
            from_user=self.update.effective_user,
            answer=AsyncMock(),
            message=SimpleNamespace(message_id=message_id, delete=AsyncMock()),
        )
        self.update.callback_query = query
        await info_handlers.start_cmd(self.update, self.context)
        query.answer.assert_awaited_once()
        query.message.delete.assert_awaited_once()

    async def test_start_with_preview_on(self):
        await self.set_preview(True)
        await info_handlers.start_cmd(self.update, self.context)

        self.assertEqual([event[0] for event in self.events], ["photo", "dashboard"])
        self.context.bot.send_photo.assert_awaited_once_with(
            chat_id=7, photo="https://example.com/token.png"
        )
        self.assertEqual(self.preview_ids(), {51})
        self.assert_dashboard()

    async def test_start_with_preview_off(self):
        await self.set_preview(False)
        await info_handlers.start_cmd(self.update, self.context)

        self.assertEqual([event[0] for event in self.events], ["dashboard"])
        self.context.bot.send_photo.assert_not_awaited()
        self.assert_dashboard()

    async def test_start_without_selected_token_or_image(self):
        await self.set_preview(True)
        for missing in ("mint", "token_image"):
            with self.subTest(missing=missing):
                value = self.context.user_data.pop(missing)
                self.events.clear()
                await info_handlers.start_cmd(self.update, self.context)
                self.assertEqual([event[0] for event in self.events], ["dashboard"])
                self.assert_dashboard()
                self.context.user_data[missing] = value
        self.context.bot.send_photo.assert_not_awaited()

    async def test_refresh_uses_saved_setting_and_removes_only_dashboard_image(self):
        await self.set_preview(True)
        await info_handlers.start_cmd(self.update, self.context)

        await self.set_preview(False)
        self.events.clear()
        await self.refresh(52)
        self.assertEqual([event[0] for event in self.events], ["dashboard"])
        self.context.bot.delete_message.assert_awaited_once_with(chat_id=7, message_id=51)
        self.assertEqual(self.preview_ids(), set())
        self.assert_dashboard()

        await self.set_preview(True)
        self.events.clear()
        await self.refresh(53)
        self.assertEqual([event[0] for event in self.events], ["photo", "dashboard"])
        self.context.bot.delete_message.assert_awaited_once()
        self.assertEqual(self.preview_ids(), {54})
        self.assert_dashboard()

    async def test_failed_deletion_is_retained_and_retried_after_restart(self):
        await self.set_preview(True)
        await info_handlers.start_cmd(self.update, self.context)
        await self.set_preview(False)

        self.context.chat_data = {}
        self.context.user_data = {"token_preview_message_id": 42}
        self.context.bot.delete_message.side_effect = NetworkError("temporary error")
        with self.assertLogs("info_handlers", level="WARNING"):
            await self.refresh(52)
        self.assertEqual(self.preview_ids(), {51})
        self.assertEqual(self.events[-1][0], "dashboard")
        self.assert_dashboard()

        self.context.chat_data = {}
        self.context.bot.delete_message.side_effect = None
        await self.refresh(53)
        self.assertEqual(self.preview_ids(), set())
        self.assertEqual(self.context.bot.delete_message.await_count, 2)
        for call in self.context.bot.delete_message.await_args_list:
            self.assertEqual(call.kwargs, {"chat_id": 7, "message_id": 51})
        self.assert_dashboard()

    async def test_unconfirmed_deletion_retains_id(self):
        await self.set_preview(True)
        await info_handlers.start_cmd(self.update, self.context)
        await self.set_preview(False)
        self.context.bot.delete_message.return_value = False
        with self.assertLogs("info_handlers", level="WARNING"):
            await self.refresh(52)
        self.assertEqual(self.preview_ids(), {51})
        self.assert_dashboard()

    async def test_cleanup_in_new_process(self):
        await self.set_preview(True)
        await info_handlers.start_cmd(self.update, self.context)
        script = """
import asyncio
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock
import info_handlers

info_handlers.DB_PATH = sys.argv[1]
bot = SimpleNamespace(delete_message=AsyncMock(return_value=True))
asyncio.run(info_handlers._cleanup_dashboard_previews(
    SimpleNamespace(bot=bot), 7, 1, {51}
))
bot.delete_message.assert_awaited_once_with(chat_id=7, message_id=51)
"""
        result = subprocess.run(
            [sys.executable, "-c", script, info_handlers.DB_PATH],
            capture_output=True, text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.preview_ids(), set())

    async def test_simultaneous_refreshes_do_not_delete_each_others_new_photos(self):
        await self.set_preview(True)
        await info_handlers.start_cmd(self.update, self.context)
        initial_message_id = 51
        photo_started = asyncio.Event()
        release_photo = asyncio.Event()
        next_photo_id = 51

        async def paused_photo(**kwargs):
            nonlocal next_photo_id
            next_photo_id += 1
            photo_started.set()
            await release_photo.wait()
            self.events.append(("photo", kwargs))
            return SimpleNamespace(message_id=next_photo_id)

        self.context.bot.send_photo.side_effect = paused_photo
        first = asyncio.create_task(self.refresh(60))
        await photo_started.wait()
        second = asyncio.create_task(self.refresh(61))
        await asyncio.sleep(0)
        release_photo.set()
        await asyncio.gather(first, second)

        self.assertEqual(
            [call.kwargs["message_id"] for call in self.context.bot.delete_message.await_args_list],
            [initial_message_id],
        )
        self.assertEqual(self.preview_ids(), {52, 53})

    async def test_different_users_refresh_without_blocking_each_other(self):
        await self.set_preview(True)
        await settings_manager.get_settings(2)
        await settings_manager.update_setting(2, "token_preview", 1)

        photo_started = asyncio.Event()
        release_photo = asyncio.Event()
        other_photo_ids = []

        async def paused_photo(**kwargs):
            if kwargs["chat_id"] == 7:
                photo_started.set()
                await release_photo.wait()
            self.message_id += 1
            if kwargs["chat_id"] == 8:
                other_photo_ids.append(self.message_id)
            return SimpleNamespace(message_id=self.message_id)

        self.context.bot.send_photo.side_effect = paused_photo
        first = asyncio.create_task(info_handlers.start_cmd(self.update, self.context))
        await photo_started.wait()

        other_update = SimpleNamespace(
            callback_query=None,
            effective_user=SimpleNamespace(id=2),
            effective_chat=SimpleNamespace(id=8),
        )
        other_context = SimpleNamespace(
            user_data={"mint": "other-token", "token_image": "https://example.com/other.png"},
            chat_data={},
            bot=self.context.bot,
        )
        await asyncio.wait_for(info_handlers.start_cmd(other_update, other_context), timeout=1)
        release_photo.set()
        await first
        self.assertEqual(self.preview_ids(8, 2), set(other_photo_ids))

    async def test_lock_released_when_dashboard_send_raises(self):
        await self.set_preview(True)
        self.context.bot.send_message.side_effect = NetworkError("Telegram API failure")
        with self.assertRaisesRegex(NetworkError, "Telegram API failure"):
            await info_handlers.start_cmd(self.update, self.context)

        self.context.bot.send_message.side_effect = None
        await asyncio.wait_for(info_handlers.start_cmd(self.update, self.context), timeout=1)
        self.assertEqual(len(self.preview_ids()), 1)

    async def test_cleanup_is_scoped_to_chat_and_user(self):
        info_handlers._save_dashboard_preview(7, 2, 80)
        info_handlers._save_dashboard_preview(8, 1, 81)
        await info_handlers.start_cmd(self.update, self.context)
        self.context.bot.delete_message.assert_not_awaited()
        self.assertEqual(self.preview_ids(7, 2), {80})
        self.assertEqual(self.preview_ids(8, 1), {81})

    async def test_storage_failure_attempts_to_remove_new_image(self):
        await self.set_preview(True)
        with patch.object(info_handlers, "_save_dashboard_preview", side_effect=OSError("disk")):
            with self.assertLogs("info_handlers", level="ERROR"):
                await info_handlers.start_cmd(self.update, self.context)
        self.context.bot.delete_message.assert_awaited_once_with(chat_id=7, message_id=51)
        self.assert_dashboard()

    async def test_old_dashboard_deletion_failure_does_not_prevent_dashboard(self):
        query = SimpleNamespace(
            from_user=self.update.effective_user,
            answer=AsyncMock(),
            message=SimpleNamespace(message_id=52, delete=AsyncMock(side_effect=BadRequest("error"))),
        )
        self.update.callback_query = query
        with self.assertLogs("info_handlers", level="WARNING"):
            await info_handlers.start_cmd(self.update, self.context)
        self.assertEqual([event[0] for event in self.events], ["dashboard"])
        self.assert_dashboard()

    async def test_invalid_image_does_not_prevent_dashboard(self):
        await self.set_preview(True)
        self.context.bot.send_photo.side_effect = BadRequest("Invalid image")
        with self.assertLogs("info_handlers", level="WARNING"):
            await info_handlers.start_cmd(self.update, self.context)
        self.assertEqual([event[0] for event in self.events], ["dashboard"])
        self.assert_dashboard()
