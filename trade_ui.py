import re
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
from settings_manager import get_settings
from trade_engine import buy_with_usdc, sell_to_usdc
from fund_manager import get_token_balance
from tracker import record_buy, record_sell
from history import log_trade
from fee_manager import has_traded_before, record_trade
from price_feed import get_token_data

def is_valid_pct(text):
    return bool(re.match(r'^[+-]?\d+(\.\d+)?%?$', text.strip()))

async def trade_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    if query: await query.answer()
    
    context.user_data.clear()
    context.user_data["trade_mode"] = "market"
    context.user_data["side"] = "buy"
    context.user_data["toggle"] = "mcap"
    context.user_data["selected_amt"] = "$5"
    context.user_data["slip"] = 1.0
    context.user_data["tps"] = [{"pct": "+50%", "token": "100%"}]
    context.user_data["sl"] = "Not Set"
    context.user_data["sl_token_pct"] = "00%"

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
    
    try:
        # An saka await a nan domin get_token_data tana async ce
        token_data = await get_token_data(mint)
        context.user_data["mcap"] = token_data["mcap"]
        context.user_data["price"] = token_data["price"]
        context.user_data["symbol"] = token_data["symbol"]
    except Exception as e:
        await update.message.reply_text(f"❌ Error fetching token data: `{e}`", parse_mode=ParseMode.MARKDOWN)
        return "AWAIT_TOKEN"
    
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

async def generate_tp_buttons(context):
    tps = context.user_data.get("tps", [])
    buttons = []
    for i, tp in enumerate(tps):
        buttons.append([InlineKeyboardButton(f"🎯 TP{i+1}: {tp['pct']}", callback_data=f"edit_tp_{i}"), InlineKeyboardButton(f"{tp['token']}", callback_data=f"edit_tp_token_{i}")])
    return buttons

async def show_market_ui(update: Update, context: ContextTypes.DEFAULT_TYPE, is_new_message=False):
    symbol = context.user_data.get("symbol", "TOKEN")
    side = context.user_data.get("side", "buy")
    toggle = context.user_data.get("toggle", "mcap")
    selected = context.user_data.get("selected_amt", "$5")
    slip = context.user_data.get("slip", 1.0)
    sl = context.user_data.get("sl", "Not Set")
    sl_token_pct = context.user_data.get("sl_token_pct", "00%")
    tps = context.user_data.get("tps", [])
    
    mcap = context.user_data.get("mcap", 0)
    price = context.user_data.get("price", 0)

    if toggle == "mcap":
        display_val = f"${mcap:,.0f}" if mcap > 0 else "Unknown"
        header = f"**{side.upper()} {symbol}**\nCurrent Market Cap: {display_val} [↔️]\n\n"
    else:
        display_val = f"${price:.6f}" if price > 0 else "Unknown"
        header = f"**{side.upper()} {symbol}**\nCurrent Price: {display_val} [↔️]\n\n"
    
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

    tp_buttons = await generate_tp_buttons(context)
    buttons.extend(tp_buttons)

    sl_row = [InlineKeyboardButton(f"🛑 SL: {sl}", callback_data="set_sl"), InlineKeyboardButton(f"{sl_token_pct}", callback_data="set_sl_token_pct")]
    buttons.append(sl_row)

    row_add = []
    if len(tps) < 3:
        row_add.append(InlineKeyboardButton("＋ Add TP", callback_data="add_tp"))
    if len(tps) > 1:
        row_add.append(InlineKeyboardButton("－ Remove TP", callback_data="remove_tp"))
    row_add.append(InlineKeyboardButton("📊 Chart", callback_data="chart"))
    buttons.append(row_add)

    buttons += [
        [InlineKeyboardButton("➖", callback_data="dec_slip"), InlineKeyboardButton(f"Slippage: {slip}%", callback_data="noop"), InlineKeyboardButton("➕", callback_data="inc_slip")],
        [InlineKeyboardButton("⬅️ Back", callback_data="back_to_trade"), InlineKeyboardButton("🚀 Confirm", callback_data="confirm_market")]
    ]
    await send_ui(update, context, header, buttons, is_new_message)

