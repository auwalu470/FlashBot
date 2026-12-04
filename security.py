import os
import base64
import hashlib
import hmac
from datetime import datetime, timezone, timedelta
import aiosqlite
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from config import DB_PATH

MASTER_KEY = bytes.fromhex(os.getenv("MASTER_ENCRYPTION_KEY", "00" * 32))

def encrypt_private_key(plaintext_b58: str, user_id: int) -> str:
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=str(user_id).encode(), iterations=200_000)
    user_key = kdf.derive(MASTER_KEY)
    aesgcm = AESGCM(user_key)
    nonce = os.urandom(12)
    ciphertext = aesgcm.encrypt(nonce, plaintext_b58.encode(), None)
    return base64.b64encode(nonce + ciphertext).decode()

def decrypt_private_key(encrypted_b64: str, user_id: int) -> str:
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=str(user_id).encode(), iterations=200_000)
    user_key = kdf.derive(MASTER_KEY)
    raw = base64.b64decode(encrypted_b64)
    nonce, ciphertext = raw[:12], raw[12:]
    aesgcm = AESGCM(user_key)
    return aesgcm.decrypt(nonce, ciphertext, None).decode()

def _hash_pin(pin: str, user_id: int) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), str(user_id).encode(), 200_000).hex()

async def init_security_db() -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS user_security (
                telegram_id INTEGER PRIMARY KEY,
                encrypted_wallet TEXT,
                pin_hash TEXT,
                pin_enabled INTEGER NOT NULL DEFAULT 0,
                failed_attempts INTEGER NOT NULL DEFAULT 0,
                locked_until TEXT,
                updated_at TEXT NOT NULL
            );
        """)
        await db.commit()

async def get_wallet(telegram_id: int) -> str | None:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT encrypted_wallet FROM user_security WHERE telegram_id = ?", (telegram_id,)) as cur:
            row = await cur.fetchone()
    if not row or not row[0]: return None
    return decrypt_private_key(row[0], telegram_id)

async def set_wallet(telegram_id: int, private_key_b58: str) -> None:
    enc = encrypt_private_key(private_key_b58, telegram_id)
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """INSERT INTO user_security (telegram_id, encrypted_wallet, updated_at) VALUES (?, ?, ?)
               ON CONFLICT(telegram_id) DO UPDATE SET encrypted_wallet = excluded.encrypted_wallet, updated_at = excluded.updated_at""",
            (telegram_id, enc, now))
        await db.commit()
