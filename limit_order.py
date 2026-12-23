
import asyncio
import aiosqlite
from datetime import datetime, timezone

from config import DB_PATH
from fund_manager import get_token_balance_info
from price_feed import get_token_data
from trade_engine import buy_with_usdc, sell_to_usdc
from notification_service import notify


# ==================================
# DATABASE INITIALIZATION
# ==================================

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

        async with db.execute(
            "PRAGMA table_info(limit_orders)"
        ) as cursor:
            columns = [
                row[1] for row in await cursor.fetchall()
            ]

        migrations = {
            "entry_mcap": "ALTER TABLE limit_orders ADD COLUMN entry_mcap REAL",
            "tp_data": "ALTER TABLE limit_orders ADD COLUMN tp_data TEXT DEFAULT '[]'",
            "sl_price": "ALTER TABLE limit_orders ADD COLUMN sl_price TEXT DEFAULT 'Not Set'",
            "sl_token_pct": "ALTER TABLE limit_orders ADD COLUMN sl_token_pct TEXT DEFAULT '00%'",
            "request_id": "ALTER TABLE limit_orders ADD COLUMN request_id TEXT"
        }

        for column, sql in migrations.items():
            if column not in columns:
                await db.execute(sql)

        await db.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS limit_orders_request_id ON limit_orders(request_id)"
        )
        await db.commit()


# ==================================
# CREATE LIMIT ORDER
# ==================================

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
    sl_token_pct: str = "00%",
    request_id: str | None = None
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

        cursor = await db.execute("""
            INSERT INTO limit_orders (
                user_id, side, token_mint, token_symbol,
                amount_usdc, amount_tokens, entry_mcap,
                tp_data, sl_price, sl_token_pct,
                status, created_at, request_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?)
            ON CONFLICT(request_id) DO NOTHING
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
            now,
            request_id
        ))

        await db.commit()

    return {"success": True, "already_created": cursor.rowcount == 0}


# ==================================
# LIMIT ORDER ENGINE
# ==================================

class LimitOrderEngine:

    def __init__(self):
        self.running = False
        self.task = None

    async def start(self):

        if self.running:
            return

        self.running = True
        self.task = asyncio.create_task(self._loop())

        print("Limit Order Engine started.")

    async def stop(self):

        self.running = False

        if self.task:
            self.task.cancel()

            try:
                await self.task
            except asyncio.CancelledError:
                pass

            self.task = None

        print("Limit Order Engine stopped.")

    # ==================================
    # MAIN LOOP
    # ==================================

    async def _loop(self):

        while self.running:

            try:
                await self._check_all()

            except asyncio.CancelledError:
                raise

            except Exception as e:
                print(f"Limit engine error: {e}")

            await asyncio.sleep(15)

    # ==================================
    # CHECK ALL ACTIVE ORDERS
    # ==================================

    async def _check_all(self):

        now = datetime.now(timezone.utc).isoformat()

        async with aiosqlite.connect(DB_PATH) as db:

            db.row_factory = aiosqlite.Row

            # Expire old orders
            await db.execute("""
                UPDATE limit_orders
                SET status = 'expired'
                WHERE status = 'active'
                AND expires_at IS NOT NULL
                AND expires_at < ?
            """, (now,))

            await db.commit()

            # Fetch active orders
            async with db.execute("""
                SELECT * FROM limit_orders
                WHERE status = 'active'
            """) as cur:

                orders = [
                    dict(row)
                    for row in await cur.fetchall()
                ]

        # ==================================
        # PROCESS EACH ORDER
        # ==================================

        for order in orders:

            try:

                data = await get_token_data(
                    order["token_mint"]
                )

                current_mcap = float(
                    data.get("mcap") or 0
                )

                entry_mcap = float(
                    order.get("entry_mcap") or 0
                )

                if current_mcap <= 0 or entry_mcap <= 0:
                    continue

                side = order["side"]

                triggered = (
                    side == "buy"
                    and current_mcap <= entry_mcap
                ) or (
                    side == "sell"
                    and current_mcap >= entry_mcap
                )

                if not triggered:
                    continue

                # ==================================
                # PREVENT DUPLICATE EXECUTION
                # ==================================

                async with aiosqlite.connect(DB_PATH) as db:

                    cursor = await db.execute("""
                        UPDATE limit_orders
                        SET status = 'processing'
                        WHERE id = ?
                        AND status = 'active'
                    """, (order["id"],))

                    await db.commit()

                    if cursor.rowcount != 1:
                        continue

                # ==================================
                # EXECUTE TRADE
                # ==================================

                if side == "buy":

                    result = await buy_with_usdc(
                        user_id=order["user_id"],
                        token_mint=order["token_mint"],
                        amount_usdc=float(
                            order["amount_usdc"]
                        )
                    )

                elif side == "sell":
                    balance = await get_token_balance_info(
                        order["user_id"], order["token_mint"]
                    )
                    amount_tokens = int(order["amount_tokens"])
                    if not balance.get("success"):
                        result = {
                            "success": False,
                            "error": "Unable to verify token balance before limit sell",
                        }
                    elif amount_tokens > int(balance["raw_amount"]):
                        result = {
                            "success": False,
                            "error": "Insufficient token balance before limit sell",
                        }
                    else:
                        result = await sell_to_usdc(
                            user_id=order["user_id"],
                            token_mint=order["token_mint"],
                            amount_tokens=amount_tokens
                        )

                else:

                    result = {
                        "success": False,
                        "error": "Invalid order side"
                    }

                signature = result.get("signature")
                error = result.get(
                    "error",
                    "Unknown execution result"
                )

                # ==================================
                # SAVE EXECUTION RESULT
                # ==================================

                async with aiosqlite.connect(DB_PATH) as db:

                    if result.get("success") and signature:

                        await db.execute("""
                            UPDATE limit_orders
                            SET status = 'submitted',
                                tx_signature = ?,
                                error_msg = NULL
                            WHERE id = ?
                        """, (
                            signature,
                            order["id"]
                        ))

                    else:

                        await db.execute("""
                            UPDATE limit_orders
                            SET status = 'needs_review',
                                error_msg = ?
                            WHERE id = ?
                        """, (
                            str(error),
                            order["id"]
                        ))

                    await db.commit()

                print(
                    f"LIMIT {side.upper()} | "
                    f"Order: {order['id']} | "
                    f"Success: {result.get('success')} | "
                    f"Signature: {signature}"
                )

                # ==================================
                # NOTIFICATION
                # ==================================

                try:

                    await notify(
                        order["user_id"],
                        "trade",
                        (
                            f"Limit {side.title()} Submitted"
                            if result.get("success")
                            else f"Limit {side.title()} Needs Review"
                        ),
                        (
                            f"Token: {order['token_symbol']}\n"
                            f"Current Mcap: {current_mcap:,.2f}\n"
                            f"Entry Mcap: {entry_mcap:,.2f}"
                        ),
                        tx_signature=signature
                    )

                except Exception as e:

                    print(
                        f"Limit order notification failed: {e}"
                    )

            except Exception as e:

                print(
                    f"Limit order {order['id']} error: {e}"
                )

                # Do not automatically retry uncertain trades
                async with aiosqlite.connect(DB_PATH) as db:
                    await db.execute("""
                        UPDATE limit_orders
                        SET status = 'needs_review',
                            error_msg = ?
                        WHERE id = ?
                        AND status = 'processing'
                    """, (
                        str(e),
                        order["id"]
                    ))

                    await db.commit()


# ==================================
# LIMIT ENGINE INSTANCE
# ==================================

limit_engine = LimitOrderEngine() 
