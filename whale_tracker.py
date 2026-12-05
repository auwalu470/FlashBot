import asyncio
import aiosqlite
from config import DB_PATH, SOLANA_WS_URL
from notification_service import notify

async def init_whale_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS tracked_whales (
                id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, wallet_address TEXT, label TEXT DEFAULT 'Whale'
            );
        """)
        await db.commit()

class WhaleTrackerEngine:
    def __init__(self): 
        self.running = False
        
    async def start(self):
        if self.running or not SOLANA_WS_URL: 
            return
        self.running = True
        asyncio.create_task(self._listen())
        
    async def _listen(self):
        # Placeholder for WebSocket connection
        # We will fix the WebSocket logic later once the bot is live.
        while self.running:
            await asyncio.sleep(10)

whale_engine = WhaleTrackerEngine()
