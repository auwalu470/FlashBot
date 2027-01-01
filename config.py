import os
from dotenv import load_dotenv

load_dotenv()

# Detect network from RPC URL
SOLANA_RPC_URL = os.getenv("SOLANA_RPC_URL", "https://api.mainnet-beta.solana.com")
IS_DEVNET = "devnet" in SOLANA_RPC_URL

# USDC mint differs by network
USDC_MINT = (
    "4zMMC9srt5Ri5X14GAgXhaHii3GnPAEERYPJgZJDncDU"  # devnet
    if IS_DEVNET
    else "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"  # mainnet
)

# Fee settings
PLATFORM_FEE_BPS = 20          # 0.20%
FIRST_TRADE_FEE_BPS = 0        # 0% for first trade
MAX_FEE_USDC = 5.0             # Cap at $5 per trade
REFERRAL_SHARE_BPS = 2000      # 20% of fee to referrer

# Database
DB_PATH = os.getenv("DB_PATH", "flashbot.db")
POSTGRES_DSN = os.getenv("FLASHBOT_POSTGRES_DSN")
POSTGRES_POOL_MIN_SIZE = int(os.getenv("POSTGRES_POOL_MIN_SIZE", "1"))
POSTGRES_POOL_MAX_SIZE = int(os.getenv("POSTGRES_POOL_MAX_SIZE", "10"))

# Jupiter Trigger V2
JUPITER_API_KEY = os.getenv("JUPITER_API_KEY", "")
JUPITER_TRIGGER_BASE_URL = "https://api.jup.ag/trigger/v2"

# Solana WebSocket
SOLANA_WS_URL = os.getenv("SOLANA_WS_URL", "")

# Copy Trade Settings
COPY_RATIO = float(os.getenv("COPY_RATIO", "1.0"))
MAX_COPY_TRADE_USDC = float(os.getenv("MAX_COPY_TRADE_USDC", "100.0"))

# Auto Trade
AUTO_TRADE_INTERVAL = int(os.getenv("AUTO_TRADE_INTERVAL", "60"))
