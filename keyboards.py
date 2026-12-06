from telegram import InlineKeyboardButton, InlineKeyboardMarkup

def get_main_menu_keyboard() -> InlineKeyboardMarkup:
    keyboard = [
        # Layi na 1
        [
            InlineKeyboardButton("💱 Trade", callback_data="trade_menu"),
            InlineKeyboardButton("💼 Positions", callback_data="positions"),
        ],
        # Layi na 2
        [
            InlineKeyboardButton("⏳ Active Orders", callback_data="active_orders"),
            InlineKeyboardButton("💰 Fund", callback_data="fund_menu"),
        ],
        # Layi na 3
        [
            InlineKeyboardButton("⚙️ Settings", callback_data="settings"),
            InlineKeyboardButton("🔍 Scanner", callback_data="scanner_menu"),
        ],
        # Layi na 4
        [
            InlineKeyboardButton("🔔 Price Alerts", callback_data="alerts"),
            InlineKeyboardButton("🐋 Tracker", callback_data="tracker"),
        ],
        # Layi na 5
        [
            InlineKeyboardButton("🤖 Auto Trade", callback_data="auto_trade_menu"),
            InlineKeyboardButton("🪞 Copy Trade", callback_data="copy_trade_menu"),
        ],
        # Layi na 6
        [
            InlineKeyboardButton("📜 History", callback_data="history"),
            InlineKeyboardButton("🆘 Help", callback_data="help"),
        ],
        # Layi na 7
        [
            InlineKeyboardButton("🎁 Rewards", callback_data="referral"),
            InlineKeyboardButton("🔄 Refresh", callback_data="refresh_dashboard"),
        ]
    ]
    return InlineKeyboardMarkup(keyboard)
