import asyncio
import logging
import os
import weakref
from pathlib import Path

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
from telegram.error import TelegramError

from keyboards import get_main_menu_keyboard
from config import DB_PATH
from settings_manager import get_settings
from tracker import get_portfolio_summary
from fund_manager import get_balances
from fee_manager import (
    get_pending_rewards,
    get_referral_count,
    get_total_rewards
)

logger = logging.getLogger(__name__)
_dashboard_refresh_locks = weakref.WeakValueDictionary()


def _preview_directory(chat_id, user_id):
    return Path(f"{DB_PATH}.dashboard_previews") / str(chat_id) / str(user_id)


def _dashboard_refresh_lock(chat_id, user_id):
    key = (chat_id, user_id)
    lock = _dashboard_refresh_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _dashboard_refresh_locks[key] = lock
    return lock


def _dashboard_preview_ids(chat_id, user_id):
    directory = _preview_directory(chat_id, user_id)
    if not directory.exists():
        return set()

    return {
        int(path.name)
        for path in directory.iterdir()
        if path.name.isascii() and path.name.isdecimal() and path.is_file()
    }


async def _cleanup_dashboard_previews(context, chat_id, user_id, preview_ids):
    directory = _preview_directory(chat_id, user_id)
    for message_id in preview_ids:
        path = directory / str(message_id)
        if not path.is_file():
            continue
        try:
            deleted = await context.bot.delete_message(
                chat_id=chat_id, message_id=message_id
            )
            if deleted is True:
                path.unlink()
            else:
                logger.warning("Telegram did not confirm dashboard preview deletion")
        except TelegramError:
            logger.warning("Could not delete dashboard token image", exc_info=True)
        except OSError:
            logger.warning("Could not remove dashboard preview record", exc_info=True)


def _save_dashboard_preview(chat_id, user_id, message_id):
    directory = _preview_directory(chat_id, user_id)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / str(message_id)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as record:
        record.flush()
        os.fsync(record.fileno())


async def _refresh_dashboard(update, context, uid, chat_id, text, keyboard, preview_ids):
    async with _dashboard_refresh_lock(chat_id, uid):
        query = update.callback_query
        image_url = context.user_data.get("token_image")
        show_image = bool(
            context.user_data.get("mint")
            and image_url
            and (await get_settings(uid)).token_preview
        )

        if query:
            try:
                await query.message.delete()
            except TelegramError:
                logger.warning("Could not delete old dashboard", exc_info=True)

        try:
            await _cleanup_dashboard_previews(context, chat_id, uid, preview_ids)
        except OSError:
            logger.warning("Could not read dashboard preview records", exc_info=True)

        if show_image:
            try:
                _preview_directory(chat_id, uid).mkdir(mode=0o700, parents=True, exist_ok=True)
            except OSError:
                logger.error("Could not prepare dashboard preview storage", exc_info=True)
                show_image = False

        if show_image:
            try:
                preview = await context.bot.send_photo(chat_id=chat_id, photo=image_url)
                try:
                    _save_dashboard_preview(chat_id, uid, preview.message_id)
                except OSError:
                    logger.error("Could not save dashboard preview record", exc_info=True)
                    try:
                        deleted = await context.bot.delete_message(
                            chat_id=chat_id, message_id=preview.message_id
                        )
                        if deleted is not True:
                            logger.error("Telegram did not confirm untracked preview deletion")
                    except TelegramError:
                        logger.error("Could not delete untracked dashboard preview", exc_info=True)
            except TelegramError:
                logger.warning("Could not send dashboard token image", exc_info=True)

        await context.bot.send_message(
            chat_id=chat_id,
            text=text,
            reply_markup=keyboard,
            parse_mode=ParseMode.MARKDOWN
        )


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    uid = query.from_user.id if query else update.effective_user.id
    chat_id = update.effective_chat.id
    try:
        preview_ids = _dashboard_preview_ids(chat_id, uid)
    except OSError:
        logger.warning("Could not read dashboard preview records", exc_info=True)
        preview_ids = set()

    if query:
        await query.answer()

    if getattr(update.effective_chat, "type", None) == "private":
        summary = await get_portfolio_summary(uid)
        try:
            bal = await get_balances(uid)
        except Exception:
            logger.warning("Could not retrieve dashboard balance", exc_info=True)
            bal = {"error": "balance_unavailable"}
        total_bal = (
            f"${bal['total_usdc']:.2f}"
            if not bal.get("error")
            else "Unavailable"
        )
        open_pos = summary.get("position_count", 0)
        un_pnl = summary.get("total_unrealized_pnl", 0.0)
        pnl_pct = summary.get("unrealized_pnl_pct", 0.0)
        pnl_emoji = "🟢" if un_pnl >= 0 else "🔴"
        pnl_display = f"{pnl_emoji} `${abs(un_pnl):.2f}` ({pnl_pct:+.1f}%)"
    else:
        total_bal = "Hidden in group chats"
        open_pos = "Hidden in group chats"
        pnl_display = "Hidden in group chats"

    text = (
        f"⚡ **FlashBot Dashboard**\n\n"
        f"💰 **Total Balance:** `{total_bal}`\n"
        f"💼 **Open Positions:** `{open_pos}`\n"
        f"📊 **Unrealized PnL:** {pnl_display}\n\n"
        f"_Use the menu below to trade._"
    )

    keyboard = get_main_menu_keyboard()

    await _refresh_dashboard(update, context, uid, chat_id, text, keyboard, preview_ids)


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query

    text = (
        "🆘 **Help**\n\n"
        "Use the menu below to trade, manage funds, and view alerts."
    )

    keyboard = [[
        InlineKeyboardButton("⬅️ Back", callback_data="back")
    ]]

    if query:
        await query.answer()
        await query.edit_message_text(
            text,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.MARKDOWN
        )
    else:
        await update.message.reply_text(
            text,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.MARKDOWN
        )


async def referral_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    uid = query.from_user.id if query else update.effective_user.id

    link = f"https://t.me/{context.bot.username}?start=ref_{uid}"

    count = await get_referral_count(uid)
    total = await get_total_rewards(uid)
    pending = await get_pending_rewards(uid)

    text = (
        f"🎁 **Your Referral Link**\n"
        f"`{link}`\n\n"
        f"👥 Referred users: **{count}**\n"
        f"💰 Total earned: **${total:.2f}**\n"
        f"⏳ Pending: **${pending:.2f}**\n\n"
        f"Earn **20%** of every trading fee from your referrals."
    )

    keyboard = [[
        InlineKeyboardButton("⬅️ Back", callback_data="back")
    ]]

    if query:
        await query.answer()
        await query.edit_message_text(
            text,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.MARKDOWN
        )
    else:
        await update.message.reply_text(
            text,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.MARKDOWN
        )
        
