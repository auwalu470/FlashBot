from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
from history import get_trade_history, format_history

async def history_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query: await query.answer(); uid = query.from_user.id; edit = query.edit_message_text
    else: uid = update.effective_user.id; edit = update.message.reply_text

    items = await get_trade_history(uid, limit=10)
    text = "📜 **Trade History**\n\n" + format_history(items)
    keyboard = [[InlineKeyboardButton("⬅️ Back", callback_data="back")]]
    await edit(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
