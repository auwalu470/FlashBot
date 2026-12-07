
import os

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ParseMode

from keyboards import get_main_menu_keyboard
from tracker import get_portfolio_summary
from fund_manager import get_balances
from fee_manager import (
    get_pending_rewards,
    get_referral_count,
    get_total_rewards
)

# Dashboard image
DASHBOARD_IMAGE = os.path.join(
    os.path.dirname(__file__),
    "assets",
    "flashbot_dashboard.png"
)


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    uid = query.from_user.id if query else update.effective_user.id
    chat_id = update.effective_chat.id

    if query:
        await query.answer()

    summary = await get_portfolio_summary(uid)
    bal = await get_balances(uid)

    total_bal = bal.get("total_usdc", 0.0) if "error" not in bal else 0.0
    open_pos = summary.get("position_count", 0)
    un_pnl = summary.get("total_unrealized_pnl", 0.0)
    pnl_pct = summary.get("unrealized_pnl_pct", 0.0)

    pnl_emoji = "🟢" if un_pnl >= 0 else "🔴"

    text = (
        f"⚡ **FlashBot Dashboard**\n\n"
        f"💰 **Total Balance:** `${total_bal:.2f}`\n"
        f"💼 **Open Positions:** `{open_pos}`\n"
        f"📊 **Unrealized PnL:** "
        f"{pnl_emoji} `${abs(un_pnl):.2f}` "
        f"({pnl_pct:+.1f}%)\n\n"
        f"_Use the menu below to trade._"
    )

    keyboard = get_main_menu_keyboard()

    # Remove old dashboard when Refresh is pressed
    if query:
        await query.message.delete()

    # Send dashboard image if available
    if os.path.exists(DASHBOARD_IMAGE):
        with open(DASHBOARD_IMAGE, "rb") as photo:
            await context.bot.send_photo(
                chat_id=chat_id,
                photo=photo,
                caption=text,
                reply_markup=keyboard,
                parse_mode=ParseMode.MARKDOWN
            )
    else:
        await context.bot.send_message(
            chat_id=chat_id,
            text=text,
            reply_markup=keyboard,
            parse_mode=ParseMode.MARKDOWN
        )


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
        
