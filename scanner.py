import requests
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ParseMode

async def scan_trending(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer("Scanning DexScreener...")
    try:
        res = requests.get("https://api.dexscreener.com/latest/dex/search?q=SOL", timeout=10).json()
        pairs = res.get("pairs", [])[:5]
        text = "🔍 **Trending on Solana**\n\n"
        for p in pairs:
            sym = p.get("baseToken", {}).get("symbol", "UNK")
            price = float(p.get("priceUsd", 0))
            text += f"**{sym}**: `${price:.6f}`\n"
        await query.edit_message_text(text, parse_mode=ParseMode.MARKDOWN)
    except Exception:
        await query.edit_message_text("❌ Scanner failed.")
