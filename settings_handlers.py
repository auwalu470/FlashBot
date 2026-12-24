from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
from settings_manager import get_settings, update_setting

AWAIT_CUSTOM_SLIP, AWAIT_CUSTOM_PRI, AWAIT_CUSTOM_BUY, AWAIT_CUSTOM_SELL = 400, 401, 402, 403

# --- HELPER FUNCTION ---


async def send_settings_menu(update: Update, context: ContextTypes.DEFAULT_TYPE, is_new_message=False):
    query = update.callback_query
    uid = query.from_user.id if query else update.effective_user.id
    s = await get_settings(uid)

    text = "⚙️ **Settings**\n\nSelect a category to manage:"

    keyboard = [
        [InlineKeyboardButton("⚖️ Trading Fees", callback_data="set_fees"), InlineKeyboardButton("🔢 Amounts Settings", callback_data="set_amounts")],
        [InlineKeyboardButton("💳 Wallet Settings", callback_data="wallet_menu")],
        [InlineKeyboardButton(f"🖼️ PnL Card: {'ON' if s.pnl_card else 'OFF'}", callback_data="toggle_pnl"), InlineKeyboardButton(f"📊 Chart Preview: {'ON' if s.chart_preview else 'OFF'}", callback_data="toggle_chart")],
        [InlineKeyboardButton(f"🪙 Token Preview: {'ON' if s.token_preview else 'OFF'}", callback_data="toggle_token_preview")],
        [InlineKeyboardButton(f"☀️ Daily Summary: {'ON' if s.daily_summary else 'OFF'}", callback_data="toggle_daily_summary"), InlineKeyboardButton(f"💦 Liq. Protection: {'ON' if s.liquidity_protection else 'OFF'}", callback_data="toggle_liq")],
        [InlineKeyboardButton("⬅️ Back", callback_data="back")]
    ]

    if query and not is_new_message:
        await query.edit_message_text(
            text,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.MARKDOWN
        )
    else:
        await update.message.reply_text(
            text,
            reply_markup=InlineKeyboardMarkup(keyboard),
            parse_mode=ParseMode.MARKDOWN
        )
       
# --- MAIN MENU ---
async def settings_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query:
        try: await query.answer()
        except Exception: pass
    await send_settings_menu(update, context)

