from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
from telegram.error import TelegramError
from solders.keypair import Keypair
from security import encrypt_private_key, set_pin, verify_pin, pin_enabled, get_wallet
import aiosqlite
from config import DB_PATH

# States
AWAIT_IMPORT_KEY, AWAIT_VERIFY_PIN, AWAIT_RENAME = 300, 301, 304
AWAIT_SET_PIN_NEW, AWAIT_SET_PIN_REPEAT = 310, 311
AWAIT_CHANGE_PIN_OLD, AWAIT_CHANGE_PIN_NEW, AWAIT_CHANGE_PIN_REPEAT = 312, 313, 314

async def require_private_wallet(update, context, *, sensitive_message=False, pin_only=False):
    if getattr(update.effective_chat, "type", None) == "private":
        return True
    context.user_data.pop("temp_pin", None)
    if pin_only:
        text = "PIN operations are available in private chat only."
    else:
        context.user_data.pop("temp_priv_key", None)
        context.user_data.pop("pending_action", None)
        text = "Wallet import and export are available in private chat only."
    if update.callback_query:
        await update.callback_query.answer(text, show_alert=True)
    else:
        if sensitive_message:
            try:
                deleted = await update.message.delete()
                if deleted is not True:
                    text += " Could not confirm deletion of the sensitive message; delete it immediately."
            except TelegramError:
                text += " Could not delete the sensitive message; delete it immediately."
        await update.message.reply_text(text, do_quote=False)
    return False


# ================= MAIN WALLET MENU =================
async def wallet_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query: await query.answer()
    uid = query.from_user.id if query else update.effective_user.id
    has_pin = await pin_enabled(uid)
    if getattr(update.effective_chat, "type", None) == "private":
        wallet = await get_wallet(uid)
        if wallet:
            try:
                address = Keypair.from_base58_string(wallet).pubkey()
            except ValueError:
                wallet_status = "⚠️ Wallet unavailable"
            else:
                wallet_status = f"`{address}`"
        else:
            wallet_status = "❌ Not Linked"
    else:
        wallet_status = "Available in private chat only"
    text = (
        f"💳 **Wallet Settings**\n\n"
        f"**Active Wallet:** {wallet_status}\n"
        f"**Security PIN:** {'🔐 Enabled' if has_pin else '🔓 Disabled'}\n\n"
        f"Select an option below:"
    )
    keyboard = [
        [InlineKeyboardButton("📥 Import", callback_data="wallet_import"), InlineKeyboardButton("📤 Export", callback_data="wallet_export")],
        [InlineKeyboardButton("🔐 Security", callback_data="wallet_security"), InlineKeyboardButton("🛍️ Select Wallet", callback_data="wallet_select")],
        [InlineKeyboardButton("⬅️ Back", callback_data="settings")]
    ]
    if query: await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    else: await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)

# ================= SECURITY MENU =================
async def wallet_security(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    has_pin = await pin_enabled(query.from_user.id)
    
    text = f"🔐 **Security Settings**\n\nYour PIN is currently: **{'Enabled 🔐' if has_pin else 'Disabled 🔓'}**\n\nChoose an action:"
    keyboard = [
        [InlineKeyboardButton("🔑 Set Pin", callback_data="sec_set_pin")],
        [InlineKeyboardButton("🔏 Change Pin", callback_data="sec_change_pin")],
        [InlineKeyboardButton("⬅️ Back", callback_data="wallet_menu")]
    ]
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)

# ================= SET PIN (New -> Repeat -> Approved) =================
async def set_pin_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await require_private_wallet(update, context, pin_only=True):
        return ConversationHandler.END
    query = update.callback_query; await query.answer()
    keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data="wallet_security")]]
    await query.edit_message_text("🔑 **Set New PIN**\n\nSend your **new 6-digit PIN** (e.g., `1583`):", reply_markup=InlineKeyboardMarkup(keyboard))
    return AWAIT_SET_PIN_NEW

async def set_pin_receive(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await require_private_wallet(update, context, sensitive_message=True, pin_only=True):
        return ConversationHandler.END
    pin = update.message.text.strip()
    if not (pin.isdigit() and len(pin) == 6): 
        return await update.message.reply_text("❌ PIN must be exactly 6 digits. Try again:") or AWAIT_SET_PIN_NEW
    
    context.user_data["temp_pin"] = pin
    await update.message.delete()
    keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data="wallet_security")]]
    await update.message.reply_text("🔁 **Repeat New PIN**\n\nSend the same 6-digit PIN again to confirm:", reply_markup=InlineKeyboardMarkup(keyboard))
    return AWAIT_SET_PIN_REPEAT

