from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
from settings_manager import get_settings
from trade_engine import buy_with_usdc, sell_to_usdc
from fund_manager import get_token_balance
from tracker import record_buy, record_sell
from history import log_trade
from fee_manager import has_traded_before, record_trade

# ================= 1. MAIN TRADE MENU =================
async def trade_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    if query: await query.answer()
    context.user_data.clear()
    context.user_data["trade_mode"] = "market"
    context.user_data["side"] = "buy"
    context.user_data["toggle"] = "mcap"
    context.user_data["selected_amt"] = "$5"
    context.user_data["slip"] = 1.0
    context.user_data["tp"] = "Not Set"
    context.user_data["sl"] = "Not Set"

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
    try: await update.message.delete()
    except Exception: pass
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
    context.user_data["trade_mode"] = query.data.replace("switch_mode_", "")
    return await refresh_ui(update, context)

# ================= 2. MARKET UI =================
async def show_market_ui(update: Update, context: ContextTypes.DEFAULT_TYPE, is_new_message=False):
    query = update.callback_query
    if query and not is_new_message: await query.answer()
    mint, side, toggle = context.user_data.get("mint", "")[:4], context.user_data.get("side"), context.user_data.get("toggle")
    selected = context.user_data.get("selected_amt", "$5")
    slip = context.user_data.get("slip", 1.0)
    tp = context.user_data.get("tp", "Not Set")
    sl = context.user_data.get("sl", "Not Set")

    header = f"**{side.upper()} {mint}**\nCurrent {'Market Cap' if toggle == 'mcap' else 'Price'}: $105k [↔️]\n\n"
    
    if side == "buy":
        header += f"**Buy Amount** (Selected: {selected})"
        amts = [
            InlineKeyboardButton(f"{'✅' if selected == '$5' else ''} $5", callback_data="val_$5"), 
            InlineKeyboardButton(f"{'✅' if selected == '$10' else ''} $10", callback_data="val_$10"), 
            InlineKeyboardButton(f"{'✅' if selected == '$15' else ''} $15", callback_data="val_$15"), 
            InlineKeyboardButton(f"{'✅' if selected == '$20' else ''} $20", callback_data="val_$20"), 
            InlineKeyboardButton("✏️", callback_data="custom_input_amt")
        ]
        buttons = [
            [InlineKeyboardButton("✳️ MARKET", callback_data="switch_mode_market"), InlineKeyboardButton("LIMIT", callback_data="switch_mode_limit")],
            [InlineKeyboardButton("🟢 Buy", callback_data="side_buy"), InlineKeyboardButton("Sell", callback_data="side_sell")], 
            amts
        ]
    else:
        header += f"**Sell Amount** (Selected: {selected})"
        pcts = [
            InlineKeyboardButton(f"{'✅' if selected == '25%' else ''} 25%", callback_data="val_25%"), 
            InlineKeyboardButton(f"{'✅' if selected == '50%' else ''} 50%", callback_data="val_50%"), 
            InlineKeyboardButton(f"{'✅' if selected == '75%' else ''} 75%", callback_data="val_75%"), 
            InlineKeyboardButton(f"{'✅' if selected == '100%' else ''} 100%", callback_data="val_100%"), 
            InlineKeyboardButton("✏️", callback_data="custom_input_amt")
        ]
        buttons = [
            [InlineKeyboardButton("✳️ MARKET", callback_data="switch_mode_market"), InlineKeyboardButton("LIMIT", callback_data="switch_mode_limit")],
            [InlineKeyboardButton("Buy", callback_data="side_buy"), InlineKeyboardButton("🔴 Sell", callback_data="side_sell")], 
            pcts
        ]

    slip_row = [InlineKeyboardButton("➖", callback_data="dec_slip"), InlineKeyboardButton(f"Slippage: {slip}%", callback_data="noop"), InlineKeyboardButton("➕", callback_data="inc_slip")]

    buttons += [
        [InlineKeyboardButton(f"Take Profit (TP1): {tp}", callback_data="set_tp"), InlineKeyboardButton("＋ Add TP", callback_data="add_tp")],
        [InlineKeyboardButton(f"Stop Loss (SL): {sl}", callback_data="set_sl")],
        slip_row, 
        [InlineKeyboardButton("📊 Chart", callback_data="chart")], 
        [InlineKeyboardButton("⬅️ Back", callback_data="back_to_trade"), InlineKeyboardButton("Confirm", callback_data="confirm_market")]
    ]
    await send_ui(update, context, header, buttons, is_new_message)

