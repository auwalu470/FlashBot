import asyncio
import aiosqlite
from datetime import datetime, timezone

from config import DB_PATH
from price_feed import get_token_data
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
        await db.commit()

    return {"success": True}
    


class LimitOrderEngine:
    def __init__(self):
        self.running = False

    async def start(self):
        if self.running:
            return
        self.running = True
        asyncio.create_task(self._loop())

    async def stop(self):
        self.running = False

    async def _loop(self):
        while self.running:
            try:
                await self._check_all()
            except Exception as e:
                print(f"Limit engine error: {e}")

            await asyncio.sleep(15)

    
        async def _check_all(self):
         now = datetime.now(timezone.utc).isoformat()

        async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        await db.execute("""
            UPDATE limit_orders
            SET status = 'expired'
            WHERE status = 'active'
            AND expires_at IS NOT NULL
            AND expires_at < ?
        """, (now,))

        await db.commit()

        async with db.execute("""
            SELECT * FROM limit_orders
            WHERE status = 'active'
        """) as cur:
            orders = [dict(row) for row in await cur.fetchall()]

    for order in orders:
        try:
            data = await get_token_data(order["token_mint"])
            current_mcap = float(data.get("mcap") or 0)
            entry_mcap = float(order.get("entry_mcap") or 0)

            if current_mcap <= 0 or entry_mcap <= 0:
                continue

            side = order["side"]

            triggered = (
                side == "buy" and current_mcap <= entry_mcap
            ) or (
                side == "sell" and current_mcap >= entry_mcap
            )

            if not triggered:
                continue

            # Lock order: prevent duplicate execution
            async with aiosqlite.connect(DB_PATH) as db:
                cursor = await db.execute("""
                    UPDATE limit_orders
                    SET status = 'processing'
                    WHERE id = ? AND status = 'active'
                """, (order["id"],))

                await db.commit()

                if cursor.rowcount != 1:
                    continue

            # Execute the requested trade
            if side == "buy":
                result = await buy_with_usdc(
                    user_id=order["user_id"],
                    token_mint=order["token_mint"],
                    amount_usdc=float(order["amount_usdc"])
                )
            elif side == "sell":
                result = await sell_to_usdc(
                    user_id=order["user_id"],
                    token_mint=order["token_mint"],
                    amount_tokens=int(order["amount_tokens"])
                )
            else:
                result = {
                    "success": False,
                    "error": "Invalid order side"
                }

            signature = result.get("signature")
            error = result.get("error", "Unknown execution result")

            # Save result. Do not automatically retry uncertain trades.
            async with aiosqlite.connect(DB_PATH) as db:
                if result.get("success") and signature:
                    await db.execute("""
                        UPDATE limit_orders
                        SET status = 'submitted',
                            tx_signature = ?,
                            error_msg = NULL
                        WHERE id = ?
                    """, (signature, order["id"]))
                else:
                    await db.execute("""
                        UPDATE limit_orders
                        SET status = 'needs_review',
                            error_msg = ?
                        WHERE id = ?
                    """, (str(error), order["id"]))

                await db.commit()

            print(
                f"LIMIT {side.upper()} | "
                f"Order: {order['id']} | "
                f"Success: {result.get('success')} | "
                f"Signature: {signature}"
            )

            try:
                await notify(
                    order["user_id"],
                    "trade",
                    f"Limit {side.title()} Submitted"
                    if result.get("success")
                    else f"Limit {side.title()} Needs Review",
                    (
                        f"Token: {order['token_symbol']}\n"
                        f"Current Mcap: {current_mcap:,.2f}\n"
                        f"Entry Mcap: {entry_mcap:,.2f}"
                    ),
                    tx_signature=signature
                )
            except Exception:
                print("Limit order notification failed.")

        except Exception as e:
            print(
                f"Limit order {order['id']} error: {e}"
            )

            # Keep uncertain orders from being executed again.
            async with aiosqlite.connect(DB_PATH) as db:
                await db.execute("""
                    UPDATE limit_orders
                    SET status = 'needs_review',
                        error_msg = ?
                    WHERE id = ? AND status = 'processing'
                """, (str(e), order["id"]))
                await db.commit()
                
