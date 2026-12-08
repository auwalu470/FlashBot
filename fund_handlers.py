import qrcode
from io import BytesIO
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
from fund_manager import get_balances, transfer_usdc, is_valid_wallet
from security import pin_enabled, verify_pin

AWAIT_TRANSFER_ADDRESS, AWAIT_FUND_PIN, AWAIT_TRANSFER_AMOUNT = 200, 201, 202

async def fund_deposit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    bal = await get_balances(query.from_user.id)
    if "error" in bal: 
        return await query.edit_message_text("⚠️ Link a wallet first in Settings.")
        
    keyboard = [[InlineKeyboardButton("⬅️ Back", callback_data="fund_menu")]]
    text = (
        f"📥 **Deposit**\n\n"
        f"Send SOL or USDC to this address:\n\n"
        f"`{bal['wallet']}`\n\n"
        f"⚠️ **Only send on Solana Network!**"
    )
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    
    if query: await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    else: await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)

async def fund_deposit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    bal = await get_balances(query.from_user.id)
    if "error" in bal: return await query.edit_message_text("⚠️ Link a wallet first in Settings.")
        
    qr = qrcode.QRCode(version=1, box_size=6, border=2)
    qr.add_data(bal["wallet"]); qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = BytesIO(); img.save(buf, format="PNG"); buf.seek(0)
    
    keyboard = [[InlineKeyboardButton("⬅️ Back", callback_data="fund_menu")]]
    await query.message.reply_photo(photo=buf, caption=f"📥 **Deposit**\n\nSend SOL or USDC to:\n`{bal['wallet']}`", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    await query.message.delete()

# ================= TRANSFER (Address -> PIN -> Amount) =================
async def fund_transfer_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query; await query.answer()
    keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data="fund_menu")]]
    await query.edit_message_text("💸 Send the **recipient wallet address**:\n\n/cancel to abort.", reply_markup=InlineKeyboardMarkup(keyboard))
    return AWAIT_TRANSFER_ADDRESS

async def fund_transfer_addr(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    addr = update.message.text.strip()
    if not is_valid_wallet(addr): 
        return await update.message.reply_text("❌ Invalid address. Try again:") or AWAIT_TRANSFER_ADDRESS
        
    context.user_data["transfer_to"] = addr
    
    if await pin_enabled(update.effective_user.id):
        keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data="fund_menu")]]
        await update.message.reply_text("🔒 Enter your **6-digit PIN** to authorize Transfer:", reply_markup=InlineKeyboardMarkup(keyboard))
        return AWAIT_FUND_PIN
    else:
        keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data="fund_menu")]]
        await update.message.reply_text("Amount of **USDC** to send? (e.g., `5.50`)", reply_markup=InlineKeyboardMarkup(keyboard))
        return AWAIT_TRANSFER_AMOUNT

async def fund_verify_pin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    pin = update.message.text.strip()
    user_id = update.effective_user.id
    
    if not await verify_pin(user_id, pin):
        await update.message.reply_text("❌ Incorrect PIN. Transaction Aborted.")
        context.user_data.clear()
        return ConversationHandler.END
        
    await update.message.delete()
    keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data="fund_menu")]]
    await update.message.reply_text("✅ PIN Verified.\n\nAmount of **USDC** to send? (e.g., `5.50`)", reply_markup=InlineKeyboardMarkup(keyboard))
    return AWAIT_TRANSFER_AMOUNT

async def fund_transfer_amt(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try: amount = float(update.message.text.strip())
    except ValueError: return await update.message.reply_text("❌ Enter a number.") or AWAIT_TRANSFER_AMOUNT
    
    res = await transfer_usdc(update.effective_user.id, context.user_data["transfer_to"], amount)
    keyboard = [[InlineKeyboardButton("⬅️ Back to Fund", callback_data="fund_menu")]]
    
    if res["success"]: 
        await update.message.reply_text(f"✅ **Sent ${amount:.2f} USDC!**\n[View on Solscan](https://solscan.io/tx/{res['signature']})", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    else: 
        await update.message.reply_text(f"❌ Failed: `{res['error']}`", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    
    context.user_data.clear()
    return ConversationHandler.END

async def fund_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear()
    await update.message.reply_text("❌ Cancelled.")
    return ConversationHandler.END
