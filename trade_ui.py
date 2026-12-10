from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
from settings_manager import get_settings

# ================= 1. MAIN TRADE MENU =================
async def trade_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    if query: await query.answer()
    context.user_data.clear()
    context.user_data["trade_mode"] = "market"
    context.user_data["side"] = "buy"
    context.user_data["toggle"] = "mcap"

    text = "Please Send the **Token Mint Address** you want to trade:"
    keyboard = [[InlineKeyboardButton("⬅️ Back", callback_data="back")]]
    
    if query: await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    else: await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    return "AWAIT_TOKEN"

async def back_to_trade(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    return await trade_menu(update, context)

async def receive_token_address(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    mint = update.message.text.strip()
    if len(mint) < 32:
        await update.message.reply_text("❌ Invalid Token Address. Try again:")
        return "AWAIT_TOKEN"
    
    # Goge tsohon sakon da aka tura address din domin ya duba tsafta
    try:
        await update.message.delete()
    except Exception:
        pass

    context.user_data["mint"] = mint
    return await refresh_ui(update, context, is_new_message=True)

async def refresh_ui(update: Update, context: ContextTypes.DEFAULT_TYPE, is_new_message=False):
    mode = context.user_data.get("trade_mode", "market")
    if mode == "market": return await show_market_ui(update, context, is_new_message)
    elif mode == "limit": return await show_limit_ui(update, context, is_new_message)
    return "AWAIT_TOKEN"

async def switch_mode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()
    new_mode = query.data.replace("switch_mode_", "")
    context.user_data["trade_mode"] = new_mode
    return await refresh_ui(update, context)

# ================= 2. MARKET UI =================
async def show_market_ui(update: Update, context: ContextTypes.DEFAULT_TYPE, is_new_message=False):
    query = update.callback_query
    if query and not is_new_message: await query.answer()
    mint, side, toggle = context.user_data.get("mint", "")[:4], context.user_data.get("side"), context.user_data.get("toggle")

    header = f"**{side.upper()} {mint}**\nCurrent {'Market Cap' if toggle == 'mcap' else 'Price'}: $105k [↔️]\n\n"
    
    if side == "buy":
        header += "**Buy Amount**"
        # Anan na saka $5 $10 $15 $20 kai tsaye ba tare da Settings ba
        amts = [
            InlineKeyboardButton("✅ $5", callback_data="val_5"), 
            InlineKeyboardButton("$10", callback_data="val_10"), 
            InlineKeyboardButton("$15", callback_data="val_15"), 
            InlineKeyboardButton("$20", callback_data="val_20"), 
            InlineKeyboardButton("✏️", callback_data="custom_input_amt")
        ]
        buttons = [
            [InlineKeyboardButton("✳️ MARKET", callback_data="switch_mode_market"), InlineKeyboardButton("LIMIT", callback_data="switch_mode_limit")],
            [InlineKeyboardButton("🟢 Buy", callback_data="side_buy"), InlineKeyboardButton("Sell", callback_data="side_sell")], 
            amts
        ]
    else:
        header += "**Sell Amount**"
        # Anan na saka 25%, 50%, 75%, 100% kai tsaye
        pcts = [
            InlineKeyboardButton("✅ 25%", callback_data="val_25"), 
            InlineKeyboardButton("50%", callback_data="val_50"), 
            InlineKeyboardButton("75%", callback_data="val_75"), 
            InlineKeyboardButton("100%", callback_data="val_100"), 
            InlineKeyboardButton("✏️", callback_data="custom_input_amt")
        ]
        buttons = [
            [InlineKeyboardButton("✳️ MARKET", callback_data="switch_mode_market"), InlineKeyboardButton("LIMIT", callback_data="switch_mode_limit")],
            [InlineKeyboardButton("Buy", callback_data="side_buy"), InlineKeyboardButton("🔴 Sell", callback_data="side_sell")], 
            pcts
        ]

    buttons += [
        [InlineKeyboardButton("Take Profit (TP1): 100%", callback_data="set_tp"), InlineKeyboardButton("＋ Add TP", callback_data="add_tp")],
        [InlineKeyboardButton("Stop Loss (SL): 100%", callback_data="set_sl"), InlineKeyboardButton("Slippage: 1%", callback_data="set_slip")],
        [InlineKeyboardButton("📊 Chart", callback_data="chart")], 
        [InlineKeyboardButton("⬅️ Back", callback_data="back_to_trade"), InlineKeyboardButton("Confirm", callback_data="confirm_market")]
    ]
    await send_ui(update, context, header, buttons, is_new_message)

# ================= 3. LIMIT UI =================
async def show_limit_ui(update: Update, context: ContextTypes.DEFAULT_TYPE, is_new_message=False):
    query = update.callback_query
    if query and not is_new_message: await query.answer()
    mint, side, toggle = context.user_data.get("mint", "")[:4], context.user_data.get("side"), context.user_data.get("toggle")
    
    header = f"**{side.upper()} LIMIT {mint}**\nCurrent {'Mcap' if toggle == 'mcap' else 'Price'}: $105k [↔️]\n\nEntry: $100k\nTP1: $150k (+50%)\nSL: $75k (-25%)\nExpiry: 8h"
    
    buttons = [
        [InlineKeyboardButton("MARKET", callback_data="switch_mode_market"), InlineKeyboardButton("✳️ LIMIT", callback_data="switch_mode_limit")],
        [InlineKeyboardButton("🟢 Buy", callback_data="side_buy"), InlineKeyboardButton("Sell", callback_data="side_sell")],
        [InlineKeyboardButton("✅ $5", callback_data="val_5"), InlineKeyboardButton("$10", callback_data="val_10"), InlineKeyboardButton("$15", callback_data="val_15"), InlineKeyboardButton("✏️", callback_data="custom_input_amt")],
        [InlineKeyboardButton("Set Entry", callback_data="set_entry"), InlineKeyboardButton("Set TP", callback_data="set_tp"), InlineKeyboardButton("Set SL", callback_data="set_sl")],
        [InlineKeyboardButton("＋ Add TP", callback_data="add_tp"), InlineKeyboardButton("Expiry", callback_data="set_expiry")],
        [InlineKeyboardButton("📊 Chart", callback_data="chart")], 
        [InlineKeyboardButton("⬅️ Back", callback_data="back_to_trade"), InlineKeyboardButton("Create Order", callback_data="confirm_limit"), InlineKeyboardButton("🔄", callback_data="refresh_ui")]
    ]
    await send_ui(update, context, header, buttons, is_new_message)

# ================= HELPER FUNCTIONS =================
async def send_ui(update, context, text, buttons, is_new_message):
    markup = InlineKeyboardMarkup(buttons)
    if is_new_message or not update.callback_query:
        await update.message.reply_text(text, reply_markup=markup, parse_mode=ParseMode.MARKDOWN)
    else:
        await update.callback_query.edit_message_text(text, reply_markup=markup, parse_mode=ParseMode.MARKDOWN)
    return "AWAIT_TOKEN"

async def toggle_side(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    context.user_data["side"] = query.data.replace("side_", "")
    return await refresh_ui(update, context)

async def toggle_mcap_price(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer("Toggled!")
    context.user_data["toggle"] = "price" if context.user_data.get("toggle") == "mcap" else "mcap"
    return await refresh_ui(update, context)

# ================= 4. CHART HANDLER =================
async def show_chart(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    mint = context.user_data.get("mint")
    if not mint:
        return await query.message.reply_text("❌ No token selected.")
    
    url = f"https://dexscreener.com/solana/{mint}"
    await query.message.reply_text(
        f"📊 **Chart for {mint[:6]}...**\n\n[Click here to view the chart on DexScreener]({url})",
        parse_mode=ParseMode.MARKDOWN,
        disable_web_page_preview=False
    )