async def show_market_ui(update: Update, context: ContextTypes.DEFAULT_TYPE, is_new_message=False):
    symbol = context.user_data.get("symbol", "TOKEN")
    side = context.user_data.get("side", "buy")
    toggle = context.user_data.get("toggle", "mcap")
    selected = context.user_data.get("selected_amt", "$5")
    slip = context.user_data.get("slip", 1.0)
    sl = context.user_data.get("sl", "Not Set")
    sl_token_pct = context.user_data.get("sl_token_pct", "00%")
    tps = context.user_data.get("tps", [])
    
    mcap = context.user_data.get("mcap", 0)
    price = context.user_data.get("price", 0)

    if toggle == "mcap":
        display_val = f"${mcap:,.0f}" if mcap > 0 else "Unknown"
        header = f"**{side.upper()} {symbol}**\nCurrent Market Cap: {display_val} [↔️]\n\n"
    else:
        display_val = f"${price:.6f}" if price > 0 else "Unknown"
        header = f"**{side.upper()} {symbol}**\nCurrent Price: {display_val} [↔️]\n\n"
    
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

    tp_buttons = await generate_tp_buttons(context)
    buttons.extend(tp_buttons)

    sl_row = [InlineKeyboardButton(f"🛑 SL: {sl}", callback_data="set_sl"), InlineKeyboardButton(f"{sl_token_pct}", callback_data="set_sl_token_pct")]
    buttons.append(sl_row)

    row_add = []
    if len(tps) < 3:
        row_add.append(InlineKeyboardButton("＋ Add TP", callback_data="add_tp"))
    if len(tps) > 1:
        row_add.append(InlineKeyboardButton("－ Remove TP", callback_data="remove_tp"))
    row_add.append(InlineKeyboardButton("📊 Chart", callback_data="chart"))
    buttons.append(row_add)

    buttons += [
        [InlineKeyboardButton("➖", callback_data="dec_slip"), InlineKeyboardButton(f"Slippage: {slip}%", callback_data="noop"), InlineKeyboardButton("➕", callback_data="inc_slip")],
        [InlineKeyboardButton("⬅️ Back", callback_data="back_to_trade"), InlineKeyboardButton("🚀 Confirm", callback_data="confirm_market")]
    ]
    
    # GYARA A NAN 👇
    return await send_ui(update, context, header, buttons, is_new_message)

async def show_limit_ui(update: Update, context: ContextTypes.DEFAULT_TYPE, is_new_message=False):
    symbol = context.user_data.get("symbol", "TOKEN")
    side = context.user_data.get("side", "buy")
    toggle = context.user_data.get("toggle", "mcap")
    slip = context.user_data.get("slip", 1.0)
    sl = context.user_data.get("sl", "Not Set")
    sl_token_pct = context.user_data.get("sl_token_pct", "00%")
    tps = context.user_data.get("tps", [])
    
    mcap = context.user_data.get("mcap", 0)
    price = context.user_data.get("price", 0)

    if toggle == "mcap":
        display_val = f"${mcap:,.0f}" if mcap > 0 else "Unknown"
        header = f"**{side.upper()} LIMIT {symbol}**\nCurrent Mcap: {display_val} [↔️]\n\nExpiry: 8h"
    else:
        display_val = f"${price:.6f}" if price > 0 else "Unknown"
        header = f"**{side.upper()} LIMIT {symbol}**\nCurrent Price: {display_val} [↔️]\n\nExpiry: 8h"
    
    buttons = [
        [InlineKeyboardButton("MARKET", callback_data="switch_mode_market"), InlineKeyboardButton("✳️ LIMIT", callback_data="switch_mode_limit")],
        [InlineKeyboardButton("🟢 Buy", callback_data="side_buy"), InlineKeyboardButton("Sell", callback_data="side_sell")],
        [InlineKeyboardButton("✅ $5", callback_data="val_$5"), InlineKeyboardButton("$10", callback_data="val_$10"), InlineKeyboardButton("$15", callback_data="val_$15"), InlineKeyboardButton("✏️", callback_data="custom_input_amt")]
    ]

    tp_buttons = await generate_tp_buttons(context)
    buttons.extend(tp_buttons)
    buttons.append([InlineKeyboardButton(f"🛑 SL: {sl}", callback_data="set_sl"), InlineKeyboardButton(f"{sl_token_pct}", callback_data="set_sl_token_pct")])
    
    row_add = []
    if len(tps) < 3:
        row_add.append(InlineKeyboardButton("＋ Add TP", callback_data="add_tp"))
    if len(tps) > 1:
        row_add.append(InlineKeyboardButton("－ Remove TP", callback_data="remove_tp"))
    row_add.append(InlineKeyboardButton("📊 Chart", callback_data="chart"))
    buttons.append(row_add)

    buttons += [
        [InlineKeyboardButton("➖", callback_data="dec_slip"), InlineKeyboardButton(f"Slippage: {slip}%", callback_data="noop"), InlineKeyboardButton("➕", callback_data="inc_slip")],
        [InlineKeyboardButton("⬅️ Back", callback_data="back_to_trade"), InlineKeyboardButton("🚀 Create Order", callback_data="confirm_limit"), InlineKeyboardButton("🔄", callback_data="refresh_ui")]
    ]
    
    return await send_ui(update, context, header, buttons, is_new_message)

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

