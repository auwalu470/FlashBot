import os
import logging
import threading
import asyncio
from http.server import BaseHTTPRequestHandler, HTTPServer
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ConversationHandler, MessageHandler, filters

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
from fund_handlers import (
    fund_menu, fund_deposit, 
    fund_transfer_start, fund_transfer_addr, fund_transfer_amt,
    fund_verify_pin, fund_cancel,
    AWAIT_TRANSFER_ADDRESS, AWAIT_TRANSFER_AMOUNT, AWAIT_FUND_PIN
)
from wallet_handlers import (
    wallet_menu, wallet_select, select_wallet_action, rename_wallet_start, rename_wallet_save,
    wallet_import_start, wallet_import_key, wallet_export_start, 
    wallet_security, set_pin_start, set_pin_receive, set_pin_confirm, 
    change_pin_start, change_pin_old_receive, change_pin_new_receive, change_pin_confirm,
    wallet_verify_action, cancel_wallet, 
    AWAIT_IMPORT_KEY, AWAIT_VERIFY_PIN, AWAIT_RENAME,
    AWAIT_SET_PIN_NEW, AWAIT_SET_PIN_REPEAT,
    AWAIT_CHANGE_PIN_OLD, AWAIT_CHANGE_PIN_NEW, AWAIT_CHANGE_PIN_REPEAT
)
)
from settings_handlers import (
    settings_command, set_fees, menu_slip, menu_pri, set_amounts, amt_buy, amt_sell,
    save_slip_preset, save_pri_preset, 
    slip_custom_start, slip_custom_save, pri_custom_start, pri_custom_save,
    buy_custom_start, buy_custom_save, sell_custom_start, sell_custom_save,
    buy_reset, sell_reset, toggle_setting, cancel_settings,
    AWAIT_CUSTOM_SLIP, AWAIT_CUSTOM_PRI, AWAIT_CUSTOM_BUY, AWAIT_CUSTOM_SELL
)
from buy_sell_handlers import trade_menu, toggle_trade, handle_trade_input, AWAIT_TRADE_INPUT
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

async def post_init(app):
    await init_fee_db()
    await init_extended_db()
    await init_security_db()
    await init_settings_db()
    await init_limit_db()
    await init_alerts_db()
    await init_whale_db()
    
    set_bot(app.bot)
    
    await limit_engine.start()
    await alert_engine.start()
    await whale_engine.start()
    
    logger.info("All engines started and DBs initialized.")

