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
        async with db.execute("SELECT * FROM limit_orders WHERE user_id=? AND status='active'", (uid,)) as cur:
            orders = await cur.fetchall()

    if not orders:
        text = "🎈 _No active limit orders._"
    else:
        text = "🎈 **Active Limit Orders**\n\n"
        for o in orders:
            text += f"#{o['id']} {o['side'].upper()} {o['token_symbol']} @ ${o['limit_price_usd']:.6f}\n"

    keyboard = [[InlineKeyboardButton("⬅️ Back", callback_data="back")]]
    await edit(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
