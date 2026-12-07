
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

def get_main_menu_keyboard() -> InlineKeyboardMarkup:
    keyboard = [
        # Layi na 1
        [
            InlineKeyboardButton("💱 Trade / Swap", callback_data="trade_menu"),
            InlineKeyboardButton("💼 Positions", callback_data="positions"),
        ],

        # Layi na 2
        [
            InlineKeyboardButton("⏳ Orders", callback_data="active_orders"),
            InlineKeyboardButton("🐋 Whale Tracker", callback_data="tracker"),
        ],

        # Layi na 3
        [
            InlineKeyboardButton("⚙️ Settings", callback_data="settings"),
            InlineKeyboardButton("🔍 Scanner", callback_data="scanner_menu"),
            InlineKeyboardButton("🔔 Alerts", callback_data="alerts"),
        ],

        # Layi na 4
        [
            InlineKeyboardButton("🪞 Copy Trade", callback_data="copy_trade_menu"),
            InlineKeyboardButton("🤖 Auto Trade", callback_data="auto_trade_menu"),
        ],

        # Layi na 5
        [
            InlineKeyboardButton("💰 Fund", callback_data="fund_menu"),
            InlineKeyboardButton("📜 History", callback_data="history"),
            InlineKeyboardButton("🎁 Rewards", callback_data="referral"),
        ],

        # Layi na 6
        [
            InlineKeyboardButton("🆘 Help", callback_data="help"),
            InlineKeyboardButton("🔄 Refresh", callback_data="refresh_dashboard"),
        ]
    ]

    return InlineKeyboardMarkup(keyboard)
            
