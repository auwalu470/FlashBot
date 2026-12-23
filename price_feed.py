
import os
import aiohttp
import requests


def jupiter_headers():
    api_key = os.getenv("JUPITER_API_KEY", "").strip()
    headers = {}
    if api_key:
        headers["x-api-key"] = api_key
    return headers


async def get_token_data(mint: str, *, raise_on_error: bool = False) -> dict:
    default_data = {
        "price": "0",
        "mcap": 0.0,
        "volume": 0.0,
        "liquidity": 0.0,
        "symbol": mint[:4].upper(),
        "name": "Unknown Token",
        "image": None
    }

    url = "https://api.jup.ag/tokens/v2/search"

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                url,
                params={"query": mint},
                headers=jupiter_headers(),
                timeout=aiohttp.ClientTimeout(total=10)
            ) as response:

                if response.status != 200:
                    raise ValueError(f"Jupiter API error: {response.status}")

                data = await response.json()
                print("JUPITER STATUS:", response.status)
                print("JUPITER RESPONSE:", str(data)[:3000])

                if not isinstance(data, list):
                    raise ValueError("Invalid Jupiter token response")

                # Match exact mint address
                token = next(
                    (
                        item for item in data
                        if item.get("id") == mint
                    ),
                    None
                )

                if not token:
                    raise ValueError("Token not found in Jupiter response")

                stats = token.get("stats24h") or {}

                return {
                    "price": str(token.get("usdPrice") or "0"),
                    "mcap": float(token.get("mcap") or 0),
                    "volume": float(stats.get("volume") or 0),
                    "liquidity": float(
                        token.get("liquidity") or 0
                    ),
                    "symbol": token.get("symbol") or mint[:4].upper(),
                    "name": token.get("name") or "Unknown Token",
                    "image": token.get("icon")
                }

    except Exception as e:
        print(f"Jupiter token data error: {e}")
        if raise_on_error:
            raise

    return default_data


def get_token_price(mint: str) -> float | None:
    try:
        url = "https://api.jup.ag/price/v3"

        response = requests.get(
            url,
            params={"ids": mint},
            headers=jupiter_headers(),
            timeout=5
        )

        if response.status_code == 200:
            data = response.json()
            token_data = data.get(mint, {})

            price = token_data.get("usdPrice")

            if price is not None:
                return float(price)

    except Exception as e:
        print(f"Jupiter price error: {e}")

    return None
                