async def set_sl_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("🛑 **Set Stop Loss (SL) Percentage** (e.g., `-30%`):\n\n/cancel to abort.")
    return "AWAIT_SL_PCT"

async def set_sl_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    val = update.message.text.strip()
    if not is_valid_pct(val):
        await update.message.reply_text("❌ Invalid format. Please send a valid percentage (e.g., -30%).")
        return "AWAIT_SL_PCT"
    
    context.user_data["sl"] = val
    await update.message.reply_text(f"✅ SL set to {val}")
    return await refresh_ui(update, context, is_new_message=True)

async def set_sl_token_pct_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("🛑 **Set SL Token Percentage** (e.g., `100%`):\n\n/cancel to abort.")
    return "AWAIT_SL_TOKEN_PCT"

async def set_sl_token_pct_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    val = update.message.text.strip()
    if not is_valid_pct(val):
        await update.message.reply_text("❌ Invalid format. Please send a valid percentage (e.g., 100%).")
        return "AWAIT_SL_TOKEN_PCT"
        
    context.user_data["sl_token_pct"] = val
    await update.message.reply_text(f"✅ SL Token % set to {val}")
    return await refresh_ui(update, context, is_new_message=True)

async def add_tp_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("🎯 **Add TP**\n\nSend the **Price Percentage** (e.g., `+50%`):\n\n/cancel to abort.")
    return "AWAIT_ADD_TP_PCT"

async def add_tp_pct_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    val = update.message.text.strip()
    if not is_valid_pct(val):
        await update.message.reply_text("❌ Invalid format. Please send a valid percentage (e.g., +50%).")
        return "AWAIT_ADD_TP_PCT"
        
    context.user_data["temp_tp_pct"] = val
    await update.message.reply_text("🎯 **Add TP**\n\nSend the **Token Percentage** to sell (e.g., `100%`):")
    return "AWAIT_ADD_TP_TOKEN_PCT"

async def add_tp_token_pct_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    val = update.message.text.strip()
    if not is_valid_pct(val):
        await update.message.reply_text("❌ Invalid format. Please send a valid percentage (e.g., 100%).")
        return "AWAIT_ADD_TP_TOKEN_PCT"
        
    tps = context.user_data.get("tps", [])
    tps.append({"pct": context.user_data["temp_tp_pct"], "token": val})
    context.user_data["tps"] = tps
    
    await update.message.reply_text(f"✅ TP{tps.__len__()} added: Price {context.user_data['temp_tp_pct']}, Token {val}")
    return await refresh_ui(update, context, is_new_message=True)

async def remove_tp_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()
    tps = context.user_data.get("tps", [])
    
    if len(tps) > 1:
        tps.pop() 
        context.user_data["tps"] = tps
        
    return await refresh_ui(update, context)

async def edit_tp_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()
    return await refresh_ui(update, context)

async def cancel_conv(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    await update.message.reply_text("❌ Cancelled.")
    return ConversationHandler.END

async def not_ready(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer("This feature is coming soon!", show_alert=True)
    return await refresh_ui(update, context)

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

async def send_ui(update, context, text, buttons, is_new_message):
    markup = InlineKeyboardMarkup(buttons)
    try:
        if is_new_message or not update.callback_query:
            await update.message.reply_text(text, reply_markup=markup, parse_mode=ParseMode.MARKDOWN)
        else:
            await update.callback_query.edit_message_text(text, reply_markup=markup, parse_mode=ParseMode.MARKDOWN)
    except Exception as e:
        if "Message is not modified" in str(e):
            pass # Babu wani abu da zai canza, don haka kar a damu
        else:
            print(f"Error in send_ui: {e}")
            try:
                await update.effective_message.reply_text(text, reply_markup=markup, parse_mode=ParseMode.MARKDOWN)
            except Exception as e2:
                print(f"Error sending new message: {e2}")
    return "AWAIT_TOKEN"

async def toggle_side(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    query = update.callback_query
    await query.answer()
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
        
