from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
from trade_engine import buy_with_usdc, sell_to_usdc
from notification_service import notify_trade_success
from fee_manager import has_traded_before, record_trade
from settings_manager import get_settings
from price_feed import get_token_price

# States
AWAIT_TOKEN_ADDRESS = 10

# ================= 1. TRADE MENU =================
async def trade_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if query: await query.answer()
    
    context.user_data.clear()
    
    text = (
        "💱 **Trade / Swap**\n\n"
        "Send the **Token Mint Address** you want to trade:\n\n"
        "_Example: `So11111111111111111111111111111111111111112`_"
    )
    keyboard = [[InlineKeyboardButton("⬅️ Back", callback_data="back")]]
    
    if query:
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    else:
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    return AWAIT_TOKEN_ADDRESS

# ================= 2. RECEIVE TOKEN & SHOW PANEL =================
async def receive_token_address(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    mint = update.message.text.strip()
    if len(mint) < 32:
        await update.message.reply_text("❌ Invalid token address. Please send a valid Solana Mint Address:")
        return AWAIT_TOKEN_ADDRESS

    context.user_data["trade_mint"] = mint
    context.user_data["trade_mode"] = "buy" # Default mode
    
    await show_trading_panel(update, context, is_new_message=True)
    return AWAIT_TOKEN_ADDRESS

# ================= 3. TRADING PANEL UI =================
async def show_trading_panel(update: Update, context: ContextTypes.DEFAULT_TYPE, is_new_message=False):
    query = update.callback_query
    if query and not is_new_message: await query.answer()

    uid = query.from_user.id if query else update.effective_user.id
    mint = context.user_data.get("trade_mint")
    mode = context.user_data.get("trade_mode", "buy")
    
    # Samun farashi
    price = get_token_price(mint)
    price_text = f"${price:.6f}" if price else "Unknown"
    symbol = mint[:4].upper() # Muna amfani da haruffa 4 na farko a matsayin suna
    
    # Samun settings na mai amfani
    s = await get_settings(uid)
    
    if mode == "buy":
        header = f"🟢 **BUY {symbol}**\n\n💰 Price: **{price_text}**\n\nSelect amount to spend (USDC):"
        toggle_btn = InlineKeyboardButton("🔴 Switch to SELL", callback_data="toggle_to_sell")
        
        # Maballan Buy Amounts
        row1 = [
            InlineKeyboardButton(f"${s.buy_amt_1:g}", callback_data=f"exec_buy_{s.buy_amt_1}"),
            InlineKeyboardButton(f"${s.buy_amt_2:g}", callback_data=f"exec_buy_{s.buy_amt_2}")
        ]
        row2 = [
            InlineKeyboardButton(f"${s.buy_amt_3:g}", callback_data=f"exec_buy_{s.buy_amt_3}"),
            InlineKeyboardButton(f"${s.buy_amt_4:g}", callback_data=f"exec_buy_{s.buy_amt_4}")
        ]
    else:
        header = f"🔴 **SELL {symbol}**\n\n💰 Price: **{price_text}**\n\nSelect percentage of holdings to sell:"
        toggle_btn = InlineKeyboardButton("🟢 Switch to BUY", callback_data="toggle_to_buy")
        
        # Maballan Sell Percentages
        row1 = [
            InlineKeyboardButton(f"{s.sell_pct_1}%", callback_data=f"exec_sell_{s.sell_pct_1}"),
            InlineKeyboardButton(f"{s.sell_pct_2}%", callback_data=f"exec_sell_{s.sell_pct_2}")
        ]
        row2 = [
            InlineKeyboardButton(f"{s.sell_pct_3}%", callback_data=f"exec_sell_{s.sell_pct_3}"),
            InlineKeyboardButton(f"{s.sell_pct_4}%", callback_data=f"exec_sell_{s.sell_pct_4}")
        ]

    keyboard = [
        [toggle_btn],
        row1,
        row2,
        [InlineKeyboardButton("❌ Close / Cancel", callback_data="back")]
    ]
    
    markup = InlineKeyboardMarkup(keyboard)
    if is_new_message:
        await update.message.reply_text(header, reply_markup=markup, parse_mode=ParseMode.MARKDOWN)
    else:
        await query.edit_message_text(header, reply_markup=markup, parse_mode=ParseMode.MARKDOWN)

# ================= 4. TOGGLE BUY/SELL =================
async def toggle_trade_mode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    mode = context.user_data.get("trade_mode", "buy")
    
    if mode == "buy":
        context.user_data["trade_mode"] = "sell"
    else:
        context.user_data["trade_mode"] = "buy"
        
    await show_trading_panel(update, context)
    return AWAIT_TOKEN_ADDRESS

# ================= 5. EXECUTE TRADE =================
async def execute_trade_action(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer("⏳ Processing...")
    
    data = query.data
    uid = query.from_user.id
    mint = context.user_data.get("trade_mint")
    
    if not mint:
        await query.edit_message_text("❌ Session expired. Please send the token address again.")
        return ConversationHandler.END

    try:
        if data.startswith("exec_buy_"):
            amount = float(data.replace("exec_buy_", ""))
            await query.edit_message_text(f"⏳ Executing **Buy** for `${amount}`...", parse_mode=ParseMode.MARKDOWN)
            
            res = await buy_with_usdc(uid, mint, amount)
            if res.get("success"):
                await query.edit_message_text(f"✅ **Buy Successful!**\nTx: `{res['signature']}`", parse_mode=ParseMode.MARKDOWN)
            else:
                await query.edit_message_text(f"❌ **Buy Failed:**\n`{res.get('error')}`", parse_mode=ParseMode.MARKDOWN)

        elif data.startswith("exec_sell_"):
            pct = int(data.replace("exec_sell_", ""))
            await query.edit_message_text(f"⏳ Executing **Sell** for `{pct}%` of holdings...", parse_mode=ParseMode.MARKDOWN)
            
            # TODO: Kada ka manta da samun ainihin adadin token din da mutum yake da shi a wallet kafin ka sayar.
            # A nan muna tura adadi ne a matsayin misali (1000000 tokens).
            mock_amount_tokens = 1000000
            res = await sell_to_usdc(uid, mint, mock_amount_tokens)
            
            if res.get("success"):
                await query.edit_message_text(f"✅ **Sell Successful!**\nTx: `{res['signature']}`", parse_mode=ParseMode.MARKDOWN)
            else:
                await query.edit_message_text(f"❌ **Sell Failed:**\n`{res.get('error')}`", parse_mode=ParseMode.MARKDOWN)

    except Exception as e:
        await query.edit_message_text(f"❌ Error: `{str(e)}`", parse_mode=ParseMode.MARKDOWN)
        
    context.user_data.clear()
    return ConversationHandler.END

async def cancel_trade(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text("❌ Cancelled.")
    else:
        await update.message.reply_text("❌ Cancelled.")
    return ConversationHandler.END
