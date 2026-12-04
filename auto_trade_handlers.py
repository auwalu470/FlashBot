from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes

async def auto_trade_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    keyboard = [[InlineKeyboardButton("⬅️ Back", callback_data="back")]]
    await query.edit_message_text("🤖 **Auto Trade**\n\nComing soon to the UI!", reply_markup=InlineKeyboardMarkup(keyboard))
