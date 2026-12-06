import os
import logging
import threading
import asyncio
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ConversationHandler, MessageHandler, filters
from settings_handlers import settings_command, toggle_daily, slip_menu, set_slip_preset, priority_fee_menu, set_pf_preset, toggle_auto_slippage

from config import DB_PATH
from keyboards import get_main_menu_keyboard

# DB Inits
from fee_manager import init_fee_db
from database_extensions import init_extended_db
from security import init_security_db
from settings_manager import init_settings_db
from limit_order import init_limit_db, limit_engine
from alert_service import init_alerts_db, alert_engine
from whale_tracker import init_whale_db, whale_engine

# Core Services
from notification_service import set_bot

# Handlers
from info_handlers import start_cmd, help_cmd, referral_command
from fund_handlers import fund_menu, fund_deposit, fund_transfer_start, fund_transfer_addr, fund_transfer_amt, AWAIT_TRANSFER_ADDRESS, AWAIT_TRANSFER_AMOUNT
from settings_handlers import settings_command, toggle_daily
from buy_sell_handlers import buy_menu, buy_get_mint, buy_execute, sell_menu, AWAIT_BUY_MINT, AWAIT_BUY_AMOUNT
from position_handlers import positions_command
from limit_order_handlers import limits_command
from history_handlers import history_command
from scanner import scan_trending
from copy_trade_handlers import copy_trade_menu
from auto_trade_handlers import auto_trade_menu
from whale_handlers import tracker_menu
from daily_summary import send_daily_summaries

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)

# ==========================================
# WEB SERVER FOR RENDER HEALTH CHECK
# ==========================================
class HealthCheckHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-type", "text/plain")
        self.end_headers()
        self.wfile.write(b"FlashBot is alive!")

def run_health_server():
    port = int(os.environ.get("PORT", 8080))
    server = HTTPServer(("0.0.0.0", port), HealthCheckHandler)
    server.serve_forever()

# ==========================================
# APPLICATION SETUP
# ==========================================
async def post_init(app):
    # Initialize all databases
    await init_fee_db()
    await init_extended_db()
    await init_security_db()
    await init_settings_db()
    await init_limit_db()
    await init_alerts_db()
    await init_whale_db()
    
    # Set bot for notifications
    set_bot(app.bot)
    
    # Start Background Engines
    await limit_engine.start()
    await alert_engine.start()
    await whale_engine.start()
    
    logger.info("All engines started and DBs initialized.")

def main():
    TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
    if not TOKEN: 
        raise ValueError("TELEGRAM_BOT_TOKEN not set in Environment Variables.")

    app = Application.builder().token(TOKEN).post_init(post_init).build()

    # 1. Conversations
    buy_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(buy_menu, pattern="^buy$")],
        states={
            AWAIT_BUY_MINT: [MessageHandler(filters.TEXT & ~filters.COMMAND, buy_get_mint)],
            AWAIT_BUY_AMOUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, buy_execute)],
        },
        fallbacks=[CommandHandler("cancel", lambda u, c: ConversationHandler.END)]
    )
    fund_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(fund_transfer_start, pattern="^fund_transfer$")],
        states={
            AWAIT_TRANSFER_ADDRESS: [MessageHandler(filters.TEXT & ~filters.COMMAND, fund_transfer_addr)],
            AWAIT_TRANSFER_AMOUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, fund_transfer_amt)],
        },
        fallbacks=[CommandHandler("cancel", lambda u, c: ConversationHandler.END)]
    )
    app.add_handler(buy_conv)
    app.add_handler(fund_conv)

    # 2. Commands & Menus
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CallbackQueryHandler(start_cmd, pattern="^refresh_dashboard$"))
    
    # Handle "Back" button to show menu again
    async def back_to_menu(update, context):
        query = update.callback_query
        await query.answer()
        await query.message.reply_text("Menu:", reply_markup=get_main_menu_keyboard())
        
    app.add_handler(CallbackQueryHandler(back_to_menu, pattern="^back$"))

    # 3. Features
    app.add_handler(CallbackQueryHandler(sell_menu, pattern="^sell$"))
    app.add_handler(CallbackQueryHandler(positions_command, pattern="^positions$"))
    app.add_handler(CallbackQueryHandler(fund_menu, pattern="^fund_menu$"))
    app.add_handler(CallbackQueryHandler(fund_deposit, pattern="^fund_deposit$"))
    app.add_handler(CallbackQueryHandler(settings_command, pattern="^settings$"))
    app.add_handler(CallbackQueryHandler(toggle_daily, pattern="^toggle_daily$"))
    app.add_handler(CallbackQueryHandler(limits_command, pattern="^active_orders$"))
    app.add_handler(CallbackQueryHandler(history_command, pattern="^history$"))
    app.add_handler(CallbackQueryHandler(scan_trending, pattern="^scanner_menu$"))
    app.add_handler(CallbackQueryHandler(copy_trade_menu, pattern="^copy_trade_menu$"))
    app.add_handler(CallbackQueryHandler(auto_trade_menu, pattern="^auto_trade_menu$"))
    app.add_handler(CallbackQueryHandler(tracker_menu, pattern="^tracker$"))
    app.add_handler(CallbackQueryHandler(referral_command, pattern="^referral$"))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CallbackQueryHandler(help_cmd, pattern="^help$"))
    app.add_handler(CallbackQueryHandler(settings_command, pattern="^settings$"))
    app.add_handler(CallbackQueryHandler(slip_menu, pattern="^slip_menu$"))
    app.add_handler(CallbackQueryHandler(set_slip_preset, pattern="^set_slip_"))
    app.add_handler(CallbackQueryHandler(priority_fee_menu, pattern="^priority_fee_menu$"))
    app.add_handler(CallbackQueryHandler(set_pf_preset, pattern="^set_pf_"))
    app.add_handler(CallbackQueryHandler(toggle_auto_slippage, pattern="^toggle_auto_slippage$"))
    app.add_handler(CallbackQueryHandler(toggle_daily, pattern="^toggle_daily_summary$")) 
    
    # 4. Daily Summary Job (Run at 08:00 UTC)
    if app.job_queue:
        import datetime
        app.job_queue.run_daily(send_daily_summaries, time=datetime.time(hour=8, minute=0, tzinfo=datetime.timezone.utc))

    # 5. Start Web Server for Render BEFORE polling
    threading.Thread(target=run_health_server, daemon=True).start()
    
    logger.info("FlashBot is starting polling...")
    
    # Gyaran matsalar Event Loop na Python 3.14
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
    app.run_polling()

if __name__ == "__main__":
    main()
