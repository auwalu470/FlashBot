import logging
from datetime import datetime, timezone
from telegram import Bot
from telegram.constants import ParseMode
from telegram.error import TelegramError
import aiosqlite
from config import DB_PATH

logger = logging.getLogger(__name__)
_bot: Bot | None = None

def set_bot(bot: Bot) -> None:
    global _bot
    _bot = bot

CATEGORY_EMOJI = {
    "trade": "💱", "tp": "🎯", "sl": "🛑",
    "alert": "🔔", "error": "❌", "info": "ℹ️", "referral": "🎁",
}

async def _log_notification(user_id, category, title, body, tx_signature):
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO notifications (user_id, category, title, body, tx_signature, sent_at) VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, category, title, body, tx_signature, now),
        )
        await db.commit()

async def notify(user_id, category, title, body=None, tx_signature=None, silent=False) -> bool:
    if _bot is None:
        logger.warning("Notification bot not initialized.")
        return False

    emoji = CATEGORY_EMOJI.get(category, "📢")
    text = f"{emoji} **{title}**"
    if body:
        text += f"\n\n{body}"
    if tx_signature:
        text += f"\n\n[View on Solscan](https://solscan.io/tx/{tx_signature})"

    try:
        await _bot.send_message(
            chat_id=user_id, text=text, parse_mode=ParseMode.MARKDOWN,
            disable_notification=silent, disable_web_page_preview=True,
        )
        await _log_notification(user_id, category, title, body, tx_signature)
        return True
    except TelegramError as e:
        logger.error(f"Failed to notify {user_id}: {e}")
        return False

async def notify_trade_success(user_id, side, symbol, amount_usd, price, tx_sig, fee_usd):
    verb = "Bought" if side == "buy" else "Sold"
    await notify(user_id, "trade", f"{verb} {symbol}",
                 f"Amount: **${amount_usd:.2f}**\nPrice: **${price:.6f}**\nFee: **${fee_usd:.2f}**",
                 tx_signature=tx_sig)

async def notify_alert(user_id, title, body, silent=False):
    await notify(user_id, "alert", title, body, silent=silent)

async def notify_error(user_id, title, detail):
    await notify(user_id, "error", title, detail)
