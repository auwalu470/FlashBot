from telegram import Update, InputFile
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
from keyboards import get_main_menu_keyboard
# from dashboard import generate_dashboard  # Commented out (no PIL)
from tracker import get_portfolio_summary
from fund_manager import get_balances

async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    uid = query.from_user.id if query else update.effective_user.id
    
    summary = await get_portfolio_summary(uid)
    bal = await get_balances(uid)
    
    total_bal = bal.get("total_usdc", 0.0) if "error" not in bal else 0.0
    open_pos = summary.get("position_count", 0)
    un_pnl = summary.get("total_unrealized_pnl", 0.0)
    pnl_pct = summary.get("unrealized_pnl_pct", 0.0)
    
    # PnL emoji
    pnl_emoji = "🟢" if un_pnl >= 0 else "🔴"
    
    # Text-based dashboard
    text = (
        f"⚡ **FlashBot Dashboard**\n\n"
        f"💰 **Total Balance:** `${total_bal:.2f}`\n"
        f"💼 **Open Positions:** `{open_pos}`\n"
        f"📊 **Unrealized PnL:** {pnl_emoji} `${abs(un_pnl):.2f}` ({pnl_pct:+.1f}%)\n\n"
        f"_Use the menu below to trade._"
    )
    
    if query:
        await query.message.delete()
        await query.message.reply_text(
            text, 
            reply_markup=get_main_menu_keyboard(), 
            parse_mode=ParseMode.MARKDOWN
        )
    else:
        await update.message.reply_text(
            text, 
            reply_markup=get_main_menu_keyboard(), 
            parse_mode=ParseMode.MARKDOWN
        )

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🆘 **Help**\n\nUse the menu below to trade, manage funds, and view alerts.", 
        reply_markup=get_main_menu_keyboard(), 
        parse_mode=ParseMode.MARKDOWN
    )
async def referral_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    from fee_manager import get_pending_rewards, get_referral_count, get_total_rewards
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup
    from telegram.constants import ParseMode
    
    user_id = update.effective_user.id if update.effective_user else update.callback_query.from_user.id
    
    # Samun link din gayyata
    link = f"https://t.me/{context.bot.username}?start=ref_{user_id}"
    
    # Samun bayanan da muka tanada a database
    count = await get_referral_count(user_id)
    total = await get_total_rewards(user_id)
    pending = await get_pending_rewards(user_id)

    text = (
        f"🎁 **Your Referral Link**\n"
        f"`{link}`\n\n"
        f"👥 Referred users: **{count}**\n"
        f"💰 Total earned: **${total:.2f}**\n"
        f"⏳ Pending: **${pending:.2f}**\n\n"
        f"Earn **20%** of every trading fee from your referrals."
    )
    keyboard = [[InlineKeyboardButton("⬅️ Back", callback_data="back")]]
    
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    else:
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
