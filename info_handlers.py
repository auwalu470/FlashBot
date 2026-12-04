from telegram import Update, InputFile
from telegram.ext import ContextTypes
from telegram.constants import ParseMode
from keyboards import get_main_menu_keyboard
from dashboard import generate_dashboard
from tracker import get_portfolio_summary
from fund_manager import get_balances

async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    uid = query.from_user.id if query else update.effective_user.id
    
    summary = await get_portfolio_summary(uid)
    bal = await get_balances(uid)
    
    total_bal = bal.get("total_usdc", 0.0)
    open_pos = summary.get("position_count", 0)
    un_pnl = summary.get("total_unrealized_pnl", 0.0)
    pnl_pct = summary.get("unrealized_pnl_pct", 0.0)
    pos_val = summary.get("total_value_usdc", 0.0)

    img = generate_dashboard(total_bal, open_pos, un_pnl, pnl_pct, pos_val)
    
    if query:
        await query.message.delete()
        await query.message.reply_photo(photo=InputFile(img, "dash.png"), caption="⚡ **FlashBot Dashboard**", reply_markup=get_main_menu_keyboard(), parse_mode=ParseMode.MARKDOWN)
    else:
        await update.message.reply_photo(photo=InputFile(img, "dash.png"), caption="⚡ **Welcome to FlashBot**", reply_markup=get_main_menu_keyboard(), parse_mode=ParseMode.MARKDOWN)

async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("🆘 **Help**\n\nUse the menu below to trade, manage funds, and view alerts.", reply_markup=get_main_menu_keyboard(), parse_mode=ParseMode.MARKDOWN)