async def set_pin_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await require_private_wallet(update, context, sensitive_message=True, pin_only=True):
        return ConversationHandler.END
    pin = update.message.text.strip()
    temp_pin = context.user_data.get("temp_pin")
    
    if pin != temp_pin:
        await update.message.delete()
        await update.message.reply_text("❌ PINs do not match. Start over.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔑 Try Again", callback_data="sec_set_pin")], [InlineKeyboardButton("⬅️ Back", callback_data="wallet_security")]]))
        context.user_data.clear()
        return ConversationHandler.END
        
    await set_pin(update.effective_user.id, pin)
    await update.message.delete()
    keyboard = [[InlineKeyboardButton("⬅️ Back", callback_data="wallet_security")]]
    await update.message.reply_text("✅ **PIN Approved!**\nYour security PIN has been set successfully.", reply_markup=InlineKeyboardMarkup(keyboard))
    context.user_data.clear()
    return ConversationHandler.END

# ================= CHANGE PIN (Old -> New -> Repeat -> Approved) =================
async def change_pin_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await require_private_wallet(update, context, pin_only=True):
        return ConversationHandler.END
    query = update.callback_query; await query.answer()
    keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data="wallet_security")]]
    await query.edit_message_text("🔏 **Change PIN**\n\nSend your **Old PIN**:", reply_markup=InlineKeyboardMarkup(keyboard))
    return AWAIT_CHANGE_PIN_OLD

async def change_pin_old_receive(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await require_private_wallet(update, context, sensitive_message=True, pin_only=True):
        return ConversationHandler.END
    pin = update.message.text.strip()
    if not await verify_pin(update.effective_user.id, pin):
        await update.message.delete()
        await update.message.reply_text("❌ Incorrect Old PIN.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔏 Try Again", callback_data="sec_change_pin")], [InlineKeyboardButton("⬅️ Back", callback_data="wallet_security")]]))
        return ConversationHandler.END
        
    await update.message.delete()
    keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data="wallet_security")]]
    await update.message.reply_text("✅ Old PIN Verified.\n\nNow send your **New 6-digit PIN**:", reply_markup=InlineKeyboardMarkup(keyboard))
    return AWAIT_CHANGE_PIN_NEW

async def change_pin_new_receive(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await require_private_wallet(update, context, sensitive_message=True, pin_only=True):
        return ConversationHandler.END
    pin = update.message.text.strip()
    if not (pin.isdigit() and len(pin) == 6): 
        return await update.message.reply_text("❌ PIN must be exactly 6 digits. Try again:") or AWAIT_CHANGE_PIN_NEW
    
    context.user_data["temp_pin"] = pin
    await update.message.delete()
    keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data="wallet_security")]]
    await update.message.reply_text("🔁 **Repeat New PIN**\n\nSend the same new 6-digit PIN again:", reply_markup=InlineKeyboardMarkup(keyboard))
    return AWAIT_CHANGE_PIN_REPEAT

async def change_pin_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await require_private_wallet(update, context, sensitive_message=True, pin_only=True):
        return ConversationHandler.END
    pin = update.message.text.strip()
    temp_pin = context.user_data.get("temp_pin")
    
    if pin != temp_pin:
        await update.message.delete()
        await update.message.reply_text("❌ PINs do not match. Start over.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔏 Try Again", callback_data="sec_change_pin")], [InlineKeyboardButton("⬅️ Back", callback_data="wallet_security")]]))
        context.user_data.clear()
        return ConversationHandler.END
        
    await set_pin(update.effective_user.id, pin)
    await update.message.delete()
    keyboard = [[InlineKeyboardButton("⬅️ Back", callback_data="wallet_security")]]
    await update.message.reply_text("✅ **PIN Approved!**\nYour security PIN has been changed successfully.", reply_markup=InlineKeyboardMarkup(keyboard))
    context.user_data.clear()
    return ConversationHandler.END

# ================= SAURAN WALLET FUNCTIONS =================
async def wallet_select(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    uid = query.from_user.id
    
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT id, wallet_name, is_active FROM user_wallets WHERE telegram_id = ?", (uid,)) as cur:
            wallets = await cur.fetchall()
            
    if not wallets:
        keyboard = [[InlineKeyboardButton("📥 Import", callback_data="wallet_import")], [InlineKeyboardButton("⬅️ Back", callback_data="wallet_menu")]]
        await query.edit_message_text("⚠️ You have no wallets imported yet.", reply_markup=InlineKeyboardMarkup(keyboard))
        return
        
    keyboard = []
    for w in wallets:
        star = "⭐ " if w["is_active"] else ""
        keyboard.append([
            InlineKeyboardButton(f"{star}{w['wallet_name']}", callback_data=f"sel_w_{w['id']}"),
            InlineKeyboardButton("🔧", callback_data=f"ren_w_{w['id']}")
        ])
    keyboard.append([InlineKeyboardButton("⬅️ Back", callback_data="wallet_menu")])
    await query.edit_message_text("🛍️ **Select Trading Wallet**\n⭐ = Active Wallet\n🔧 = Rename", reply_markup=InlineKeyboardMarkup(keyboard))

async def select_wallet_action(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    w_id = int(query.data.replace("sel_w_", ""))
    uid = query.from_user.id
    
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE user_wallets SET is_active = 0 WHERE telegram_id = ?", (uid,))
        await db.execute("UPDATE user_wallets SET is_active = 1 WHERE id = ? AND telegram_id = ?", (w_id, uid))
        await db.commit()
    await wallet_select(update, context)

async def rename_wallet_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    context.user_data["rename_id"] = int(query.data.replace("ren_w_", ""))
    keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data="wallet_select")]]
    await query.edit_message_text("🔧 Send a new name for this wallet:\n\n/cancel to abort.", reply_markup=InlineKeyboardMarkup(keyboard))
    return AWAIT_RENAME

