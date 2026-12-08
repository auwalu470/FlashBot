import aiosqlite
import hashlib
import os
import base64
from datetime import datetime, timezone
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from config import DB_PATH

MASTER_KEY = bytes.fromhex(os.getenv("MASTER_ENCRYPTION_KEY", "00" * 32))

def encrypt_private_key(plaintext_b58: str, user_id: int) -> str:
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=str(user_id).encode(), iterations=100_000)
    user_key = kdf.derive(MASTER_KEY)
    aesgcm = AESGCM(user_key)
    nonce = os.urandom(12)
    ciphertext = aesgcm.encrypt(nonce, plaintext_b58.encode(), None)
    return base64.b64encode(nonce + ciphertext).decode()

def decrypt_private_key(encrypted_b64: str, user_id: int) -> str:
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=str(user_id).encode(), iterations=100_000)
    user_key = kdf.derive(MASTER_KEY)
    raw = base64.b64decode(encrypted_b64)
    nonce, ciphertext = raw[:12], raw[12:]
    aesgcm = AESGCM(user_key)
    return aesgcm.decrypt(nonce, ciphertext, None).decode()

async def init_security_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS user_security (
                telegram_id INTEGER PRIMARY KEY,
                pin_hash TEXT,
                pin_enabled INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS user_wallets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telegram_id INTEGER NOT NULL,
                wallet_name TEXT DEFAULT 'Wallet',
                encrypted_key TEXT NOT NULL,
                is_active INTEGER DEFAULT 0
            );
        """)
        await db.commit()

async def set_pin(telegram_id: int, pin: str) -> None:
    pin_hash = hashlib.sha256(pin.encode()).hexdigest()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """INSERT INTO user_security (telegram_id, pin_hash, pin_enabled, updated_at) VALUES (?, ?, 1, ?)
               ON CONFLICT(telegram_id) DO UPDATE SET pin_hash = excluded.pin_hash, pin_enabled = 1""",
            (telegram_id, pin_hash, datetime.now(timezone.utc).isoformat())
        )
        await db.commit()

async def verify_pin(telegram_id: int, pin: str) -> bool:
    pin_hash = hashlib.sha256(pin.encode()).hexdigest()
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT pin_hash FROM user_security WHERE telegram_id = ?", (telegram_id,)) as cur:
            row = await cur.fetchone()
    return row and row[0] == pin_hash

async def pin_enabled(telegram_id: int) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT pin_enabled FROM user_security WHERE telegram_id = ?", (telegram_id,)) as cur:
            row = await cur.fetchone()
    return bool(row and row[0])

async def get_wallet(telegram_id: int) -> str | None:
    """Yana dawo da private key na wallet din da ake amfani da shi yanzu (Active)"""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT encrypted_key FROM user_wallets WHERE telegram_id = ? AND is_active = 1", (telegram_id,)) as cur:
            row = await cur.fetchone()
    if row and row[0]:
        return decrypt_private_key(row[0], telegram_id)
    return None
