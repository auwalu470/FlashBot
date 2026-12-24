from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
from tracker import get_portfolio_summary

async def positions_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query: await query.answer(); uid = query.from_user.id
    else: uid = update.effective_user.id

    if getattr(update.effective_chat, "type", None) != "private":
        text = "Positions are available in private chat only."
        keyboard = [[InlineKeyboardButton("⬅️ Back", callback_data="back")]]
        if query:
            await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard))
        else:
            await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard))
        return

    summary = await get_portfolio_summary(uid)
    if not summary["positions"]:
        text = "📭 _No open positions._"
    else:
        text = "💼 **Your Positions**\n\n"
        for p in summary["positions"]:
            sign = "🟢 +" if p["unrealized_pnl_usdc"] >= 0 else "🔴 -"
            text += f"**{p['token_symbol']}**\nAmount: `{p['amount_ui']:.4f}`\nPnL: {sign}${abs(p['unrealized_pnl_usdc']):.2f} ({p['pnl_pct']:+.1f}%)\n\n"
    
    total_sign = "🟢 +" if summary["total_pnl"] >= 0 else "🔴 -"
    text += f"━━━━━━━━━━━━\n**Total P&L:** {total_sign}${abs(summary['total_pnl']):.2f}"
    
    keyboard = [[InlineKeyboardButton("⬅️ Back", callback_data="back")]]
    if query: await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    else: await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