async def rename_wallet_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    name = update.message.text.strip()[:20]
    w_id = context.user_data.get("rename_id")
    uid = update.effective_user.id
    
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE user_wallets SET wallet_name = ? WHERE id = ? AND telegram_id = ?", (name, w_id, uid))
        await db.commit()
    keyboard = [[InlineKeyboardButton("⬅️ Back to Wallets", callback_data="wallet_select")]]
    await update.message.reply_text("✅ Wallet renamed successfully!", reply_markup=InlineKeyboardMarkup(keyboard))
    return ConversationHandler.END

async def wallet_import_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await require_private_wallet(update, context):
        return ConversationHandler.END
    query = update.callback_query; await query.answer()
    keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data="wallet_menu")]]
    await query.edit_message_text("📥 **Import Wallet**\n\nSend your Solana **Private Key**:", reply_markup=InlineKeyboardMarkup(keyboard))
    return AWAIT_IMPORT_KEY

async def wallet_import_key(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await require_private_wallet(update, context, sensitive_message=True):
        return ConversationHandler.END
    key = update.message.text.strip()
    context.user_data["temp_priv_key"] = key
    await update.message.delete()
    
    if await pin_enabled(update.effective_user.id):
        context.user_data["pending_action"] = "import"
        keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data="wallet_menu")]]
        await update.message.reply_text("🔒 Enter your **6-digit PIN** to confirm Import:", reply_markup=InlineKeyboardMarkup(keyboard))
        return AWAIT_VERIFY_PIN
    else: 
        return await save_imported_wallet(update, context)

async def wallet_verify_action(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await require_private_wallet(update, context, sensitive_message=True):
        return ConversationHandler.END
    pin = update.message.text.strip()
    user_id = update.effective_user.id
    await update.message.delete()
    
    if not await verify_pin(user_id, pin):
        await update.message.reply_text("❌ Incorrect PIN."); return ConversationHandler.END
        
    if context.user_data.get("pending_action") == "import": 
        return await save_imported_wallet(update, context)
    elif context.user_data.get("pending_action") == "export": 
        return await show_private_key(update, context)
    return ConversationHandler.END

async def save_imported_wallet(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await require_private_wallet(update, context):
        return ConversationHandler.END
    key = context.user_data.get("temp_priv_key")
    user_id = update.effective_user.id
    try:
        enc = encrypt_private_key(key, user_id)
        async with aiosqlite.connect(DB_PATH) as db:
            async with db.execute("SELECT COUNT(*) FROM user_wallets WHERE telegram_id = ?", (user_id,)) as cur:
                count = (await cur.fetchone())[0]
            is_active = 1 if count == 0 else 0
            await db.execute("INSERT INTO user_wallets (telegram_id, encrypted_key, is_active) VALUES (?, ?, ?)", (user_id, enc, is_active))
            await db.commit()
        keyboard = [[InlineKeyboardButton("⬅️ Back to Wallet", callback_data="wallet_menu")]]
        await update.message.reply_text("✅ **Wallet Imported!**", reply_markup=InlineKeyboardMarkup(keyboard))
    except Exception as e:
        await update.message.reply_text(f"❌ Invalid Private Key: `{e}`", parse_mode=ParseMode.MARKDOWN)
    context.user_data.clear()
    return ConversationHandler.END

async def wallet_export_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await require_private_wallet(update, context):
        return ConversationHandler.END
    query = update.callback_query; await query.answer()
    
    if not await pin_enabled(query.from_user.id): 
        return await show_private_key(update, context)
        
    context.user_data["pending_action"] = "export"
    keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data="wallet_menu")]]
    await query.edit_message_text("🔒 Enter your **6-digit PIN** to reveal Private Key:", reply_markup=InlineKeyboardMarkup(keyboard))
    return AWAIT_VERIFY_PIN

async def show_private_key(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await require_private_wallet(update, context):
        return ConversationHandler.END
    priv_key = await get_wallet(update.effective_user.id)
    if not priv_key:
        await update.effective_message.reply_text("❌ No wallet found."); return ConversationHandler.END

    keyboard = [[InlineKeyboardButton("⬅️ Back to Wallet", callback_data="wallet_menu")]]
    await update.effective_message.reply_text(f"🔑 **Private Key:**\n\n`{priv_key}`\n\n⚠️ **DELETE IMMEDIATELY!**", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    return ConversationHandler.END

async def cancel_wallet(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if getattr(update.effective_chat, "type", None) != "private":
        context.user_data.pop("temp_pin", None)
    await update.message.reply_text("❌ Cancelled."); return ConversationHandler.END
