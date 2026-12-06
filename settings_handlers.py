import aiosqlite
from config import DB_PATH
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
from settings_manager import get_settings, update_setting, bps_to_percent, PRIORITY_FEE_MIN, PRIORITY_FEE_MAX

AWAIT_CUSTOM_SLIPPAGE = 1
AWAIT_CUSTOM_PRIORITY_FEE = 2

async def settings_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id if update.effective_user else update.callback_query.from_user.id
    settings = await get_settings(user_id)
    keyboard = [
        [InlineKeyboardButton(f"📊 Buy/Sell Slippage: {bps_to_percent(settings.slippage_bps)}", callback_data="slip_menu")],
        [InlineKeyboardButton(f"🛑 Stop-Loss Slippage: {bps_to_percent(settings.sl_slippage_bps)}", callback_data="sl_slip_menu")],
        [InlineKeyboardButton(f"⛽ Priority Fee: {settings.priority_fee_lamports:,} lamports", callback_data="priority_fee_menu")],
        [InlineKeyboardButton(f"🤖 Auto Slippage: {'ON' if settings.auto_slippage else 'OFF'}", callback_data="toggle_auto_slippage")],
        [InlineKeyboardButton(f"☀️ Daily Summary: {'ON' if settings.daily_summary else 'OFF'}", callback_data="toggle_daily_summary")],
        [InlineKeyboardButton("⬅️ Back", callback_data="back")],
    ]
    text = f"⚙️ **Your Trading Settings**\n\n📊 Slippage: `{bps_to_percent(settings.slippage_bps)}`\n🛑 SL Slippage: `{bps_to_percent(settings.sl_slippage_bps)}`\n⛽ Priority Fee: `{settings.priority_fee_lamports:,}`\n☀️ Daily Summary: `{'ON' if settings.daily_summary else 'OFF'}`"
    
    if update.callback_query:
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    else:
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)

async def toggle_daily_summary(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    settings = await get_settings(query.from_user.id)
    await update_setting(query.from_user.id, "daily_summary", not settings.daily_summary)
    await settings_command(update, context)

async def toggle_auto_slippage(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    settings = await get_settings(query.from_user.id)
    await update_setting(query.from_user.id, "auto_slippage", not settings.auto_slippage)
    await settings_command(update, context)

async def slip_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    keyboard = [
        [InlineKeyboardButton("0.1%", callback_data="set_slip_10"), InlineKeyboardButton("0.5%", callback_data="set_slip_50")],
        [InlineKeyboardButton("1.0%", callback_data="set_slip_100"), InlineKeyboardButton("2.0%", callback_data="set_slip_200")],
        [InlineKeyboardButton("⬅️ Back", callback_data="settings")],
    ]
    await query.edit_message_text("📊 Choose Slippage:", reply_markup=InlineKeyboardMarkup(keyboard))

async def set_slip_preset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    bps = int(query.data.replace("set_slip_", ""))
    await update_setting(query.from_user.id, "slippage_bps", bps)
    await query.answer("✅ Slippage updated!", show_alert=True)
    await settings_command(update, context)

async def priority_fee_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    keyboard = [
        [InlineKeyboardButton("5,000", callback_data="set_pf_5000"), InlineKeyboardButton("10,000", callback_data="set_pf_10000")],
        [InlineKeyboardButton("50,000", callback_data="set_pf_50000"), InlineKeyboardButton("100,000", callback_data="set_pf_100000")],
        [InlineKeyboardButton("⬅️ Back", callback_data="settings")],
    ]
    await query.edit_message_text("⛽ Choose Priority Fee (lamports):", reply_markup=InlineKeyboardMarkup(keyboard))

async def set_pf_preset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    lamports = int(query.data.replace("set_pf_", ""))
    await update_setting(query.from_user.id, "priority_fee_lamports", lamports)
    await query.answer("✅ Fee updated!", show_alert=True)
    await settings_command(update, context)

async def cancel_custom(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text("❌ Cancelled.")
    return ConversationHandler.END

async def toggle_daily(update, context):
    query = update.callback_query
    await query.answer()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE user_settings SET daily_summary = NOT daily_summary WHERE telegram_id = ?", (query.from_user.id,))
        await db.commit()
    await settings_command(update, context)
