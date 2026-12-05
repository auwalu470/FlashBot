from telegram import Update, InputFile
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
from keyboards import get_main_menu_keyboard
# from dashboard import generate_dashboard  # Commented out (no PIL)
from tracker import get_portfolio_summary
from fund_manager import get_balances

async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    uid = query.from_user.id if query else update.effective_user.id
    
    summary = await get_portfolio_summary(uid)
    bal = await get_balances(uid)
    
    total_bal = bal.get("total_usdc", 0.0) if "error" not in bal else 0.0
    open_pos = summary.get("position_count", 0)
    un_pnl = summary.get("total_unrealized_pnl", 0.0)
    pnl_pct = summary.get("unrealized_pnl_pct", 0.0)
    
    # PnL emoji
    pnl_emoji = "🟢" if un_pnl >= 0 else "🔴"
    
    # Text-based dashboard
    text = (
        f"⚡ **FlashBot Dashboard**\n\n"
        f"💰 **Total Balance:** `${total_bal:.2f}`\n"
        f"💼 **Open Positions:** `{open_pos}`\n"
        f"📊 **Unrealized PnL:** {pnl_emoji} `${abs(un_pnl):.2f}` ({pnl_pct:+.1f}%)\n\n"
        f"_Use the menu below to trade._"
    )
    
    if query:
        await query.message.delete()
        await query.message.reply_text(
            text, 
            reply_markup=get_main_menu_keyboard(), 
            parse_mode=ParseMode.MARKDOWN
        )
    else:
        await update.message.reply_text(
            text, 
            reply_markup=get_main_menu_keyboard(), 
            parse_mode=ParseMode.MARKDOWN
        )

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🆘 **Help**\n\nUse the menu below to trade, manage funds, and view alerts.", 
        reply_markup=get_main_menu_keyboard(), 
        parse_mode=ParseMode.MARKDOWN
    )
