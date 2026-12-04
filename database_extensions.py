import aiosqlite
from config import DB_PATH

async def init_extended_db() -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS positions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                token_mint TEXT NOT NULL,
                token_symbol TEXT,
                amount_raw TEXT NOT NULL,
                amount_ui REAL NOT NULL,
                avg_buy_price_usd REAL NOT NULL,
                total_cost_usdc REAL NOT NULL,
                realized_pnl_usdc REAL NOT NULL DEFAULT 0,
                opened_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(user_id, token_mint)
            );

            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                alert_type TEXT NOT NULL,
                target TEXT NOT NULL,
                threshold REAL,
                note TEXT,
                is_active INTEGER NOT NULL DEFAULT 1,
                triggered_at TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                category TEXT NOT NULL,
                title TEXT NOT NULL,
                body TEXT,
                tx_signature TEXT,
                sent_at TEXT NOT NULL,
                read_at TEXT
            );

            CREATE TABLE IF NOT EXISTS trade_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                trade_id TEXT NOT NULL,
                side TEXT NOT NULL,
                token_mint TEXT NOT NULL,
                token_symbol TEXT,
                amount_raw TEXT NOT NULL,
                amount_ui REAL NOT NULL,
                price_usd REAL NOT NULL,
                total_usdc REAL NOT NULL,
                fee_usdc REAL NOT NULL,
                slippage_bps INTEGER NOT NULL,
                tx_signature TEXT NOT NULL,
                status TEXT NOT NULL,
                error_msg TEXT,
                created_at TEXT NOT NULL
            );
        """)
        await db.commit()
