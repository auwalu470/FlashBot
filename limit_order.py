
import asyncio
import aiosqlite
import math
from datetime import datetime, timezone
from uuid import uuid4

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
            "request_id": "ALTER TABLE limit_orders ADD COLUMN request_id TEXT",
            "wallet_address": "ALTER TABLE limit_orders ADD COLUMN wallet_address TEXT",
            "token_decimals": "ALTER TABLE limit_orders ADD COLUMN token_decimals INTEGER",
        }

        for column, sql in migrations.items():
            if column not in columns:
                await db.execute(sql)

        await db.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS limit_orders_request_id ON limit_orders(request_id)"
        )
        await db.execute("""
            CREATE TRIGGER IF NOT EXISTS limit_orders_require_request_id
            BEFORE INSERT ON limit_orders
            WHEN NEW.request_id IS NULL OR trim(NEW.request_id) = ''
            BEGIN
                SELECT RAISE(ABORT, 'request_id is required');
            END
        """)
        await db.execute("""
            CREATE TRIGGER IF NOT EXISTS limit_orders_keep_request_id
            BEFORE UPDATE OF request_id ON limit_orders
            WHEN OLD.request_id IS NOT NULL AND (NEW.request_id IS NULL OR trim(NEW.request_id) = '')
            BEGIN
                SELECT RAISE(ABORT, 'request_id is required');
            END
        """)
        await db.execute("""
            UPDATE limit_orders
            SET status = 'needs_review',
                error_msg = 'Limit sell order is missing wallet or decimals information'
            WHERE side = 'sell' AND status = 'active'
            AND (wallet_address IS NULL OR wallet_address = '' OR token_decimals IS NULL)
        """)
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
    request_id: str | None = None,
    wallet_address: str | None = None,
    token_decimals: int | None = None,
):

    if request_id is not None:
        if not isinstance(request_id, str) or not request_id.strip():
            return {"success": False, "error": "Invalid request ID"}
        existing = await get_limit_order_by_request_id(user_id, request_id)
        if existing:
            return {"success": True, "already_created": True, "order_id": existing["id"]}

    if side not in ("buy", "sell"):
        return {"success": False, "error": "Invalid side"}

    try:
        entry_mcap = float(entry_mcap)
    except (TypeError, ValueError, OverflowError):
        return {"success": False, "error": "Invalid Entry Mcap"}
    if not math.isfinite(entry_mcap) or entry_mcap <= 0:
        return {"success": False, "error": "Invalid Entry Mcap"}

    if side == "buy" and amount_usdc <= 0:
        return {"success": False, "error": "Invalid USDC amount"}

    if side == "sell" and amount_tokens <= 0:
        return {"success": False, "error": "Invalid token amount"}

    if side == "sell" and (not wallet_address or not isinstance(token_decimals, int)
                           or not 0 <= token_decimals <= 255):
        return {"success": False, "error": "Missing wallet or token decimals"}

    if request_id is None:
        request_id = uuid4().hex

    now = datetime.now(timezone.utc).isoformat()

    async with aiosqlite.connect(DB_PATH) as db:

        cursor = await db.execute("""
            INSERT INTO limit_orders (
                user_id, side, token_mint, token_symbol,
                amount_usdc, amount_tokens, entry_mcap,
                tp_data, sl_price, sl_token_pct,
                status, created_at, request_id, wallet_address, token_decimals
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)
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
            request_id,
            wallet_address,
            token_decimals,
        ))

        await db.commit()
        if cursor.rowcount == 0:
            async with db.execute(
                "SELECT id, user_id FROM limit_orders WHERE request_id = ?", (request_id,)
            ) as existing_cursor:
                existing = await existing_cursor.fetchone()
            if not existing or existing[1] != user_id:
                return {"success": False, "error": "Request ID belongs to another order"}
            return {"success": True, "already_created": True, "order_id": existing[0]}

    return {"success": True, "already_created": False, "order_id": cursor.lastrowid}


async def get_limit_order_by_request_id(user_id: int, request_id: str):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT id, status FROM limit_orders WHERE user_id = ? AND request_id = ?",
            (user_id, request_id),
        ) as cursor:
            row = await cursor.fetchone()
    return dict(row) if row else None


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

                try:
                    current_mcap = float(data.get("mcap") or 0)
                    entry_mcap = float(order.get("entry_mcap") or 0)
                except (TypeError, ValueError, OverflowError):
                    continue

                if (not math.isfinite(current_mcap) or not math.isfinite(entry_mcap)
                        or current_mcap <= 0 or entry_mcap <= 0):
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
                    amount_tokens = int(order["amount_tokens"])
                    balance = await get_token_balance_info(
                        order["user_id"], order["token_mint"]
                    )
                    if not order.get("wallet_address") or order.get("token_decimals") is None:
                        result = {
                            "success": False,
                            "error": "Limit sell order is missing wallet or decimals information",
                        }
                    elif not balance.get("success"):
                        result = {
                            "success": False,
                            "error": "Unable to verify token balance before limit sell",
                        }
                    elif balance.get("wallet_address") != order["wallet_address"]:
                        result = {
                            "success": False,
                            "error": "Active wallet does not match the limit order wallet",
                        }
                    elif balance.get("decimals") != order["token_decimals"]:
                        result = {
                            "success": False,
                            "error": "Token decimals changed before limit sell",
                        }
                    elif amount_tokens <= 0:
                        result = {"success": False, "error": "Invalid limit sell amount"}
                    elif amount_tokens > int(balance["raw_amount"]):
                        result = {
                            "success": False,
                            "error": "Insufficient token balance before limit sell",
                        }
                    else:
                        result = await sell_to_usdc(
                            user_id=order["user_id"],
                            token_mint=order["token_mint"],
                            amount_tokens=amount_tokens,
                            expected_wallet=order["wallet_address"],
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
