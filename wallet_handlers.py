from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
from security import import_wallet, export_wallet, set_pin, verify_pin, pin_enabled, get_wallet

AWAIT_IMPORT_KEY = 300
AWAIT_SET_PIN = 301
AWAIT_VERIFY_PIN_EXPORT = 302

async def wallet_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query: await query.answer()
    
    user_id = query.from_user.id if query else update.effective_user.id
    wallet = await get_wallet(user_id)
    has_pin = await pin_enabled(user_id)
    
    wallet_status = f"`{wallet[:6]}...{wallet[-4:]}`" if wallet else "❌ Not Linked"
    pin_status = "🔒 Enabled" if has_pin else "🔓 Disabled"
    
    text = (
        f"👛 **Wallet Management**\n\n"
        f"**Wallet:** {wallet_status}\n"
        f"**Security PIN:** {pin_status}\n\n"
        f"Import your Solana wallet to trade, and set a PIN to secure withdrawals."
    )
    
    keyboard = [
        [InlineKeyboardButton("📥 Import Wallet", callback_data="wallet_import")],
        [InlineKeyboardButton("🔑 Export Wallet", callback_data="wallet_export")],
        [InlineKeyboardButton("🔒 Set PIN", callback_data="wallet_set_pin")],
        [InlineKeyboardButton("⬅️ Back to Settings", callback_data="settings")]
    ]
    
    if query:
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    else:
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)

async def wallet_import_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("📥 **Import Wallet**\n\nSend your Solana **Private Key** (Base58 format).\n\n⚠️ *Make sure no one is watching your screen.*\n\n/cancel to abort.")
    return AWAIT_IMPORT_KEY

async def wallet_import_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    private_key = update.message.text.strip()
    user_id = update.effective_user.id
    
    try:
        await import_wallet(user_id, private_key)
        await update.message.delete()
        await update.message.reply_text("✅ **Wallet Imported Successfully!**", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back to Wallet", callback_data="wallet_menu")]]))
    except Exception as e:
        await update.message.reply_text(f"❌ Invalid Private Key.\nError: `{e}`", parse_mode=ParseMode.MARKDOWN)
    
    return ConversationHandler.END

async def wallet_set_pin_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    await query.edit_message_text("🔒 **Set Security PIN**\n\nSend a **6-digit PIN** (e.g., 123456).\n\nThis will be required for Transfers and Withdrawals.\n\n/cancel to abort.")
    return AWAIT_SET_PIN

async def wallet_set_pin_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    pin = update.message.text.strip()
    
    if not (pin.isdigit() and len(pin) == 6):
        await update.message.reply_text("❌ PIN must be exactly 6 digits. Try again:")
        return AWAIT_SET_PIN
        
    user_id = update.effective_user.id
    await set_pin(user_id, pin)
    
    await update.message.delete()
    await update.message.reply_text("✅ **PIN set successfully!**", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Back to Wallet", callback_data="wallet_menu")]]))
    return ConversationHandler.END

async def wallet_export_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    
    if not await pin_enabled(user_id):
        return await show_private_key(update, context)
        
    await query.edit_message_text("🔒 Enter your 6-digit **Security PIN** to reveal your Private Key:\n\n/cancel to abort.")
    return AWAIT_VERIFY_PIN_EXPORT

async def wallet_export_verify(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    pin = update.message.text.strip()
    user_id = update.effective_user.id
    
    if await verify_pin(user_id, pin):
        await update.message.delete()
        return await show_private_key(update, context)
    else:
        await update.message.reply_text("❌ Incorrect PIN. Aborting.")
        return ConversationHandler.END

async def show_private_key(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    user_id = update.effective_user.id
    priv_key = await export_wallet(user_id)
    
    if not priv_key:
        await update.message.reply_text("❌ No wallet found. Please import one.")
        return ConversationHandler.END
        
    await update.message.reply_text(
        f"🔑 **Your Private Key:**\n\n`{priv_key}`\n\n⚠️ **DELETE THIS MESSAGE IMMEDIATELY!**",
        parse_mode=ParseMode.MARKDOWN
    )
    return ConversationHandler.END

async def cancel_wallet(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text("❌ Cancelled.")
    return ConversationHandler.END
