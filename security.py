import aiosqlite
from config import DB_PATH

async def init_security_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS user_security (
                telegram_id INTEGER PRIMARY KEY,
                encrypted_wallet TEXT,
                pin_hash TEXT,
                pin_enabled INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );
        """)
        await db.commit()

async def require_pin(update, context) -> bool:
    """
    Simple check for PIN. If PIN is disabled, returns True.
    """
    user_id = None
    if update.effective_user:
        user_id = update.effective_user.id
    elif update.callback_query:
        user_id = update.callback_query.from_user.id
        
    if not user_id:
        return True
        
    if not await pin_enabled(user_id):
        return True
        
    # Placeholder logic
    return True

async def get_wallet(telegram_id: int) -> str | None:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT encrypted_wallet FROM user_security WHERE telegram_id = ?", (telegram_id,)) as cur:
            row = await cur.fetchone()
    if not row or not row[0]: 
        return None
    return decrypt_private_key(row[0], telegram_id)
