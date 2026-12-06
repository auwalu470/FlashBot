from telegram import InlineKeyboardButton, InlineKeyboardMarkup

def get_main_menu_keyboard() -> InlineKeyboardMarkup:
    keyboard = [
        # Layi na 1 (Daidai tsayi)
        [
            InlineKeyboardButton("💱 Trade / Swap", callback_data="trade_menu"),
            InlineKeyboardButton("💼 My Positions", callback_data="positions"),
        ],
        # Layi na 2 (Daidai tsayi)
        [
            InlineKeyboardButton("⏳ Active Orders", callback_data="active_orders"),
            InlineKeyboardButton("💰 Fund Wallet", callback_data="fund_menu"),
        ],
        # Layi na 3 (Daidai tsayi)
        [
            InlineKeyboardButton("⚙️ Settings", callback_data="settings"),
            InlineKeyboardButton("🔍 Token Scanner", callback_data="scanner_menu"),
        ],
        # Layi na 4 (Daidai tsayi)
        [
            InlineKeyboardButton("🔔 Price Alerts", callback_data="alerts"),
            InlineKeyboardButton("🐋 Whale Tracker", callback_data="tracker"),
        ],
        # Layi na 5 (Daidai tsayi)
        [
            InlineKeyboardButton("🤖 Auto Trading", callback_data="auto_trade_menu"),
            InlineKeyboardButton("🪞 Copy Trading", callback_data="copy_trade_menu"),
        ],
        # Layi na 6 (Daidai tsayi)
        [
            InlineKeyboardButton("📜 Trade History", callback_data="history"),
            InlineKeyboardButton("🎁 Earn Rewards", callback_data="referral"),
        ],
        # Layi na 7 (Daidai tsayi)
        [
            InlineKeyboardButton("🆘 Help Center", callback_data="help"),
            InlineKeyboardButton("🔄 Refresh Page", callback_data="refresh_dashboard"),
        ]
    ]
    return InlineKeyboardMarkup(keyboard)
