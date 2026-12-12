import requests

def get_token_data(mint: str) -> dict:
    """
    Fetches real-time price and market cap from DexScreener.
    Returns a dictionary with 'price', 'mcap', and 'symbol'.
    """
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

def get_token_price(mint: str) -> float | None:
    """
    Legacy function to get just the price.
    Used by limit_order.py, alert_service.py, etc.
    """
    data = get_token_data(mint)
    if data["price"] > 0:
        return data["price"]
    return None
