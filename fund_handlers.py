import qrcode
from io import BytesIO
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
from fund_manager import get_balances, transfer_usdc, transfer_sol, is_valid_wallet
from security import pin_enabled, verify_pin

AWAIT_TRANSFER_ADDRESS, AWAIT_TRANSFER_AMOUNT = 200, 201
AWAIT_WITHDRAW_ASSET, AWAIT_WITHDRAW_ADDRESS, AWAIT_WITHDRAW_AMOUNT = 202, 203, 204
AWAIT_FUND_PIN = 205

async def fund_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query:
        await query.answer(); edit = query.edit_message_text; uid = query.from_user.id
    else:
        edit = update.message.reply_text; uid = update.effective_user.id

    bal = await get_balances(uid)
    if "error" in bal:
        text = "💰 **Fund**\n\n⚠️ Link a wallet first using Settings > Wallet."
    else:
        text = (f"💰 **Fund**\n\nWallet: `{bal['wallet'][:6]}...{bal['wallet'][-4:]}`\n"
                f"SOL: `{bal['sol']:.4f}`\nUSDC: `${bal['usdc']:.2f}`\nPending: `${bal['pending_rewards_usdc']:.2f}`\n"
                f"**Total:** `${bal['total_usdc']:.2f}`")

    keyboard = [
        [InlineKeyboardButton("📥 Deposit", callback_data="fund_deposit"), InlineKeyboardButton("💸 Transfer", callback_data="fund_transfer")],
        [InlineKeyboardButton("⬆️ Withdraw", callback_data="fund_withdraw")],
        [InlineKeyboardButton("⬅️ Back", callback_data="back")]
    ]
    await edit(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)

async def fund_deposit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query; await query.answer()
    bal = await get_balances(query.from_user.id)
    if "error" in bal: return await query.edit_message_text("⚠️ Link a wallet first in Settings.")
    qr = qrcode.QRCode(version=1, box_size=6, border=2); qr.add_data(bal["wallet"]); qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = BytesIO(); img.save(buf, format="PNG"); buf.seek(0)
    await query.message.reply_photo(photo=buf, caption=f"📥 **Deposit**\n\nSend SOL or USDC to:\n`{bal['wallet']}`", parse_mode=ParseMode.MARKDOWN)
    await query.message.delete()

# ================= TRANSFER (With PIN Gate) =================
async def fund_transfer_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query; await query.answer()
    user_id = query.from_user.id
    
    if await pin_enabled(user_id):
        context.user_data["pending_action"] = "transfer"
        await query.edit_message_text("🔒 Enter your **6-digit PIN** to authorize Transfer:\n\n/cancel to abort.")
        return AWAIT_FUND_PIN
    
    await query.edit_message_text("💸 Send the **recipient wallet address**:\n\n/cancel to abort.")
    return AWAIT_TRANSFER_ADDRESS