async def set_fees(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    try: await query.answer()
    except Exception: pass
    keyboard = [[InlineKeyboardButton("⛽ Slippage", callback_data="menu_slip")], [InlineKeyboardButton("🎯 Priority Fee", callback_data="menu_pri")], [InlineKeyboardButton("⬅️ Back", callback_data="settings")]]
    await query.edit_message_text("⚖️ **Trading Fees**\nSelect what to adjust:", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)

async def menu_slip(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    try: await query.answer()
    except Exception: pass
    s = await get_settings(query.from_user.id)
    
    b1 = "✅ 🚀 Nitro — 0.15%" if s.slippage_bps == 15 else "🚀 Nitro"
    b2 = "✅ 💨 Rapid — 0.50%" if s.slippage_bps == 50 else "💨 Rapid"
    b3 = "✅ 🧠 Smart — 1.00%" if s.slippage_bps == 100 else "🧠 Smart"
    
    keyboard = [
        [InlineKeyboardButton(b1, callback_data="slip_15")],
        [InlineKeyboardButton(b2, callback_data="slip_50")],
        [InlineKeyboardButton(b3, callback_data="slip_100")],
        [InlineKeyboardButton("✏️ Custom", callback_data="slip_custom")],
        [InlineKeyboardButton(f"🤖 Auto Slippage: {'ON' if s.auto_slippage else 'OFF'}", callback_data="toggle_auto_slip")],
        [InlineKeyboardButton("⬅️ Back", callback_data="set_fees")]
    ]
    await query.edit_message_text("⛽ **Slippage Settings**\nChoose a preset or custom:", reply_markup=InlineKeyboardMarkup(keyboard))

async def menu_pri(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    try: await query.answer()
    except Exception: pass
    s = await get_settings(query.from_user.id)
    
    b1 = "✅ 🚀 Turbo — 0.00010 SOL" if s.priority_fee_lamports == 100000 else "🚀 Turbo"
    b2 = "✅ 🌿 Normal — 0.00005 SOL" if s.priority_fee_lamports == 50000 else "🌿 Normal"
    b3 = "✅ 🔅 Low — 0.00001 SOL" if s.priority_fee_lamports == 10000 else "🔅 Low"
    
    keyboard = [
        [InlineKeyboardButton(b1, callback_data="pri_100000")],
        [InlineKeyboardButton(b2, callback_data="pri_50000")],
        [InlineKeyboardButton(b3, callback_data="pri_10000")],
        [InlineKeyboardButton("✏️ Custom", callback_data="pri_custom")],
        [InlineKeyboardButton("⬅️ Back", callback_data="set_fees")]
    ]
    await query.edit_message_text("🎯 **Priority Fee Settings**\nChoose a preset or custom:", reply_markup=InlineKeyboardMarkup(keyboard))

async def set_amounts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    try: await query.answer()
    except Exception: pass
    keyboard = [[InlineKeyboardButton("💵 Buy Settings", callback_data="amt_buy")], [InlineKeyboardButton("💸 Sell Settings", callback_data="amt_sell")], [InlineKeyboardButton("⬅️ Back", callback_data="settings")]]
    await query.edit_message_text("🔢 **Amounts Settings**\nSet your default buy/sell buttons:", reply_markup=InlineKeyboardMarkup(keyboard))

async def amt_buy(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    try: await query.answer()
    except Exception: pass
    s = await get_settings(query.from_user.id)
    keyboard = [
        [InlineKeyboardButton(f"${s.buy_amt_1:g}", callback_data="dummy"), InlineKeyboardButton(f"${s.buy_amt_2:g}", callback_data="dummy")],
        [InlineKeyboardButton(f"${s.buy_amt_3:g}", callback_data="dummy"), InlineKeyboardButton(f"${s.buy_amt_4:g}", callback_data="dummy")],
        [InlineKeyboardButton("✏️ Custom", callback_data="buy_custom"), InlineKeyboardButton("♻️ Reset", callback_data="buy_reset")],
        [InlineKeyboardButton("⬅️ Back", callback_data="set_amounts")]
    ]
    await query.edit_message_text("💵 **Buy Settings**\nThese will show up when you click Buy:", reply_markup=InlineKeyboardMarkup(keyboard))

async def amt_sell(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    try: await query.answer()
    except Exception: pass
    s = await get_settings(query.from_user.id)
    keyboard = [
        [InlineKeyboardButton(f"{s.sell_pct_1}%", callback_data="dummy"), InlineKeyboardButton(f"{s.sell_pct_2}%", callback_data="dummy")],
        [InlineKeyboardButton(f"{s.sell_pct_3}%", callback_data="dummy"), InlineKeyboardButton(f"{s.sell_pct_4}%", callback_data="dummy")],
        [InlineKeyboardButton("✏️ Custom", callback_data="sell_custom"), InlineKeyboardButton("♻️ Reset", callback_data="sell_reset")],
        [InlineKeyboardButton("⬅️ Back", callback_data="set_amounts")]
    ]
    await query.edit_message_text("💸 **Sell Settings**\nThese will show up when you click Sell:", reply_markup=InlineKeyboardMarkup(keyboard))

async def save_slip_preset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    try: await query.answer("✅ Slippage updated!", show_alert=True)
    except Exception: pass
    bps = int(query.data.replace("slip_", ""))
    await update_setting(query.from_user.id, "slippage_bps", bps)
    await menu_slip(update, context)

async def save_pri_preset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    try: await query.answer("✅ Priority Fee updated!", show_alert=True)
    except Exception: pass
    lamports = int(query.data.replace("pri_", ""))
    await update_setting(query.from_user.id, "priority_fee_lamports", lamports)
    await menu_pri(update, context)

async def toggle_setting(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    try: await query.answer()
    except Exception: pass
    key = query.data.replace("toggle_", "")
    if key == "pnl": key = "pnl_card"
    elif key == "chart": key = "chart_preview"
    elif key == "token_preview": key = "token_preview"
    elif key == "liq": key = "liquidity_protection"
    elif key == "auto_slip": key = "auto_slippage"
    elif key == "daily_summary": key = "daily_summary"
    
    if key == "token_preview":
        from trade_ui import preview_lock, send_token_preview
        async with preview_lock(update, context):
            s = await get_settings(query.from_user.id)
            current = s.token_preview
            await update_setting(query.from_user.id, key, not current)
            if ((not current and context.user_data.get("mint")
                 and context.user_data.get("trade_message_id")
                 and not context.user_data.get("limit_view_closed"))
                    or (current and context.user_data.get("token_preview_message_id"))):
                if not await send_token_preview(update, context, enabled=not current, locked=True):
                    await query.message.reply_text("❌ Could not update token preview. Please try again.")
    else:
        s = await get_settings(query.from_user.id)
        current = getattr(s, key)
        await update_setting(query.from_user.id, key, not current)
    if key == "auto_slippage": 
        await menu_slip(update, context)
    else: 
        await settings_command(update, context)

# --- CUSTOM INPUTS ---
async def slip_custom_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    try: await query.answer()
    except Exception: pass
    await query.edit_message_text("✏️ Send custom Slippage in % (e.g., `0.8`):\n/cancel to abort.")
    return AWAIT_CUSTOM_SLIP

async def slip_custom_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        val = int(float(update.message.text.strip()) * 100)
        await update_setting(update.effective_user.id, "slippage_bps", val)
        await update.message.reply_text(f"✅ Slippage set to {val/100}%")
        await send_settings_menu(update, context, is_new_message=True)
        return ConversationHandler.END
    except: 
        await update.message.reply_text("❌ Invalid.")
        return AWAIT_CUSTOM_SLIP

async def pri_custom_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    try: await query.answer()
    except Exception: pass
    await query.edit_message_text("✏️ Send custom Priority Fee in lamports:\n/cancel to abort.")
    return AWAIT_CUSTOM_PRI

async def pri_custom_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        val = int(update.message.text.strip())
        await update_setting(update.effective_user.id, "priority_fee_lamports", val)
        await update.message.reply_text(f"✅ Priority Fee set to {val:,} lamports")
        await send_settings_menu(update, context, is_new_message=True)
        return ConversationHandler.END
    except: 
        await update.message.reply_text("❌ Invalid.")
        return AWAIT_CUSTOM_PRI

async def buy_custom_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    try: await query.answer()
    except Exception: pass
    await query.edit_message_text("✏️ Send 4 Buy Amounts separated by space (e.g., `10 20 50 100`):\n/cancel to abort.")
    return AWAIT_CUSTOM_BUY

async def buy_custom_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        vals = [float(x) for x in update.message.text.split()]
        if len(vals) != 4: raise ValueError
        for i, val in enumerate(vals, 1): 
            await update_setting(update.effective_user.id, f"buy_amt_{i}", val)
        await update.message.reply_text("✅ Buy Amounts updated!")
        await send_settings_menu(update, context, is_new_message=True)
        return ConversationHandler.END
    except: 
        await update.message.reply_text("❌ Send exactly 4 numbers.")
        return AWAIT_CUSTOM_BUY

async def sell_custom_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    try: await query.answer()
    except Exception: pass
    await query.edit_message_text("✏️ Send 4 Sell Percentages (e.g., `25 50 75 100`):\n/cancel to abort.")
    return AWAIT_CUSTOM_SELL

async def sell_custom_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try:
        vals = [int(x) for x in update.message.text.split()]
        if len(vals) != 4 or any(v < 1 or v > 100 for v in vals): raise ValueError
        for i, val in enumerate(vals, 1): 
            await update_setting(update.effective_user.id, f"sell_pct_{i}", val)
        await update.message.reply_text("✅ Sell Percentages updated!")
        await send_settings_menu(update, context, is_new_message=True)
        return ConversationHandler.END
    except: 
        await update.message.reply_text("❌ Send 4 numbers between 1 and 100.")
        return AWAIT_CUSTOM_SELL

async def buy_reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    try: await query.answer("✅ Reset!")
    except Exception: pass
    for i, val in enumerate([5.0, 10.0, 25.0, 50.0], 1): 
        await update_setting(query.from_user.id, f"buy_amt_{i}", val)
    await amt_buy(update, context)

async def sell_reset(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    try: await query.answer("✅ Reset!")
    except Exception: pass
    for i, val in enumerate([25, 50, 75, 100], 1): 
        await update_setting(query.from_user.id, f"sell_pct_{i}", val)
    await amt_sell(update, context)

async def cancel_settings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text("❌ Cancelled.")
    return ConversationHandler.END