# ================= 3. LIMIT UI =================
async def show_limit_ui(update: Update, context: ContextTypes.DEFAULT_TYPE, is_new_message=False):
    query = update.callback_query
    if query and not is_new_message: await query.answer()
    mint, side, toggle = context.user_data.get("mint", "")[:4], context.user_data.get("side"), context.user_data.get("toggle")
    slip = context.user_data.get("slip", 1.0)
    tp = context.user_data.get("tp", "Not Set")
    sl = context.user_data.get("sl", "Not Set")
    
    header = f"**{side.upper()} LIMIT {mint}**\nCurrent {'Mcap' if toggle == 'mcap' else 'Price'}: $105k [↔️]\n\nEntry: $100k\nTP1: {tp}\nSL: {sl}\nExpiry: 8h"
    
    slip_row = [InlineKeyboardButton("➖", callback_data="dec_slip"), InlineKeyboardButton(f"Slippage: {slip}%", callback_data="noop"), InlineKeyboardButton("➕", callback_data="inc_slip")]

    buttons = [
        [InlineKeyboardButton("MARKET", callback_data="switch_mode_market"), InlineKeyboardButton("✳️ LIMIT", callback_data="switch_mode_limit")],
        [InlineKeyboardButton("🟢 Buy", callback_data="side_buy"), InlineKeyboardButton("Sell", callback_data="side_sell")],
        [InlineKeyboardButton("✅ $5", callback_data="val_$5"), InlineKeyboardButton("$10", callback_data="val_$10"), InlineKeyboardButton("$15", callback_data="val_$15"), InlineKeyboardButton("✏️", callback_data="custom_input_amt")],
        [InlineKeyboardButton("Set Entry", callback_data="set_entry"), InlineKeyboardButton(f"Set TP: {tp}", callback_data="set_tp"), InlineKeyboardButton(f"Set SL: {sl}", callback_data="set_sl")],
        [InlineKeyboardButton("＋ Add TP", callback_data="add_tp"), InlineKeyboardButton("Expiry", callback_data="set_expiry")],
        slip_row,
        [InlineKeyboardButton("📊 Chart", callback_data="chart")], 
        [InlineKeyboardButton("⬅️ Back", callback_data="back_to_trade"), InlineKeyboardButton("Create Order", callback_data="confirm_limit"), InlineKeyboardButton("🔄", callback_data="refresh_ui")]
    ]
    await send_ui(update, context, header, buttons, is_new_message)

