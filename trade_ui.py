from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
from settings_manager import get_settings

# ================= 1. MAIN TRADE MENU =================
async def trade_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    if query: await query.answer()
    context.user_data.clear()
    context.user_data["trade_mode"] = "market" # Default

    text = "💱 **Trade / Swap**\n\nSelect a trading mode:"
    keyboard = [
        [InlineKeyboardButton("✳️ Market", callback_data="mode_market"), InlineKeyboardButton("Limit", callback_data="mode_limit"), InlineKeyboardButton("Swap", callback_data="mode_swap")],
        [InlineKeyboardButton("⬅️ Back", callback_data="back")]
    ]
    if query:
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    else:
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    return "AWAIT_TOKEN"

async def select_mode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()
    context.user_data["trade_mode"] = query.data.replace("mode_", "")
    
    text = "💱 **Trade / Swap**\n\nSend the **Token Mint Address** you want to trade:"
    keyboard = [[InlineKeyboardButton("⬅️ Back", callback_data="back_to_trade")]]
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    return "AWAIT_TOKEN"

async def back_to_trade(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    return await trade_menu(update, context)

# ================= 2. UI GENERATORS =================
async def show_market_ui(update: Update, context: ContextTypes.DEFAULT_TYPE, is_new_message=False):
    query = update.callback_query
    if query and not is_new_message: await query.answer()

    uid = query.from_user.id if query else update.effective_user.id
    mint = context.user_data.get("mint", "")
    side = context.user_data.get("side", "buy")
    toggle = context.user_data.get("toggle", "mcap")
    s = await get_settings(uid)

    header = f"**{side.upper()} {mint[:4]}**\n\nCurrent {'Market Cap' if toggle == 'mcap' else 'Price'}: $105k [↔️]\n\n"

    if side == "buy":
        header += "**Buy Amount**\n"
        amts = [InlineKeyboardButton(f"${s.buy_amt_1:g}", callback_data=f"m_amt_{s.buy_amt_1}"), InlineKeyboardButton(f"${s.buy_amt_2:g}", callback_data=f"m_amt_{s.buy_amt_2}"), InlineKeyboardButton(f"${s.buy_amt_3:g}", callback_data=f"m_amt_{s.buy_amt_3}"), InlineKeyboardButton(f"${s.buy_amt_4:g}", callback_data=f"m_amt_{s.buy_amt_4}")]
        keyboard = [
            [InlineKeyboardButton("🟢 Buy", callback_data="side_buy"), InlineKeyboardButton("Sell", callback_data="side_sell")],
            amts + [InlineKeyboardButton("✏️", callback_data="m_custom_amt")],
            [InlineKeyboardButton("Take Profit (TP1): 100%", callback_data="m_tp"), InlineKeyboardButton("＋ Add TP", callback_data="m_add_tp")],
            [InlineKeyboardButton("Stop Loss (SL): 100%", callback_data="m_sl")],
            [InlineKeyboardButton("Slippage: 1%", callback_data="m_slip")],
            [InlineKeyboardButton("📊 Chart", callback_data="chart")],
            [InlineKeyboardButton("⬅️ Back", callback_data="back_to_trade"), InlineKeyboardButton("🟢 Confirm", callback_data="m_confirm")]
        ]
    else:
        header += "**Sell Amount**\n"
        pcts = [InlineKeyboardButton(f"{s.sell_pct_1}%", callback_data=f"m_pct_{s.sell_pct_1}"), InlineKeyboardButton(f"{s.sell_pct_2}%", callback_data=f"m_pct_{s.sell_pct_2}"), InlineKeyboardButton(f"{s.sell_pct_3}%", callback_data=f"m_pct_{s.sell_pct_3}"), InlineKeyboardButton(f"{s.sell_pct_4}%", callback_data=f"m_pct_{s.sell_pct_4}")]
        keyboard = [
            [InlineKeyboardButton("Buy", callback_data="side_buy"), InlineKeyboardButton("🔴 Sell", callback_data="side_sell")],
            pcts + [InlineKeyboardButton("✏️", callback_data="m_custom_pct")],
            [InlineKeyboardButton("Take Profit (TP1): 100%", callback_data="m_tp"), InlineKeyboardButton("＋ Add TP", callback_data="m_add_tp")],
            [InlineKeyboardButton("Stop Loss (SL): 100%", callback_data="m_sl")],
            [InlineKeyboardButton("Slippage: 1%", callback_data="m_slip")],
            [InlineKeyboardButton("📊 Chart", callback_data="chart")],
            [InlineKeyboardButton("⬅️ Back", callback_data="back_to_trade"), InlineKeyboardButton("🔴 Confirm", callback_data="m_confirm")]
        ]

    markup = InlineKeyboardMarkup(keyboard)
    if is_new_message: await update.message.reply_text(header, reply_markup=markup, parse_mode=ParseMode.MARKDOWN)
    else: await query.edit_message_text(header, reply_markup=markup, parse_mode=ParseMode.MARKDOWN)
    return "AWAIT_TOKEN"

async def show_swap_ui(update: Update, context: ContextTypes.DEFAULT_TYPE, is_new_message=False):
    query = update.callback_query
    if query and not is_new_message: await query.answer()
    side = context.user_data.get("side", "buy")
    
    header = f"**Swap {side.upper()}**\n\nCurrent Market Cap: $100k [↔️]\n\n**You Pay**\n[ Enter Amount ]\n**You Receive**\nEstimated Token: 0.00\n\n**Slippage**\n0.5% | 1% | 2% | Custom\n\n**Transaction Details**\nPrice Impact: 0.00%\nNetwork Fee: Est."
    
    keyboard = [
        [InlineKeyboardButton("🟩 Buy", callback_data="side_buy"), InlineKeyboardButton("Sell", callback_data="side_sell")],
        [InlineKeyboardButton("0.5 SOL", callback_data="sw_amt_0.5"), InlineKeyboardButton("1 SOL", callback_data="sw_amt_1"), InlineKeyboardButton("2 SOL", callback_data="sw_amt_2"), InlineKeyboardButton("✏️", callback_data="sw_custom_amt")],
        [InlineKeyboardButton("Slippage: 1%", callback_data="sw_slip")],
        [InlineKeyboardButton("📊 Chart", callback_data="chart")],
        [InlineKeyboardButton("⬅️ Back", callback_data="back_to_trade"), InlineKeyboardButton("🚀 Confirm", callback_data="sw_confirm")]
    ]
    markup = InlineKeyboardMarkup(keyboard)
    if is_new_message: await update.message.reply_text(header, reply_markup=markup, parse_mode=ParseMode.MARKDOWN)
    else: await query.edit_message_text(header, reply_markup=markup, parse_mode=ParseMode.MARKDOWN)
    return "AWAIT_TOKEN"

async def show_limit_ui(update: Update, context: ContextTypes.DEFAULT_TYPE, is_new_message=False):
    query = update.callback_query
    if query and not is_new_message: await query.answer()
    side = context.user_data.get("side", "buy")
    
    header = f"**{side.upper()} LIMIT**\n\nCurrent Market Cap: $105k [↔️]\nEntry: $100k (100,000 tokens)\n\nTP1: Mcap $150k / +50%\nSL: Mcap $75k / -25%\nExpiry: 8h"
    
    keyboard = [
        [InlineKeyboardButton("🟢 Buy", callback_data="side_buy"), InlineKeyboardButton("Sell", callback_data="side_sell")],
        [InlineKeyboardButton("$5", callback_data="li_amt_5"), InlineKeyboardButton("$10", callback_data="li_amt_10"), InlineKeyboardButton("$15", callback_data="li_amt_15"), InlineKeyboardButton("✏️", callback_data="li_custom")],
        [InlineKeyboardButton("＋ Add TP", callback_data="li_add_tp"), InlineKeyboardButton("📊 Chart", callback_data="chart")],
        [InlineKeyboardButton("⬅️ Back", callback_data="back_to_trade"), InlineKeyboardButton("Create Order", callback_data="li_confirm"), InlineKeyboardButton("🔄", callback_data="li_refresh")]
    ]
    markup = InlineKeyboardMarkup(keyboard)
    if is_new_message: await update.message.reply_text(header, reply_markup=markup, parse_mode=ParseMode.MARKDOWN)
    else: await query.edit_message_text(header, reply_markup=markup, parse_mode=ParseMode.MARKDOWN)
    return "AWAIT_TOKEN"

# ================= 3. CALLBACK HANDLERS =================
async def toggle_side(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    context.user_data["side"] = query.data.replace("side_", "")
    mode = context.user_data.get("trade_mode")
    if mode == "market": await show_market_ui(update, context)
    elif mode == "swap": await show_swap_ui(update, context)
    elif mode == "limit": await show_limit_ui(update, context)
    return "AWAIT_TOKEN"

async def receive_token_address(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    mint = update.message.text.strip()
    if len(mint) < 32:
        await update.message.reply_text("❌ Invalid Token Address. Try again:")
        return "AWAIT_TOKEN"
    
    context.user_data["mint"] = mint
    context.user_data["side"] = "buy"
    
    mode = context.user_data.get("trade_mode")
    if mode == "market": await show_market_ui(update, context, is_new_message=True)
    elif mode == "swap": await show_swap_ui(update, context, is_new_message=True)
    elif mode == "limit": await show_limit_ui(update, context, is_new_message=True)
    return "AWAIT_TOKEN"
