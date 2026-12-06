from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
from settings_manager import get_settings, update_setting, bps_to_percent

# ==========================================
# MAIN SETTINGS MENU
# ==========================================
async def settings_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id if update.effective_user else update.callback_query.from_user.id
    
    # Wannan shine layin da ya bace wanda ke kawo settings daga database
    settings = await get_settings(user_id) 
    
    text = (
        f"⚙️ **Trading Settings**\n\n"
        f"📊 Buy/Sell Slippage: `{bps_to_percent(settings.slippage_bps)}`\n"
        f"🛑 Stop-Loss Slippage: `{bps_to_percent(settings.sl_slippage_bps)}`\n"
        f"⛽ Priority Fee: `{settings.priority_fee_lamports:,}` lamports\n"
        f"🤖 Auto Slippage: `{'ON' if settings.auto_slippage else 'OFF'}`\n"
        f"☀️ Daily Summary: `{'ON' if settings.daily_summary else 'OFF'}`"
    )
    
    keyboard = [
        [InlineKeyboardButton("📊 Slippage", callback_data="slip_menu"), 
         InlineKeyboardButton("🛑 SL Slippage", callback_data="sl_slip_menu")],
        [InlineKeyboardButton("⛽ Priority Fee", callback_data="priority_fee_menu"), 
         InlineKeyboardButton(f"🤖 Auto Slippage: {'ON' if settings.auto_slippage else 'OFF'}", callback_data="toggle_auto_slippage")],
        [InlineKeyboardButton(f"☀️ Daily Summary: {'ON' if settings.daily_summary else 'OFF'}", callback_data="toggle_daily_summary")],
        [InlineKeyboardButton("👛 Wallet Settings", callback_data="wallet_menu")],
        [InlineKeyboardButton("⬅️ Back", callback_data="back")],
    ]
    
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    else:
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)

# ==========================================
# TOGGLES (Auto Slippage & Daily Summary)
# ==========================================
async def toggle_auto_slippage(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    settings = await get_settings(query.from_user.id)
    await update_setting(query.from_user.id, "auto_slippage", not settings.auto_slippage)
    await settings_command(update, context)

async def toggle_daily(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    settings = await get_settings(query.from_user.id)
    await update_setting(query.from_user.id, "daily_summary", not settings.daily_summary)
    await settings_command(update, context)

# ==========================================
# BUY/SELL SLIPPAGE MENU
# ==========================================
async def slip_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    keyboard = [
        [InlineKeyboardButton("0.1%", callback_data="set_slip_10"), InlineKeyboardButton("0.5%", callback_data="set_slip_50")],
        [InlineKeyboardButton("1.0% (Default)", callback_data="set_slip_100"), InlineKeyboardButton("2.0%", callback_data="set_slip_200")],
        [InlineKeyboardButton("5.0% (High)", callback_data="set_slip_500")],
        [InlineKeyboardButton("⬅️ Back", callback_data="settings")],
    ]
    await query.edit_message_text("📊 **Choose Buy/Sell Slippage:**\n\n_Lower = Better price, Higher = Avoid failure._", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)

async def set_slip_preset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    bps = int(query.data.replace("set_slip_", ""))
    await update_setting(query.from_user.id, "slippage_bps", bps)
    await query.answer(f"✅ Slippage set to {bps_to_percent(bps)}", show_alert=True)
    await settings_command(update, context)

# ==========================================
# STOP-LOSS SLIPPAGE MENU
# ==========================================
async def sl_slip_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    keyboard = [
        [InlineKeyboardButton("10%", callback_data="set_sl_1000"), InlineKeyboardButton("20% (Recommended)", callback_data="set_sl_2000")],
        [InlineKeyboardButton("30%", callback_data="set_sl_3000"), InlineKeyboardButton("50% (Max)", callback_data="set_sl_5000")],
        [InlineKeyboardButton("⬅️ Back", callback_data="settings")],
    ]
    await query.edit_message_text("🛑 **Choose Stop-Loss Slippage:**\n\n⚠️ _Keep this high (20%+) to ensure your Stop-Loss executes during a crash._", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)

async def set_sl_preset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    bps = int(query.data.replace("set_sl_", ""))
    await update_setting(query.from_user.id, "sl_slippage_bps", bps)
    await query.answer(f"✅ SL Slippage set to {bps_to_percent(bps)}", show_alert=True)
    await settings_command(update, context)

# ==========================================
# PRIORITY FEE MENU
# ==========================================
async def priority_fee_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    keyboard = [
        [InlineKeyboardButton("5,000 (Default)", callback_data="set_pf_5000"), InlineKeyboardButton("10,000", callback_data="set_pf_10000")],
        [InlineKeyboardButton("50,000 (Fast)", callback_data="set_pf_50000"), InlineKeyboardButton("100,000 (Turbo)", callback_data="set_pf_100000")],
        [InlineKeyboardButton("⬅️ Back", callback_data="settings")],
    ]
    await query.edit_message_text("⛽ **Choose Priority Fee (lamports):**\n\n_Higher = Faster transaction, but more expensive._", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)

async def set_pf_preset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    lamports = int(query.data.replace("set_pf_", ""))
    await update_setting(query.from_user.id, "priority_fee_lamports", lamports)
    await query.answer("✅ Priority Fee updated!", show_alert=True)
    await settings_command(update, context)
