
import aiohttp
import logging
from typing import Optional

logger = logging.getLogger(__name__)

DEXSCREENER_URL = (
    "https://api.dexscreener.com/latest/dex/tokens/{}"
)

USDC_MINT = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"

async def get_pumpswap_pool(
    token_mint: str
) -> Optional[dict]:

    if not token_mint or len(token_mint) < 32:
        return None

    timeout = aiohttp.ClientTimeout(total=10)

    try:
        async with aiohttp.ClientSession(
            timeout=timeout
        ) as session:

            async with session.get(
                DEXSCREENER_URL.format(token_mint)
            ) as response:

                if response.status != 200:
                    logger.warning(
                        "DexScreener returned HTTP %s",
                        response.status
                    )
                    return None

                data = await response.json()

        pairs = data.get("pairs") or []

        candidates = []

        for pair in pairs:
            if pair.get("chainId") != "solana":
                continue

            if pair.get("dexId", "").lower() != "pumpswap":
                continue

            base = pair.get("baseToken") or {}
            quote = pair.get("quoteToken") or {}

            if base.get("address") != token_mint:
                continue

            if quote.get("address") != USDC_MINT:
                continue

            pool_address = pair.get("pairAddress")
            if not pool_address:
                continue

            liquidity = pair.get("liquidity") or {}
            liquidity_usd = float(
                liquidity.get("usd") or 0
            )

            candidates.append({
                "token_mint": token_mint,
                "pool_address": pool_address,
                "dex": "pumpswap",
                "base_symbol": base.get("symbol", "UNKNOWN"),
                "quote_symbol": quote.get("symbol", "USDC"),
                "quote_mint": USDC_MINT,
                "price_usd": float(
                    pair.get("priceUsd") or 0
                ),
                "liquidity_usd": liquidity_usd,
                "volume_24h": float(
                    (pair.get("volume") or {}).get("h24") or 0
                ),
                "url": pair.get("url")
            })

        if not candidates:
            return None

        candidates.sort(
            key=lambda item: item["liquidity_usd"],
            reverse=True
        )

        return candidates[0]

    except (aiohttp.ClientError, ValueError, TypeError):
        logger.exception("Token scanner error")
        return None

    except Exception:
        logger.exception("Unexpected scanner error")
        return None


async def get_token_pool_address(
    token_mint: str
) -> Optional[str]:

    pool = await get_pumpswap_pool(token_mint)

    if not pool:
        return None

    return pool["pool_address"]
