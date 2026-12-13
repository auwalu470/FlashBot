import requests
import asyncio

def _fetch_data(mint: str) -> dict:
    # Wannan shine tsohon code dinka na requests
    default_data = {"price": 0.0, "mcap": 0.0, "symbol": mint[:4].upper()}
    try:
        url = f"https://api.dexscreener.com/latest/dex/tokens/{mint}"
        response = requests.get(url, timeout=5)
        response.raise_for_status()
        data = response.json()
        
        if data.get("pairs"):
            pair = data["pairs"][0]
            price = float(pair.get("priceUsd", 0))
            mcap = float(pair.get("fdv", 0))
            symbol = pair.get("baseToken", {}).get("symbol", mint[:4].upper())
            return {"price": price, "mcap": mcap, "symbol": symbol}
    except Exception as e:
        print(f"Error fetching price: {e}")
    return default_data

async def get_token_data(mint: str) -> dict:
    # Wannan yana tura aikin zuwa wani thread don kada ya toshe bot din
    return await asyncio.to_thread(_fetch_data, mint)

def get_token_price(mint: str) -> float | None:
    # Wannan na tsohon aiki ne, amma yana iya zama blocking.
    # Idan ana amfani dashi a waje, zai fi kyau a bar shi haka.
    data = _fetch_data(mint)
    return data["price"] if data["price"] > 0 else None
