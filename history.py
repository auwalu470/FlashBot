import aiosqlite
from datetime import datetime, timezone
from config import DB_PATH

async def log_trade(user_id, trade_id, side, token_mint, token_symbol, amount_raw, amount_ui, price_usd, total_usdc, fee_usdc, slippage_bps, tx_signature, status="success"):
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""INSERT INTO trade_history (user_id, trade_id, side, token_mint, token_symbol, amount_raw, amount_ui, price_usd, total_usdc, fee_usdc, slippage_bps, tx_signature, status, created_at) 
                            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                         (user_id, trade_id, side, token_mint, token_symbol, str(amount_raw), amount_ui, price_usd, total_usdc, fee_usdc, slippage_bps, tx_signature, status, now))
        await db.commit()

async def get_trade_history(user_id, limit=10, token_mint=None):
    query = "SELECT * FROM trade_history WHERE user_id=?"
    params = [user_id]
    if token_mint:
        query += " AND token_mint=?"
        params.append(token_mint)
    query += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(query, params) as cur:
            return [dict(r) for r in await cur.fetchall()]

def format_history(items, limit=10):
    if not items: return "📭 _No trades yet._"
    lines = []
    for i, t in enumerate(items[:limit], 1):
        emoji = "🟢" if t["side"] == "buy" else "🔴"
        sym = t["token_symbol"] or t["token_mint"][:6]
        when = datetime.fromisoformat(t["created_at"]).strftime("%m-%d %H:%M")
        lines.append(f"{i}. {emoji} **{t['side'].upper()}** {sym} `${t['total_usdc']:.2f}` — {when}")
    return "\n".join(lines)