async def fund_transfer_addr(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    addr = update.message.text.strip()
    if not is_valid_wallet(addr): return await update.message.reply_text("❌ Invalid address. Try again:") or AWAIT_TRANSFER_ADDRESS
    context.user_data["transfer_to"] = addr
    await update.message.reply_text("Amount of **USDC** to send? (e.g., `5.50`)")
    return AWAIT_TRANSFER_AMOUNT

async def fund_transfer_amt(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try: amount = float(update.message.text.strip())
    except ValueError: return await update.message.reply_text("❌ Enter a number.") or AWAIT_TRANSFER_AMOUNT
    
    res = await transfer_usdc(update.effective_user.id, context.user_data["transfer_to"], amount)
    if res["success"]: await update.message.reply_text(f"✅ **Sent ${amount:.2f} USDC!**\n[View on Solscan](https://solscan.io/tx/{res['signature']})", parse_mode=ParseMode.MARKDOWN)
    else: await update.message.reply_text(f"❌ Failed: `{res['error']}`", parse_mode=ParseMode.MARKDOWN)
    context.user_data.clear(); return ConversationHandler.END

# ================= WITHDRAW (With PIN Gate) =================
async def fund_withdraw_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query; await query.answer()
    user_id = query.from_user.id
    
    if await pin_enabled(user_id):
        context.user_data["pending_action"] = "withdraw"
        await query.edit_message_text("🔒 Enter your **6-digit PIN** to authorize Withdrawal:\n\n/cancel to abort.")
        return AWAIT_FUND_PIN
    
    keyboard = [[InlineKeyboardButton("💵 USDC", callback_data="wd_usdc"), InlineKeyboardButton("◎ SOL", callback_data="wd_sol")], [InlineKeyboardButton("❌ Cancel", callback_data="fund_menu")]]
    await query.edit_message_text("⬆️ **Withdraw**\n\nSelect the asset to withdraw:", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    return AWAIT_WITHDRAW_ASSET

async def withdraw_pick_asset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query; await query.answer()
    context.user_data["wd_asset"] = query.data.replace("wd_", "")
    await query.edit_message_text(f"⬆️ Withdrawing **{context.user_data['wd_asset'].upper()}**\n\nSend the **destination wallet address**:\n\n/cancel to abort.")
    return AWAIT_WITHDRAW_ADDRESS

async def withdraw_receive_address(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    addr = update.message.text.strip()
    if not is_valid_wallet(addr): return await update.message.reply_text("❌ Invalid address. Try again:") or AWAIT_WITHDRAW_ADDRESS
    context.user_data["wd_addr"] = addr
    await update.message.reply_text(f"Send the **amount of {context.user_data['wd_asset'].upper()}**:")
    return AWAIT_WITHDRAW_AMOUNT

async def withdraw_receive_amount(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    try: amount = float(update.message.text.strip())
    except ValueError: return await update.message.reply_text("❌ Enter a valid number.") or AWAIT_WITHDRAW_AMOUNT
    
    uid = update.effective_user.id; asset = context.user_data["wd_asset"]; addr = context.user_data["wd_addr"]
    await update.message.reply_text("⏳ Processing withdrawal...")
    
    if asset == "usdc": res = await transfer_usdc(uid, addr, amount)
    else: res = await transfer_sol(uid, addr, amount)
        
    if res["success"]: await update.message.reply_text(f"✅ **Sent {amount:g} {asset.upper()}**\n[View on Solscan](https://solscan.io/tx/{res['signature']})", parse_mode=ParseMode.MARKDOWN)
    else: await update.message.reply_text(f"❌ Failed: `{res['error']}`", parse_mode=ParseMode.MARKDOWN)
    context.user_data.clear(); return ConversationHandler.END

# ================= PIN VERIFICATION (For Fund) =================
async def fund_verify_pin(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    pin = update.message.text.strip()
    user_id = update.effective_user.id
    
    if not await verify_pin(user_id, pin):
        await update.message.reply_text("❌ Incorrect PIN. Transaction Aborted.")
        context.user_data.clear(); return ConversationHandler.END
        
    await update.message.delete()
    
    if context.user_data.get("pending_action") == "transfer":
        await update.message.reply_text("✅ PIN Verified.\n\n💸 Send the **recipient wallet address**:")
        return AWAIT_TRANSFER_ADDRESS
    else:
        keyboard = [[InlineKeyboardButton("💵 USDC", callback_data="wd_usdc"), InlineKeyboardButton("◎ SOL", callback_data="wd_sol")], [InlineKeyboardButton("❌ Cancel", callback_data="fund_menu")]]
        await update.message.reply_text("✅ PIN Verified.\n\n⬆️ Select the asset to withdraw:", reply_markup=InlineKeyboardMarkup(keyboard))
        return AWAIT_WITHDRAW_ASSET

async def fund_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    context.user_data.clear(); await update.message.reply_text("❌ Cancelled."); return ConversationHandler.END
