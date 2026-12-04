from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
from trade_engine import buy_with_usdc, sell_to_usdc
from notification_service import notify_trade_success
from fee_manager import has_traded_before, record_trade
from tracker import record_buy, record_sell
from history import log_trade

AWAIT_BUY_MINT, AWAIT_BUY_AMOUNT = 10, 11

async def buy_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("🟢 Send the **Token Mint Address** you want to buy:\n\n/cancel to abort.", parse_mode=ParseMode.MARKDOWN)
    return AWAIT_BUY_MINT

async def buy_get_mint(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["buy_mint"] = update.message.text.strip()
    await update.message.reply_text("How much **USDC** do you want to spend? (e.g., `10`)")
    return AWAIT_BUY_AMOUNT

async def buy_execute(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try: amount = float(update.message.text.strip())
    except ValueError: return await update.message.reply_text("❌ Enter a valid number.") or AWAIT_BUY_AMOUNT
    
    uid = update.effective_user.id
    mint = context.user_data["buy_mint"]
    await update.message.reply_text("⏳ Executing Buy...")
    
    res = await buy_with_usdc(uid, mint, amount)
    if res.get("success"):
        first_trade = not await has_traded_before(uid)
        fee, ref = await record_trade(uid, res["signature"], amount, is_first_trade=first_trade)
        await record_buy(uid, mint, mint[:6], 1000000, 1.0, amount, amount)
        await log_trade(uid, res["signature"], "buy", mint, mint[:6], 1000000, 1.0, amount, amount, fee, 0, res["signature"])
        await notify_trade_success(uid, "buy", mint[:6], amount, amount, res["signature"], fee)
        await update.message.reply_text(f"✅ **Buy Successful!**\nTx: `{res['signature']}`", parse_mode=ParseMode.MARKDOWN)
    else:
        await update.message.reply_text(f"❌ **Failed:** `{res.get('error')}`", parse_mode=ParseMode.MARKDOWN)
    context.user_data.clear()
    return ConversationHandler.END

async def sell_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("🔴 Sell feature coming soon (Use Positions to sell).")
