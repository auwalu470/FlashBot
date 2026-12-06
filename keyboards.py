from telegram import InlineKeyboardButton, InlineKeyboardMarkup

def get_main_menu_keyboard() -> InlineKeyboardMarkup:
    keyboard = [
        # Layi na 1: 2
        [
            InlineKeyboardButton("🟢 Buy", callback_data="buy"),
            InlineKeyboardButton("🔴 Sell", callback_data="sell"),
        ],
        # Layi na 2: 2
        [
            InlineKeyboardButton("💼 Positions", callback_data="positions"),
            InlineKeyboardButton("🎈 Active Orders", callback_data="active_orders"),
        ],
        # Layi na 3: 3
        [
            InlineKeyboardButton("🔍 Scanner", callback_data="scanner_menu"),
            InlineKeyboardButton("💰 Fund", callback_data="fund_menu"),
            InlineKeyboardButton("⚙️ Settings", callback_data="settings"),
        ],
        # Layi na 4: 2
        [
            InlineKeyboardButton("🔔 Price Alerts", callback_data="alerts"),
            InlineKeyboardButton("🐋 Tracker", callback_data="tracker"),
        ],
        # Layi na 5: 2
        [
            InlineKeyboardButton("🤖 Auto Trade", callback_data="auto_trade_menu"),
            InlineKeyboardButton("🪞 Copy Trade", callback_data="copy_trade_menu"),
        ],
        # Layi na 6: 3
        [
            InlineKeyboardButton("📑 History", callback_data="history"),
            InlineKeyboardButton("🆘 Help", callback_data="help"),
            InlineKeyboardButton("🎁 Rewards", callback_data="referral"),
        ],
        # Layi na 7: 1
        [
            InlineKeyboardButton("🔄 Refresh", callback_data="refresh_dashboard"),
        ]
    ]
    return InlineKeyboardMarkup(keyboard)
