import aiosqlite
from config import DB_PATH
from settings_manager import get_settings
from notification_service import notify
from fund_manager import get_balances

async def send_daily_summaries(context):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT telegram_id FROM user_settings WHERE daily_summary=1") as cur:
            users = await cur.fetchall()
            
    for (uid,) in users:
        try:
            bal = await get_balances(uid)
            if "error" in bal: continue
            text = f"💼 Total Balance: **${bal.get('total_usdc', 0):.2f}**\n"
            text += f"📊 Pending Rewards: **${bal.get('pending_rewards_usdc', 0):.2f}**"
            await notify(uid, "info", "☀️ Daily Summary", text)
        except Exception:
            pass
