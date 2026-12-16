import aiosqlite
from dataclasses import dataclass
from config import DB_PATH

DEFAULT_SETTINGS = {
    "slippage_bps": 100, "sl_slippage_bps": 2000, "priority_fee_lamports": 5000, 
    "auto_slippage": 0, "daily_summary": 1, "pnl_card": 1, "chart_preview": 0, "liquidity_protection": 1,
    "buy_amt_1": 5.0, "buy_amt_2": 10.0, "buy_amt_3": 25.0, "buy_amt_4": 50.0,
    "sell_pct_1": 25, "sell_pct_2": 50, "sell_pct_3": 75, "sell_pct_4": 100
}

@dataclass
class UserSettings:
    telegram_id: int
    slippage_bps: int
    sl_slippage_bps: int
    priority_fee_lamports: int
    auto_slippage: bool
    daily_summary: bool
    pnl_card: bool
    chart_preview: bool
    token_preview: bool
    liquidity_protection: bool
    buy_amt_1: float
    buy_amt_2: float
    buy_amt_3: float
    buy_amt_4: float
    sell_pct_1: int
    sell_pct_2: int
    sell_pct_3: int
    sell_pct_4: int

async def init_settings_db():
    async with aiosqlite.connect(DB_PATH) as db:
        # 1. Create table if not exists (with basic columns)
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS user_settings (
                telegram_id INTEGER PRIMARY KEY,
                slippage_bps INTEGER NOT NULL DEFAULT 100,
                sl_slippage_bps INTEGER NOT NULL DEFAULT 2000,
                priority_fee_lamports INTEGER NOT NULL DEFAULT 5000,
                auto_slippage INTEGER NOT NULL DEFAULT 0,
                daily_summary INTEGER NOT NULL DEFAULT 1,
                updated_at TEXT NOT NULL
            );
        """)
        
        # 2. Migrate old table by adding new columns
        new_columns = [
            ("pnl_card", "INTEGER NOT NULL DEFAULT 1"),
            ("chart_preview", "INTEGER NOT NULL DEFAULT 0"),
            ("token_preview", "INTEGER NOT NULL DEFAULT 0"),
            ("liquidity_protection", "INTEGER NOT NULL DEFAULT 1"),
            ("buy_amt_1", "REAL NOT NULL DEFAULT 5.0"),
            ("buy_amt_2", "REAL NOT NULL DEFAULT 10.0"),
            ("buy_amt_3", "REAL NOT NULL DEFAULT 25.0"),
            ("buy_amt_4", "REAL NOT NULL DEFAULT 50.0"),
            ("sell_pct_1", "INTEGER NOT NULL DEFAULT 25"),
            ("sell_pct_2", "INTEGER NOT NULL DEFAULT 50"),
            ("sell_pct_3", "INTEGER NOT NULL DEFAULT 75"),
            ("sell_pct_4", "INTEGER NOT NULL DEFAULT 100")
        ]
        
        for col_name, col_type in new_columns:
            try:
                await db.execute(f"ALTER TABLE user_settings ADD COLUMN {col_name} {col_type};")
            except aiosqlite.OperationalError:
                pass # Column already exists, skip
                
        await db.commit()

async def get_settings(telegram_id: int) -> UserSettings:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM user_settings WHERE telegram_id = ?", (telegram_id,)) as cur:
            row = await cur.fetchone()
        if not row:
            from datetime import datetime, timezone
            now = datetime.now(timezone.utc).isoformat()
            await db.execute("INSERT INTO user_settings (telegram_id, updated_at) VALUES (?, ?)", (telegram_id, now))
            await db.commit()
            return await get_settings(telegram_id)
            
    return UserSettings(
        telegram_id=row["telegram_id"], slippage_bps=row["slippage_bps"], sl_slippage_bps=row["sl_slippage_bps"],
        priority_fee_lamports=row["priority_fee_lamports"], auto_slippage=bool(row["auto_slippage"]), 
        daily_summary=bool(row["daily_summary"]),
        pnl_card=bool(row["pnl_card"]),
        chart_preview=bool(row["chart_preview"]),
        token_preview=bool(row["token_preview"]),        liquidity_protection=bool(row["liquidity_protection"]),
        buy_amt_1=row["buy_amt_1"], buy_amt_2=row["buy_amt_2"], buy_amt_3=row["buy_amt_3"], buy_amt_4=row["buy_amt_4"],
        sell_pct_1=row["sell_pct_1"], sell_pct_2=row["sell_pct_2"], sell_pct_3=row["sell_pct_3"], sell_pct_4=row["sell_pct_4"]
    )

async def update_setting(telegram_id: int, key: str, value):
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(f"UPDATE user_settings SET {key} = ?, updated_at = ? WHERE telegram_id = ?", (value, now, telegram_id))
        await db.commit()

def bps_to_percent(bps: int) -> str:
    return f"{bps / 100:.2f}%"aa
