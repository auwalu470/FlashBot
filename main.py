import os
import logging
from telegram.ext import Application, CommandHandler, CallbackQueryHandler
from config import DB_PATH

# Import init functions
from database_extensions import init_extended_db
from fee_manager import init_fee_db
from notification_service import set_bot
from daily_summary import send_daily_summaries

# Import handlers (Za mu saka su a rukuni na 3 da 4)
# from buy_sell_handlers import ...
# from fund_handlers import ...

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)

async def post_init(app):
    # Initialize DBs
    await init_fee_db()
    await init_extended_db()
    # Sauran init din da muka rubuta a baya...
    
    set_bot(app.bot)
    logger.info("FlashBot DBs initialized and Bot Set.")

def main():
    BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
    if not BOT_TOKEN:
        raise ValueError("TELEGRAM_BOT_TOKEN is missing!")

    app = Application.builder().token(BOT_TOKEN).post_init(post_init).build()

    # Add Basic Command Handlers
    # app.add_handler(CommandHandler("start", start))
    
    logger.info("FlashBot is starting polling...")
    app.run_polling()

if __name__ == "__main__":
    main()