# ================= 4. HANDLERS =================
async def select_amount(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()
    context.user_data["selected_amt"] = query.data.replace("val_", "")
    return await refresh_ui(update, context)

async def custom_amount_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("✏️ **Send custom amount** (e.g., `7.5`):\n\n/cancel to abort.")
    return "AWAIT_CUSTOM_AMT"

async def custom_amount_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    amount = update.message.text.strip()
    try: await update.message.delete()
    except Exception: pass
    context.user_data["selected_amt"] = f"${amount}"
    await update.message.reply_text(f"✅ Amount set to {amount}")
    return await refresh_ui(update, context, is_new_message=True)

async def adjust_slippage(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()
    action = query.data
    current_slip = context.user_data.get("slip", 1.0)
    
    if action == "inc_slip": current_slip += 0.5
    elif action == "dec_slip": current_slip -= 0.5
        
    current_slip = max(0.1, min(current_slip, 50.0))
    context.user_data["slip"] = current_slip
    return await refresh_ui(update, context)

async def noop_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()
    return await refresh_ui(update, context)

# --- Sabbin Handlers na TP/SL ---
async def tp_input_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("🎯 **Set Take Profit (TP)**\n\nSend the price (e.g., `0.005`) or percentage (e.g., `+50%`):\n\n/cancel to abort.")
    return "AWAIT_TP_VALUE"

async def tp_input_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    val = update.message.text.strip()
    context.user_data["tp"] = val
    await update.message.reply_text(f"✅ TP set to {val}")
    return await refresh_ui(update, context, is_new_message=True)

async def sl_input_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("🛑 **Set Stop Loss (SL)**\n\nSend the price (e.g., `0.001`) or percentage (e.g., `-20%`):\n\n/cancel to abort.")
    return "AWAIT_SL_VALUE"

async def sl_input_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    val = update.message.text.strip()
    context.user_data["sl"] = val
    await update.message.reply_text(f"✅ SL set to {val}")
    return await refresh_ui(update, context, is_new_message=True)

async def add_tp_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("➕ **Add TP (TP2)**\n\nSend the price or percentage for TP2:\n\n/cancel to abort.")
    return "AWAIT_ADD_TP_VALUE"

async def add_tp_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    val = update.message.text.strip()
    context.user_data["tp2"] = val
    await update.message.reply_text(f"✅ TP2 set to {val}")
    return await refresh_ui(update, context, is_new_message=True)

async def cancel_conv(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    await update.message.reply_text("❌ Cancelled.")
    return ConversationHandler.END

async def not_ready(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer("This feature is coming soon!", show_alert=True)
    return await refresh_ui(update, context)

# --- Confirm Trade Handler ---
async def confirm_trade(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()
    
    uid = query.from_user.id
    mint = context.user_data.get("mint")
    side = context.user_data.get("side")
    amount_str = context.user_data.get("selected_amt", "$5")
    slip = context.user_data.get("slip", 1.0)
    
    if not mint:
        await query.edit_message_text("❌ Error: Missing token. Please start over.")
        return ConversationHandler.END
        
    await query.edit_message_text(f"⏳ **Processing {side.upper()}...**\n\nPlease wait...", parse_mode=ParseMode.MARKDOWN)

    try:
        if side == "buy":
            amount_usdc = float(amount_str.replace("$", ""))
            res = await buy_with_usdc(uid, mint, amount_usdc)
            if res.get("success"):
                first_trade = not await has_traded_before(uid)
                fee, _ = await record_trade(uid, res["signature"], amount_usdc, is_first_trade=first_trade)
                await record_buy(uid, mint, mint[:6], 1000000, 1.0, amount_usdc, amount_usdc)
                await log_trade(user_id=uid, trade_id=res["signature"], side="buy", token_mint=mint, token_symbol=mint[:6], amount_raw=1000000, amount_ui=1.0, price_usd=amount_usdc, total_usdc=amount_usdc, fee_usdc=fee, slippage_bps=int(slip*100), tx_signature=res["signature"])
        else:
            token_balance = await get_token_balance(uid, mint)
            if token_balance <= 0:
                await query.edit_message_text("❌ Error: You do not have this token.")
                return ConversationHandler.END
            if amount_str.endswith("%"):
                pct = float(amount_str.replace("%", "")) / 100
                amount_tokens = int(token_balance * pct)
            else:
                amount_tokens = int(float(amount_str))
            res = await sell_to_usdc(uid, mint, amount_tokens)
            if res.get("success"):
                await record_sell(uid, mint, amount_tokens, amount_tokens / 1_000_000, 0)
                await log_trade(user_id=uid, trade_id=res["signature"], side="sell", token_mint=mint, token_symbol=mint[:6], amount_raw=amount_tokens, amount_ui=amount_tokens / 1_000_000, price_usd=0, total_usdc=0, fee_usdc=0, slippage_bps=int(slip*100), tx_signature=res["signature"])

        if res.get("success"):
            await query.edit_message_text(f"✅ **{side.upper()} Successful!**\n\nToken: `{mint[:6]}...`\nAmount: `{amount_str}`\nTx: [{res['signature'][:10]}...](https://solscan.io/tx/{res['signature']}?cluster=devnet)", parse_mode=ParseMode.MARKDOWN, disable_web_page_preview=True)
        else:
            await query.edit_message_text(f"❌ **{side.upper()} Failed**\n\nError: `{res.get('error')}`", parse_mode=ParseMode.MARKDOWN)
    except Exception as e:
        await query.edit_message_text(f"❌ **Error:**\n`{str(e)}`", parse_mode=ParseMode.MARKDOWN)
        
    return ConversationHandler.END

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

async def show_chart(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    mint = context.user_data.get("mint")
    if not mint: return await query.message.reply_text("❌ No token selected.")
    url = f"https://dexscreener.com/solana/{mint}"
    await query.message.reply_text(f"📊 **Chart for {mint[:6]}...**\n\n[Click here to view the chart]({url})", parse_mode=ParseMode.MARKDOWN, disable_web_page_preview=False)