def main():
    TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
    if not TOKEN: 
        raise ValueError("TELEGRAM_BOT_TOKEN not set in Environment Variables.")

    app = Application.builder().token(TOKEN).post_init(post_init).build()

    # ==========================================
    # 1. CONVERSATIONS (Waɗanda suke jiran rubutu)
    # ==========================================
    
    # --- Trade Conversation ---
    trade_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(trade_menu, pattern="^trade_menu$")],
        states={
            AWAIT_TRADE_INPUT: [
                CallbackQueryHandler(toggle_trade, pattern="^toggle_trade$"),
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_trade_input)
            ],
        },
        fallbacks=[CommandHandler("cancel", lambda u, c: ConversationHandler.END)],
        allow_reentry=True
    )
    app.add_handler(trade_conv)

    # --- Fund Conversation (Transfer Kadai) ---
    fund_conv = ConversationHandler(
        entry_points=[CallbackQueryHandler(fund_transfer_start, pattern="^fund_transfer$")],
        states={
            AWAIT_TRANSFER_ADDRESS: [MessageHandler(filters.TEXT & ~filters.COMMAND, fund_transfer_addr)],
            AWAIT_FUND_PIN: [MessageHandler(filters.TEXT & ~filters.COMMAND, fund_verify_pin)],
            AWAIT_TRANSFER_AMOUNT: [MessageHandler(filters.TEXT & ~filters.COMMAND, fund_transfer_amt)],
        },
        fallbacks=[
            CommandHandler("cancel", fund_cancel),
            CallbackQueryHandler(fund_menu, pattern="^fund_menu$")
        ],
        allow_reentry=True
    )
    app.add_handler(fund_conv)

    # --- Wallet Conversation ---
    wallet_conv = ConversationHandler(
    entry_points=[
        CallbackQueryHandler(wallet_import_start, pattern="^wallet_import$"),
        CallbackQueryHandler(wallet_export_start, pattern="^wallet_export$"),
        CallbackQueryHandler(set_pin_start, pattern="^sec_set_pin$"),
        CallbackQueryHandler(change_pin_start, pattern="^sec_change_pin$"),
        CallbackQueryHandler(rename_wallet_start, pattern="^ren_w_"),
    ],
    states={
        AWAIT_IMPORT_KEY: [MessageHandler(filters.TEXT & ~filters.COMMAND, wallet_import_key)],
        AWAIT_VERIFY_PIN: [MessageHandler(filters.TEXT & ~filters.COMMAND, wallet_verify_action)],
        AWAIT_RENAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, rename_wallet_save)],
        
        # New Set/Change PIN States
        AWAIT_SET_PIN_NEW: [MessageHandler(filters.TEXT & ~filters.COMMAND, set_pin_receive)],
        AWAIT_SET_PIN_REPEAT: [MessageHandler(filters.TEXT & ~filters.COMMAND, set_pin_confirm)],
        AWAIT_CHANGE_PIN_OLD: [MessageHandler(filters.TEXT & ~filters.COMMAND, change_pin_old_receive)],
        AWAIT_CHANGE_PIN_NEW: [MessageHandler(filters.TEXT & ~filters.COMMAND, change_pin_new_receive)],
        AWAIT_CHANGE_PIN_REPEAT: [MessageHandler(filters.TEXT & ~filters.COMMAND, change_pin_confirm)],
    },
    fallbacks=[CommandHandler("cancel", cancel_wallet)],
    allow_reentry=True
)
app.add_handler(wallet_conv)
    states={
        AWAIT_IMPORT_KEY: [MessageHandler(filters.TEXT & ~filters.COMMAND, wallet_import_key)],
        AWAIT_VERIFY_PIN: [MessageHandler(filters.TEXT & ~filters.COMMAND, wallet_verify_action)],
        AWAIT_RENAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, rename_wallet_save)],
        
        # New Set/Change PIN States
        AWAIT_SET_PIN_NEW: [MessageHandler(filters.TEXT & ~filters.COMMAND, set_pin_receive)],
        AWAIT_SET_PIN_REPEAT: [MessageHandler(filters.TEXT & ~filters.COMMAND, set_pin_confirm)],
        AWAIT_CHANGE_PIN_OLD: [MessageHandler(filters.TEXT & ~filters.COMMAND, change_pin_old_receive)],
        AWAIT_CHANGE_PIN_NEW: [MessageHandler(filters.TEXT & ~filters.COMMAND, change_pin_new_receive)],
        AWAIT_CHANGE_PIN_REPEAT: [MessageHandler(filters.TEXT & ~filters.COMMAND, change_pin_confirm)],
    },
    fallbacks=[CommandHandler("cancel", cancel_wallet)],
    allow_reentry=True
)
app.add_handler(wallet_conv)
        states={
            AWAIT_IMPORT_KEY: [MessageHandler(filters.TEXT & ~filters.COMMAND, wallet_import_key)],
            AWAIT_VERIFY_PIN: [MessageHandler(filters.TEXT & ~filters.COMMAND, wallet_verify_action)],
            AWAIT_CHANGE_PIN: [MessageHandler(filters.TEXT & ~filters.COMMAND, wallet_security_save)],
            AWAIT_RENAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, rename_wallet_save)],
        },
        fallbacks=[CommandHandler("cancel", cancel_wallet)],
        allow_reentry=True
    )
    app.add_handler(wallet_conv)

    # --- Settings Conversation ---
    settings_conv = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(slip_custom_start, pattern="^slip_custom$"),
            CallbackQueryHandler(pri_custom_start, pattern="^pri_custom$"),
            CallbackQueryHandler(buy_custom_start, pattern="^buy_custom$"),
            CallbackQueryHandler(sell_custom_start, pattern="^sell_custom$"),
        ],
        states={
            AWAIT_CUSTOM_SLIP: [MessageHandler(filters.TEXT & ~filters.COMMAND, slip_custom_save)],
            AWAIT_CUSTOM_PRI: [MessageHandler(filters.TEXT & ~filters.COMMAND, pri_custom_save)],
            AWAIT_CUSTOM_BUY: [MessageHandler(filters.TEXT & ~filters.COMMAND, buy_custom_save)],
            AWAIT_CUSTOM_SELL: [MessageHandler(filters.TEXT & ~filters.COMMAND, sell_custom_save)],
        },
        fallbacks=[CommandHandler("cancel", cancel_settings)],
        allow_reentry=True
    )
    app.add_handler(settings_conv)

    # ==========================================
    # 2. BASIC COMMANDS & MENUS (Suna aiki kai tsaye)
    # ==========================================
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CallbackQueryHandler(start_cmd, pattern="^refresh_dashboard$"))
    
    async def back_to_menu(update, context):
        query = update.callback_query
        await query.answer()
        await query.message.reply_text("Menu:", reply_markup=get_main_menu_keyboard())
        
    app.add_handler(CallbackQueryHandler(back_to_menu, pattern="^back$"))

    # --- Fund Menus (Deposit & Menu) ---
    app.add_handler(CallbackQueryHandler(fund_menu, pattern="^fund_menu$"))
    app.add_handler(CallbackQueryHandler(fund_deposit, pattern="^fund_deposit$"))

    # --- Position, Wallet & Settings Menus ---
    app.add_handler(CallbackQueryHandler(wallet_security, pattern="^wallet_security$"))
    app.add_handler(CallbackQueryHandler(positions_command, pattern="^positions$"))
    app.add_handler(CallbackQueryHandler(wallet_menu, pattern="^wallet_menu$"))
    app.add_handler(CallbackQueryHandler(wallet_select, pattern="^wallet_select$"))
    app.add_handler(CallbackQueryHandler(select_wallet_action, pattern="^sel_w_"))
    app.add_handler(CallbackQueryHandler(settings_command, pattern="^settings$"))
    app.add_handler(CallbackQueryHandler(set_fees, pattern="^set_fees$"))
    app.add_handler(CallbackQueryHandler(menu_slip, pattern="^menu_slip$"))
    app.add_handler(CallbackQueryHandler(menu_pri, pattern="^menu_pri$"))
    app.add_handler(CallbackQueryHandler(set_amounts, pattern="^set_amounts$"))
    app.add_handler(CallbackQueryHandler(amt_buy, pattern="^amt_buy$"))
    app.add_handler(CallbackQueryHandler(amt_sell, pattern="^amt_sell$"))
    app.add_handler(CallbackQueryHandler(save_slip_preset, pattern="^slip_"))
    app.add_handler(CallbackQueryHandler(save_pri_preset, pattern="^pri_"))
    app.add_handler(CallbackQueryHandler(buy_reset, pattern="^buy_reset$"))
    app.add_handler(CallbackQueryHandler(sell_reset, pattern="^sell_reset$"))
    app.add_handler(CallbackQueryHandler(toggle_setting, pattern="^toggle_"))

    # --- Sauran Features ---
    app.add_handler(CallbackQueryHandler(limits_command, pattern="^active_orders$"))
    app.add_handler(CallbackQueryHandler(history_command, pattern="^history$"))
    app.add_handler(CallbackQueryHandler(scan_trending, pattern="^scanner_menu$"))
    app.add_handler(CallbackQueryHandler(copy_trade_menu, pattern="^copy_trade_menu$"))
    app.add_handler(CallbackQueryHandler(auto_trade_menu, pattern="^auto_trade_menu$"))
    app.add_handler(CallbackQueryHandler(tracker_menu, pattern="^tracker$"))
    
    # --- Info Handlers ---
    app.add_handler(CallbackQueryHandler(referral_command, pattern="^referral$"))
    app.add_handler(CallbackQueryHandler(help_cmd, pattern="^help$"))
    
    # ==========================================
    # 3. JOBS & POLLING
    # ==========================================
    if app.job_queue:
        import datetime
        app.job_queue.run_daily(send_daily_summaries, time=datetime.time(hour=8, minute=0, tzinfo=datetime.timezone.utc))

    threading.Thread(target=run_health_server, daemon=True).start()
    
    logger.info("FlashBot is starting polling...")
    
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        
    app.run_polling()

if __name__ == "__main__":
    main()
