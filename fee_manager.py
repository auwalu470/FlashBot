import aiosqlite
from datetime import datetime, timezone
from config import DB_PATH, PLATFORM_FEE_BPS, FIRST_TRADE_FEE_BPS, MAX_FEE_USDC, REFERRAL_SHARE_BPS

async def init_fee_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                trade_id TEXT UNIQUE NOT NULL,
                amount_usd REAL NOT NULL,
                fee_usdc REAL NOT NULL,
                is_first_trade INTEGER NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS referral_earnings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                referrer_id INTEGER NOT NULL,
                referee_id INTEGER NOT NULL,
                trade_id TEXT NOT NULL,
                reward_usdc REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL
            );
        """)
        await db.commit()

async def has_traded_before(user_id: int) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT 1 FROM trades WHERE user_id = ? LIMIT 1", (user_id,)) as cur:
            return await cur.fetchone() is not None

async def record_trade(user_id: int, trade_id: str, amount_usd: float, referrer_id: int = None, is_first_trade: bool = False):
    bps = 0 if is_first_trade else PLATFORM_FEE_BPS
    gross_fee = amount_usd * (bps / 10_000)
    final_fee = min(gross_fee, MAX_FEE_USDC) if bps > 0 else 0.0
    ref_reward = final_fee * (REFERRAL_SHARE_BPS / 10_000)
    
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("INSERT INTO trades (user_id, trade_id, amount_usd, fee_usdc, is_first_trade, created_at) VALUES (?,?,?,?,?,?)",
                         (user_id, trade_id, amount_usd, final_fee, int(is_first_trade), now))
        if referrer_id and ref_reward > 0:
            await db.execute("INSERT INTO referral_earnings (referrer_id, referee_id, trade_id, reward_usdc, status, created_at) VALUES (?,?,?,?,'pending',?)",
                             (referrer_id, user_id, trade_id, ref_reward, now))
        await db.commit()
    return final_fee, ref_reward

async def get_pending_rewards(referrer_id: int) -> float:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COALESCE(SUM(reward_usdc),0.0) FROM referral_earnings WHERE referrer_id=? AND status='pending'", (referrer_id,)) as cur:
            row = await cur.fetchone()
            return float(row[0]) if row else 0.0

# ============================================================
# SABON FUNCTIONS DON REWARDS
# ============================================================

async def get_referral_count(referrer_id: int) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT COUNT(DISTINCT referee_id) FROM referral_earnings WHERE referrer_id = ?",
            (referrer_id,),
        ) as cur:
            row = await cur.fetchone()
            return int(row[0]) if row else 0

async def get_total_rewards(referrer_id: int) -> float:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT COALESCE(SUM(reward_usdc), 0.0) FROM referral_earnings WHERE referrer_id = ?",
            (referrer_id,),
        ) as cur:
            row = await cur.fetchone()
            return float(row[0]) if row else 0.0
