import os
import requests
from config import JUPITER_API_KEY

JUP_BASE = "https://api.jup.ag"
HEADERS = {"x-api-key": JUPITER_API_KEY}

def get_token_price(mint: str) -> float | None:
    try:
        url = f"{JUP_BASE}/tokens/v2/search"
        resp = requests.get(url, params={"query": mint}, headers=HEADERS, timeout=10)
        if resp.status_code == 200:
            data = resp.json()
            if isinstance(data, list) and len(data) > 0:
                return data[0].get("usdPrice")
    except Exception:
        pass
    return None
