import aiosqlite
from dataclasses import dataclass
from config import DB_PATH

DEFAULT_SETTINGS = {
    "slippage_bps": 100,
    "sl_slippage_bps": 2000,
    "priority_fee_lamports": 5000,
    "auto_slippage": 0,
    "daily_summary": 1,
}
SLIPPAGE_MIN_BPS = 10
SLIPPAGE_MAX_BPS = 5000
PRIORITY_FEE_MIN = 1000
PRIORITY_FEE_MAX = 1_000_000

@dataclass
class UserSettings:
    telegram_id: int
    slippage_bps: int
    sl_slippage_bps: int
    priority_fee_lamports: int
    auto_slippage: bool
    daily_summary: bool

async def init_settings_db() -> None:
    async with aiosqlite.connect(DB_PATH) as db:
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
        await db.commit()

async def get_settings(telegram_id: int) -> UserSettings:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM user_settings WHERE telegram_id = ?", (telegram_id,)) as cur:
            row = await cur.fetchone()
        if not row:
            from datetime import datetime, timezone
            now = datetime.now(timezone.utc).isoformat()
            await db.execute(
                """INSERT INTO user_settings (telegram_id, slippage_bps, sl_slippage_bps, priority_fee_lamports, auto_slippage, daily_summary, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (telegram_id, 100, 2000, 5000, 0, 1, now))
            await db.commit()
            return UserSettings(telegram_id=telegram_id, **DEFAULT_SETTINGS)
        return UserSettings(
            telegram_id=row["telegram_id"], slippage_bps=row["slippage_bps"],
            sl_slippage_bps=row["sl_slippage_bps"], priority_fee_lamports=row["priority_fee_lamports"],
            auto_slippage=bool(row["auto_slippage"]), daily_summary=bool(row["daily_summary"])
        )

async def update_setting(telegram_id: int, key: str, value) -> bool:
    if key == "slippage_bps" and not (SLIPPAGE_MIN_BPS <= value <= SLIPPAGE_MAX_BPS): return False
    if key == "sl_slippage_bps" and not (100 <= value <= 5000): return False
    if key == "priority_fee_lamports" and not (PRIORITY_FEE_MIN <= value <= PRIORITY_FEE_MAX): return False
    if key in ("auto_slippage", "daily_summary"): value = int(bool(value))
    
    from datetime import datetime, timezone
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(f"UPDATE user_settings SET {key} = ?, updated_at = ? WHERE telegram_id = ?", (value, now, telegram_id))
        await db.commit()
    return True

def bps_to_percent(bps: int) -> str:
    return f"{bps / 100:.2f}%"
