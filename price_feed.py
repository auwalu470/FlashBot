import aiohttp
import requests


async def get_token_data(mint: str) -> dict:
    default_data = {
        "price": "0",
        "mcap": 0.0,
        "volume": 0.0,
        "liquidity": 0.0,
        "symbol": mint[:4].upper(),
        "name": "Unknown Token",
        "image": None
    }

    url = f"https://api.dexscreener.com/latest/dex/tokens/{mint}"

    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=5) as response:
                if response.status == 200:
                    data = await response.json()

                    if data.get("pairs"):
                        pair = data["pairs"][0]
                        token = pair.get("baseToken", {})
                        info = pair.get("info", {})

                        return {
                            "price": pair.get("priceUsd") or "0",
                            "mcap": float(
                                pair.get("marketCap") or
                                pair.get("fdv") or 0
                            ),
                            "volume": float(
                                (pair.get("volume") or {}).get("h24") or 0
                            ),
                            "liquidity": float(
                                (pair.get("liquidity") or {}).get("usd") or 0
                            ),
                            "symbol": token.get("symbol") or mint[:4].upper(),
                            "name": token.get("name") or "Unknown Token",
                            "image": info.get("imageUrl")
                        }

    except Exception as e:
        print(f"Error fetching token data: {e}")

    return default_data
                    

def get_token_price(mint: str) -> float | None:
    try:
        url = f"https://api.dexscreener.com/latest/dex/tokens/{mint}"
        res = requests.get(url, timeout=3)

        if res.status_code == 200:
            data = res.json()

            if data.get("pairs"):
                return float(
                    data["pairs"][0].get("priceUsd") or 0
                )

    except Exception as e:
        print(f"Error fetching token price: {e}")

    return None
                    
