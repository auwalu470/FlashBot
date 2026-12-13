import aiohttp

async def get_token_data(mint: str) -> dict:
    """Fetches real-time price and market cap from DexScreener without blocking."""
    default_data = {"price": 0.0, "mcap": 0.0, "symbol": mint[:4].upper()}
    url = f"https://api.dexscreener.com/latest/dex/tokens/{mint}"
    
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=5) as response:
                if response.status == 200:
                    data = await response.json()
                    if data.get("pairs"):
                        pair = data["pairs"][0]
                        price = float(pair.get("priceUsd", 0))
                        mcap = float(pair.get("fdv", 0))
                        symbol = pair.get("baseToken", {}).get("symbol", mint[:4].upper())
                        return {"price": price, "mcap": mcap, "symbol": symbol}
    except Exception as e:
        print(f"Error fetching price: {e}")
        
    return default_data

def get_token_price(mint: str) -> float | None:
    """Legacy function for limit_order and alerts."""
    # Wannan aiki ne na gaggawa don sauran fayiloli. 
    # Yana da kyau a mayar da su async daga baya, amma don yanzu zai yi aiki.
    import requests
    try:
        url = f"https://api.dexscreener.com/latest/dex/tokens/{mint}"
        res = requests.get(url, timeout=3)
        if res.status_code == 200:
            data = res.json()
            if data.get("pairs"):
                return float(data["pairs"][0].get("priceUsd", 0))
    except Exception:
        pass
    return None
