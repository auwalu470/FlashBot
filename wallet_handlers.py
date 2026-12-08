from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
from security import encrypt_private_key, set_pin, verify_pin, pin_enabled, get_wallet
import aiosqlite
from config import DB_PATH

AWAIT_IMPORT_KEY, AWAIT_SET_PIN, AWAIT_VERIFY_PIN, AWAIT_CHANGE_PIN, AWAIT_RENAME = 300, 301, 302, 303, 304

# ================= MAIN WALLET MENU =================
async def wallet_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query: await query.answer()
    uid = query.from_user.id if query else update.effective_user.id
    has_pin = await pin_enabled(uid)
    wallet = await get_wallet(uid)
    
    wallet_status = f"`{wallet[:6]}...{wallet[-4:]}`" if wallet else "❌ Not Linked"
    text = (
        f"💳 **Wallet Settings**\n\n"
        f"**Active Wallet:** {wallet_status}\n"
        f"**Security PIN:** {'🔐 Enabled' if has_pin else '🔓 Disabled'}\n\n"
        f"Select an option below:"
    )
    keyboard = [
        [InlineKeyboardButton("📥 Import", callback_data="wallet_import"), InlineKeyboardButton("📤 Export", callback_data="wallet_export")],
        [InlineKeyboardButton("🔐 Change PIN", callback_data="wallet_security"), InlineKeyboardButton("🛍️ Select Wallet", callback_data="wallet_select")],
        [InlineKeyboardButton("⬅️ Back", callback_data="settings")]
    ]
    if query: await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    else: await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)

# ================= SELECT WALLET =================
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
        await query.edit_message_text("⚠️ You have no wallets imported yet. Please Import a wallet first.", reply_markup=InlineKeyboardMarkup(keyboard))
        return
        
    keyboard = []
    for w in wallets:
        star = "⭐ " if w["is_active"] else ""
        keyboard.append([
            InlineKeyboardButton(f"{star}{w['wallet_name']}", callback_data=f"sel_w_{w['id']}"),
            InlineKeyboardButton("🔧", callback_data=f"ren_w_{w['id']}")
        ])
    keyboard.append([InlineKeyboardButton("⬅️ Back", callback_data="wallet_menu")])
    await query.edit_message_text("🛍️ **Select Trading Wallet**\n⭐ = Active Wallet\n🔧 = Rename Wallet", reply_markup=InlineKeyboardMarkup(keyboard))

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

# ================= RENAME =================
async def rename_wallet_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    context.user_data["rename_id"] = int(query.data.replace("ren_w_", ""))
    keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data="wallet_select")]]
    await query.edit_message_text("🔧 Send a new name for this wallet (e.g., `Main Wallet`, `Sniper`):\n\n/cancel to abort.", reply_markup=InlineKeyboardMarkup(keyboard))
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

# ================= CHANGE PIN =================
async def wallet_security(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data="wallet_menu")]]
    await query.edit_message_text("🔐 **Change Security PIN**\n\nSend your **new 6-digit PIN** (or /cancel to abort):", reply_markup=InlineKeyboardMarkup(keyboard))
    return AWAIT_CHANGE_PIN

async def wallet_security_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    pin = update.message.text.strip()
    if not (pin.isdigit() and len(pin) == 6): 
        await update.message.reply_text("❌ PIN must be 6 digits."); return AWAIT_CHANGE_PIN
    
    await set_pin(update.effective_user.id, pin)
    await update.message.delete()
    keyboard = [[InlineKeyboardButton("⬅️ Back", callback_data="wallet_menu")]]
    await update.message.reply_text("✅ PIN Changed!", reply_markup=InlineKeyboardMarkup(keyboard))
    return ConversationHandler.END

# ================= IMPORT =================
async def wallet_import_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query; await query.answer()
    keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data="wallet_menu")]]
    await query.edit_message_text("📥 **Import Wallet**\n\nSend your Solana **Private Key**:\n\n/cancel to abort.", reply_markup=InlineKeyboardMarkup(keyboard))
    return AWAIT_IMPORT_KEY

async def wallet_import_key(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    key = update.message.text.strip()
    context.user_data["temp_priv_key"] = key
    await update.message.delete()
    
    if await pin_enabled(update.effective_user.id):
        context.user_data["pending_action"] = "import"
        keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data="wallet_menu")]]
        await update.message.reply_text("🔒 Enter your **6-digit PIN** to confirm Import:\n\n/cancel to abort.", reply_markup=InlineKeyboardMarkup(keyboard))
        return AWAIT_VERIFY_PIN
    else: 
        return await save_imported_wallet(update, context)

async def wallet_verify_action(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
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

# ================= EXPORT =================
async def wallet_export_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query; await query.answer()
    
    if not await pin_enabled(query.from_user.id): 
        return await show_private_key(update, context)
        
    context.user_data["pending_action"] = "export"
    keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data="wallet_menu")]]
    await query.edit_message_text("🔒 Enter your **6-digit PIN** to reveal Private Key:\n\n/cancel to abort.", reply_markup=InlineKeyboardMarkup(keyboard))
    return AWAIT_VERIFY_PIN

async def show_private_key(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    priv_key = await get_wallet(update.effective_user.id)
    if not priv_key: 
        await update.message.reply_text("❌ No wallet found."); return ConversationHandler.END
        
    keyboard = [[InlineKeyboardButton("⬅️ Back to Wallet", callback_data="wallet_menu")]]
    await update.message.reply_text(f"🔑 **Private Key:**\n\n`{priv_key}`\n\n⚠️ **DELETE IMMEDIATELY!**", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    return ConversationHandler.END

async def cancel_wallet(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text("❌ Cancelled."); return ConversationHandler.END
