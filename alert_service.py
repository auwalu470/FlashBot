import asyncio, aiosqlite
from config import DB_PATH
from price_feed import get_token_price
from notification_service import notify

async def init_alerts_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, alert_type TEXT, target TEXT, threshold REAL, is_active INTEGER DEFAULT 1
            );
        """)
        await db.commit()

class AlertEngine:
    def __init__(self): self.running = False
    async def start(self):
        if self.running: return
        self.running = True
        asyncio.create_task(self._loop())
    async def _loop(self):
        while self.running:
            try: await self._check()
            except Exception: pass
            await asyncio.sleep(30)
    async def _check(self):
        async with aiosqlite.connect(DB_PATH) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM alerts WHERE is_active=1 AND alert_type IN ('price_above','price_below')") as cur:
                alerts = await cur.fetchall()
        for a in alerts:
            price = get_token_price(a["target"])
            if not price: continue
            if (a["alert_type"] == "price_above" and price >= a["threshold"]) or (a["alert_type"] == "price_below" and price <= a["threshold"]):
                await notify(a["user_id"], "alert", "Price Alert Triggered", f"Token hit ${price:.6f}")
                async with aiosqlite.connect(DB_PATH) as db:
                    await db.execute("UPDATE alerts SET is_active=0 WHERE id=?", (a["id"],))
                    await db.commit()

alert_engine = AlertEngine()
