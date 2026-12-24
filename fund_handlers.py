import logging

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler
from telegram.constants import ParseMode
from telegram.error import TelegramError
from fund_manager import get_balances, transfer_usdc, is_valid_wallet
from security import pin_enabled, verify_pin

AWAIT_TRANSFER_ADDRESS, AWAIT_FUND_PIN, AWAIT_TRANSFER_AMOUNT = 200, 201, 202
logger = logging.getLogger(__name__)


async def require_private_transfer(update: Update, context: ContextTypes.DEFAULT_TYPE, *, sensitive_message=False) -> bool:
    if getattr(update.effective_chat, "type", None) == "private":
        return True

    context.user_data.pop("transfer_to", None)
    context.user_data.pop("temp_pin", None)
    text = "Transfers are available in private chat only."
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


# ==========================================
# 1. FUND MENU (Wannan shine babban menu)
# ==========================================
async def fund_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query: await query.answer()
    uid = query.from_user.id if query else update.effective_user.id

    if getattr(update.effective_chat, "type", None) != "private":
        text = "💰 **Fund**\n\nWallet balances are available in private chat only."
    else:
        try:
            bal = await get_balances(uid)
        except Exception:
            logger.warning("Could not retrieve fund menu balance", exc_info=True)
            bal = {"error": "balance_unavailable"}
        if bal.get("error") == "no_wallet":
            text = "💰 **Fund**\n\n⚠️ Link a wallet first using Settings > Wallet."
        elif bal.get("error"):
            text = "💰 **Fund**\n\n⚠️ Balance unavailable. Please try again."
        else:
            text = (f"💰 **Fund**\n\nWallet: `{bal['wallet'][:6]}...{bal['wallet'][-4:]}`\n"
                    f"SOL: `{bal['sol']:.4f}`\nUSDC: `${bal['usdc']:.2f}`\nPending: `${bal['pending_rewards_usdc']:.2f}`\n"
                    f"**Total:** `${bal['total_usdc']:.2f}`")

    keyboard = [[InlineKeyboardButton("📥 Deposit", callback_data="fund_deposit")]]
    if getattr(update.effective_chat, "type", None) == "private":
        keyboard[0].append(InlineKeyboardButton("💸 Transfer", callback_data="fund_transfer"))
    keyboard.append([InlineKeyboardButton("⬅️ Back", callback_data="back")])
    
    if query: await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)
    else: await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)

# ==========================================
# 2. DEPOSIT (Wannan shine Deposit)
# ==========================================
async def fund_deposit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if getattr(update.effective_chat, "type", None) != "private":
        keyboard = [[InlineKeyboardButton("⬅️ Back", callback_data="fund_menu")]]
        return await query.edit_message_text(
            "Wallet balances and deposit addresses are available in private chat only.",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )
    try:
        bal = await get_balances(query.from_user.id)
    except Exception:
        logger.warning("Could not retrieve deposit balance", exc_info=True)
        bal = {"error": "balance_unavailable"}
    if bal.get("error") == "no_wallet":
        return await query.edit_message_text("⚠️ Link a wallet first in Settings.")
    if bal.get("error"):
        return await query.edit_message_text("⚠️ Balance unavailable. Please try again.")
        
    keyboard = [[InlineKeyboardButton("⬅️ Back", callback_data="fund_menu")]]
    text = (
        f"📥 **Deposit**\n\n"
        f"Send SOL or USDC to this address:\n\n"
        f"`{bal['wallet']}`\n\n"
        f"⚠️ **Only send on Solana Network!**"
    )
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode=ParseMode.MARKDOWN)

# ==========================================
# 3. TRANSFER (Address -> PIN -> Amount)
# ==========================================
async def fund_transfer_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await require_private_transfer(update, context):
        return ConversationHandler.END
    query = update.callback_query; await query.answer()
    keyboard = [[InlineKeyboardButton("❌ Cancel", callback_data="fund_menu")]]
    await query.edit_message_text("💸 Send the **recipient wallet address**:\n\n/cancel to abort.", reply_markup=InlineKeyboardMarkup(keyboard))
    return AWAIT_TRANSFER_ADDRESS

async def fund_transfer_addr(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    if not await require_private_transfer(update, context, sensitive_message=True):
        return ConversationHandler.END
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
    if not await require_private_transfer(update, context, sensitive_message=True):
        return ConversationHandler.END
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
    if not await require_private_transfer(update, context, sensitive_message=True):
        return ConversationHandler.END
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
