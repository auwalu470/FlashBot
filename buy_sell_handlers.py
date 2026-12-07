from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
from trade_engine import buy_with_usdc, sell_to_usdc
from notification_service import notify_trade_success
from fee_manager import has_traded_before, record_trade
from tracker import record_buy, record_sell
from history import log_trade

# States
AWAIT_TRADE_INPUT = 10

# ================= TRADE MENU (Maballin Juyawa) =================
async def trade_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    # Muna ajiye yanayin a context (Buy)
    context.user_data["trade_mode"] = "buy"
    
    text = (
        "💱 **Trade / Swap**\n\n"
        "Click the button below to switch between **Buy** and **Sell**.\n\n"
        "👉 Currently: **🟢 BUY**\n\n"
        "_Send the Token Mint Address to continue._"
    )
    keyboard = [
        [InlineKeyboardButton("🟢 Buy", callback_data="toggle_trade")],
        [InlineKeyboardButton("⬅️ Back", callback_data="back")]
    ]
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    return AWAIT_TRADE_INPUT

# ================= MABALLIN JUYAWA (Toggle) =================
async def toggle_trade(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    
    current_mode = context.user_data.get("trade_mode", "buy")
    
    if current_mode == "buy":
        # Canza zuwa Sell
        context.user_data["trade_mode"] = "sell"
        text = (
            "💱 **Trade / Swap**\n\n"
            "Click the button below to switch between **Buy** and **Sell**.\n\n"
            "👉 Currently: **🔴 SELL**\n\n"
            "_Send the Token Mint Address to continue._"
        )
        keyboard = [
            [InlineKeyboardButton("🔴 Sell", callback_data="toggle_trade")],
            [InlineKeyboardButton("⬅️ Back", callback_data="back")]
        ]
    else:
        # Canza zuwa Buy
        context.user_data["trade_mode"] = "buy"
        text = (
            "💱 **Trade / Swap**\n\n"
            "Click the button below to switch between **Buy** and **Sell**.\n\n"
            "👉 Currently: **🟢 BUY**\n\n"
            "_Send the Token Mint Address to continue._"
        )
        keyboard = [
            [InlineKeyboardButton("🟢 Buy", callback_data="toggle_trade")],
            [InlineKeyboardButton("⬅️ Back", callback_data="back")]
        ]
        
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)

# ================= GUDANAR DA BUY/SELL =================
async def handle_trade_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    uid = update.effective_user.id
    mode = context.user_data.get("trade_mode", "buy")
    
    # 1. Idan mutum ya saka mint address
    if "trade_mint" not in context.user_data:
        context.user_data["trade_mint"] = text
        
        if mode == "buy":
            await update.message.reply_text(
                f"🟢 **BUY**\nToken: `{text[:6]}...`\n\nHow much **USDC** to spend?",
                parse_mode=ParseMode.MARKDOWN
            )
        else:
            await update.message.reply_text(
                f"🔴 **SELL**\nToken: `{text[:6]}...`\n\nHow many **tokens** to sell?",
                parse_mode=ParseMode.MARKDOWN
            )
        return AWAIT_TRADE_INPUT

    # 2. Idan mutum ya saka adadi (Amount)
    else:
        try:
            amount = float(text)
        except ValueError:
            return await update.message.reply_text("❌ Enter a valid number.") or AWAIT_TRADE_INPUT

        mint = context.user_data["trade_mint"]
        context.user_data.clear() # Share bayanan
        
        await update.message.reply_text("⏳ Executing...")
        
        if mode == "buy":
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
        else:
            amount_raw = int(amount) # A hakika za'a bukaci decimals na token din
            res = await sell_to_usdc(uid, mint, amount_raw)
            if res.get("success"):
                await log_trade(uid, res["signature"], "sell", mint, mint[:6], amount_raw, amount, 0, 0, 0, 0, res["signature"])
                await notify_trade_success(uid, "sell", mint[:6], amount, 0, res["signature"], 0)
                await update.message.reply_text(f"✅ **Sell Successful!**\nTx: `{res['signature']}`", parse_mode=ParseMode.MARKDOWN)
            else:
                await update.message.reply_text(f"❌ **Failed:** `{res.get('error')}`", parse_mode=ParseMode.MARKDOWN)
                
        return ConversationHandler.END
