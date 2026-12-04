from telegram import InlineKeyboardButton, InlineKeyboardMarkup

def get_main_menu_keyboard() -> InlineKeyboardMarkup:
    keyboard = [
        [
            InlineKeyboardButton("🟢 Buy", callback_data="buy"),
            InlineKeyboardButton("🔴 Sell", callback_data="sell"),
        ],
        [
            InlineKeyboardButton("💼 Positions", callback_data="positions"),
            InlineKeyboardButton("🎈 Active Orders", callback_data="active_orders"),
        ],
        [
            InlineKeyboardButton("🔍 Scanner", callback_data="scanner_menu"),
            InlineKeyboardButton("💰 Fund", callback_data="fund_menu"),
            InlineKeyboardButton("⚙️ Settings", callback_data="settings"),
        ],
        [
            InlineKeyboardButton("🔔 Price Alert", callback_data="alerts"),
            InlineKeyboardButton("🐦 Tracker", callback_data="tracker"),
        ],
        [
            InlineKeyboardButton("🤖 Auto Trade", callback_data="auto_trade_menu"),
            InlineKeyboardButton("🪞 Copy Trade", callback_data="copy_trade_menu"),
        ],
        [
            InlineKeyboardButton("📜 History", callback_data="history"),
            InlineKeyboardButton("🆘 Help", callback_data="help"),
            InlineKeyboardButton("🎁 Rewards", callback_data="referral"),
        ],
        [
            InlineKeyboardButton("🔄 Refresh", callback_data="refresh_dashboard"),
        ]
    ]
    return InlineKeyboardMarkup(keyboard)
