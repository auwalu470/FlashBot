from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
import aiosqlite
from config import DB_PATH

async def limits_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query: await query.answer(); uid = query.from_user.id; edit = query.edit_message_text
    else: uid = update.effective_user.id; edit = update.message.reply_text

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("""
            SELECT * FROM limit_orders
            WHERE user_id = ?
            AND status IN ('active', 'processing', 'submitted', 'needs_review')
        """, (uid,)) as cur:
            orders = await cur.fetchall()

    if not orders:
        text = "🎈 _No limit orders._"
    else:
        text = "🎈 **Limit Orders**\n\n"
        for o in orders:
            entry_mcap = o["entry_mcap"]
            mcap_text = (
                f"${float(entry_mcap):,.2f}"
                if entry_mcap is not None
                else "Not set"
            )
            text += (
                f"#{o['id']} {o['side'].upper()} {o['token_symbol']}\n"
                f"Entry Mcap: {mcap_text} | Status: {o['status']}\n"
            )

    keyboard = [[InlineKeyboardButton("⬅️ Back", callback_data="back")]]
    await edit(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
