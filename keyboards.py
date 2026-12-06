from telegram import InlineKeyboardButton, InlineKeyboardMarkup

def get_main_menu_keyboard() -> InlineKeyboardMarkup:
    keyboard = [
        # Layi na 1
        [
            InlineKeyboardButton("🟢 Buy", callback_data="buy"),
            InlineKeyboardButton("🔴 Sell", callback_data="sell"),
        ],
        # Layi na 2
        [
            InlineKeyboardButton("💼 Positions", callback_data="positions"),
            InlineKeyboardButton("🎈 Active Orders", callback_data="active_orders"),
        ],
        # Layi na 3 (An saka Scanner da Fund tare, Settings a kasa domin ya fi girma)
        [
            InlineKeyboardButton("🔍 Scanner", callback_data="scanner_menu"),
            InlineKeyboardButton("💰 Fund", callback_data="fund_menu"),
        ],
        [
            InlineKeyboardButton("⚙️ Settings", callback_data="settings"),
        ],
        # Layi na 5
        [
            InlineKeyboardButton("🔔 Price Alert", callback_data="alerts"),
            InlineKeyboardButton("🐦 Tracker", callback_data="tracker"),
        ],
        # Layi na 6
        [
            InlineKeyboardButton("🤖 Auto Trade", callback_data="auto_trade_menu"),
            InlineKeyboardButton("🪞 Copy Trade", callback_data="copy_trade_menu"),
        ],
        # Layi na 7 (History, Help, Rewards - an mayar da su 2 a layi)
        [
            InlineKeyboardButton("📜 History", callback_data="history"),
            InlineKeyboardButton("🆘 Help", callback_data="help"),
        ],
        [
            InlineKeyboardButton("🎁 Rewards", callback_data="referral"),
        ],
        # Layi na 8
        [
            InlineKeyboardButton("🔄 Refresh", callback_data="refresh_dashboard"),
        ]
    ]
    return InlineKeyboardMarkup(keyboard)
