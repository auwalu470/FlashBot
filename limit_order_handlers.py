from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
import aiosqlite
from config import DB_PATH

async def limits_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query: await query.answer(); uid = query.from_user.id; edit = query.edit_message_text
    else: uid = update.effective_user.id; edit = update.message.reply_text
    await render_limit_orders(uid, edit)


async def render_limit_orders(uid, edit):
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

    keyboard = [
        [InlineKeyboardButton(f"❌ Cancel SELL #{o['id']}", callback_data=f"cancel_limit_sell_{o['id']}")]
        for o in orders if o["side"] == "sell" and o["status"] == "active"
    ]
    keyboard.append([InlineKeyboardButton("⬅️ Back", callback_data="back")])
    await edit(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)


async def cancel_limit_sell(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    order_id = int(query.data.removeprefix("cancel_limit_sell_"))
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute("""
            UPDATE limit_orders SET status = 'cancelled'
            WHERE id = ? AND user_id = ? AND side = 'sell' AND status = 'active'
        """, (order_id, query.from_user.id))
        await db.commit()
    if cursor.rowcount:
        await query.answer("Order cancelled.")
    else:
        await query.answer("Order is unavailable or already processing; it was not cancelled.", show_alert=True)
    await render_limit_orders(query.from_user.id, query.edit_message_text)


async def retry_limit_order_result(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    request_id = query.data.removeprefix("confirm_limit_")
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("""
            SELECT id, status FROM limit_orders
            WHERE user_id = ? AND request_id = ?
        """, (query.from_user.id, request_id)) as cursor:
            order = await cursor.fetchone()
    if order:
        await query.answer()
        await query.edit_message_text(
            f"✅ Limit order #{order[0]} already exists (status: {order[1]}). "
            "Check Orders for details."
        )
    else:
        await query.answer(
            "This trade session expired. Start a new trade to create an order.",
            show_alert=True,
        )
