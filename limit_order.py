import asyncio, aiosqlite
from datetime import datetime, timezone
from config import DB_PATH
from price_feed import get_token_price
from trade_engine import buy_with_usdc, sell_to_usdc
from notification_service import notify

async def init_limit_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS limit_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                side TEXT,
                token_mint TEXT,
                token_symbol TEXT,
                amount_usdc REAL,
                amount_tokens INTEGER,
                limit_price_usd REAL,
                entry_mcap REAL,
                tp_data TEXT DEFAULT '[]',
                sl_price TEXT DEFAULT 'Not Set',
                sl_token_pct TEXT DEFAULT '00%',
                status TEXT DEFAULT 'active',
                tx_signature TEXT,
                error_msg TEXT,
                expires_at TEXT,
                created_at TEXT NOT NULL
            );
        """)

        async with db.execute("PRAGMA table_info(limit_orders)") as cursor:
            columns = [row[1] for row in await cursor.fetchall()]

        migrations = {
            "entry_mcap": "ALTER TABLE limit_orders ADD COLUMN entry_mcap REAL",
            "tp_data": "ALTER TABLE limit_orders ADD COLUMN tp_data TEXT DEFAULT '[]'",
            "sl_price": "ALTER TABLE limit_orders ADD COLUMN sl_price TEXT DEFAULT 'Not Set'",
            "sl_token_pct": "ALTER TABLE limit_orders ADD COLUMN sl_token_pct TEXT DEFAULT '00%'"
        }

        for column, sql in migrations.items():
            if column not in columns:
                await db.execute(sql)

        await db.commit()
        

async def create_limit_order(
    user_id: int,
    side: str,
    token_mint: str,
    token_symbol: str,
    entry_mcap: float,
    amount_usdc: float = 0,
    amount_tokens: int = 0,
    tp_data: str = "[]",
    sl_price: str = "Not Set",
    sl_token_pct: str = "00%"
):
    if side not in ("buy", "sell"):
        return {"success": False, "error": "Invalid side"}

    if entry_mcap <= 0:
        return {"success": False, "error": "Invalid Entry Mcap"}

    if side == "buy" and amount_usdc <= 0:
        return {"success": False, "error": "Invalid USDC amount"}

    if side == "sell" and amount_tokens <= 0:
        return {"success": False, "error": "Invalid token amount"}

    now = datetime.now(timezone.utc).isoformat()

    async with aiosqlite.connect(DB_PATH) as db:
        
        await db.execute("""
          INSERT INTO limit_orders (
        user_id, side, token_mint, token_symbol,
        amount_usdc, amount_tokens, entry_mcap,
        tp_data, sl_price, sl_token_pct,
        status, created_at
    )
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)
""", (
    user_id,
    side,
    token_mint,
    token_symbol,
    amount_usdc,
    amount_tokens,
    entry_mcap,
    tp_data,
    sl_price,
    sl_token_pct,
    now
))
user_id,
            side,
            token_mint,
            token_symbol,
            amount_usdc,
            amount_tokens,
            entry_mcap,
            now
        ))
        await db.commit()

    return {"success": True}
    

class LimitOrderEngine:
    def __init__(self): self.running = False
    async def start(self):
        if self.running: return
        self.running = True
        asyncio.create_task(self._loop())
    async def _loop(self):
        while self.running:
            try: await self._check_all()
            except Exception: pass
            await asyncio.sleep(15)
    async def _check_all(self):
        now = datetime.now(timezone.utc).isoformat()
        async with aiosqlite.connect(DB_PATH) as db:
            db.row_factory = aiosqlite.Row
            await db.execute("UPDATE limit_orders SET status='expired' WHERE status='active' AND expires_at IS NOT NULL AND expires_at < ?", (now,))
            await db.commit()
            async with db.execute("SELECT * FROM limit_orders WHERE status='active'") as cur:
                orders = [dict(r) for r in await cur.fetchall()]
        for o in orders:
            price = get_token_price(o["token_mint"])
            if not price: continue
            if (o["side"] == "buy" and price <= o["limit_price_usd"]) or (o["side"] == "sell" and price >= o["limit_price_usd"]):
                res = await buy_with_usdc(o["user_id"], o["token_mint"], o["amount_usdc"]) if o["side"] == "buy" else await sell_to_usdc(o["user_id"], o["token_mint"], o["amount_tokens"])
                status = "filled" if res.get("success") else "failed"
                async with aiosqlite.connect(DB_PATH) as db:
                    await db.execute("UPDATE limit_orders SET status=?, tx_signature=?, error_msg=? WHERE id=?", (status, res.get("signature"), res.get("error"), o["id"]))
                    await db.commit()
                if res.get("success"): await notify(o["user_id"], "trade", f"Limit {o['side'].upper()} Filled!", f"Price: ${price:.6f}", res.get("signature"))

limit_engine = LimitOrderEngine()
