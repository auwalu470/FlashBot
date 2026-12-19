import aiosqlite
from datetime import datetime, timezone
from config import DB_PATH
from price_feed import get_token_price

async def init_tracker_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS positions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                token_mint TEXT NOT NULL,
                token_symbol TEXT NOT NULL,
                amount_raw TEXT NOT NULL,
                amount_ui REAL NOT NULL,
                avg_buy_price_usd REAL NOT NULL,
                total_cost_usdc REAL NOT NULL,
                realized_pnl_usdc REAL DEFAULT 0,
                opened_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(user_id, token_mint)
            )
        """)

        await db.commit()
async def record_buy(user_id, token_mint, token_symbol, amount_raw, amount_ui, price_usd, total_cost_usdc):
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM positions WHERE user_id=? AND token_mint=?", (user_id, token_mint)) as cur:
            existing = await cur.fetchone()
            
        if existing:
            old_amt, old_cost = existing["amount_ui"], existing["total_cost_usdc"]
            new_amt, new_cost = old_amt + amount_ui, old_cost + total_cost_usdc
            new_avg = new_cost / new_amt if new_amt > 0 else 0
            await db.execute("UPDATE positions SET amount_raw=?, amount_ui=?, avg_buy_price_usd=?, total_cost_usdc=?, updated_at=? WHERE id=?",
                             (str(int(existing["amount_raw"]) + amount_raw), new_amt, new_avg, new_cost, now, existing["id"]))
        else:
            await db.execute("INSERT INTO positions (user_id, token_mint, token_symbol, amount_raw, amount_ui, avg_buy_price_usd, total_cost_usdc, opened_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                             (user_id, token_mint, token_symbol, str(amount_raw), amount_ui, price_usd, total_cost_usdc, now, now))
        await db.commit()

async def record_sell(user_id, token_mint, amount_raw, amount_ui, price_usd):
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM positions WHERE user_id=? AND token_mint=?", (user_id, token_mint)) as cur:
            pos = await cur.fetchone()
        if not pos: return {"realized_pnl": 0.0}
        
        cost_removed = pos["avg_buy_price_usd"] * amount_ui
        realized_pnl = (price_usd * amount_ui) - cost_removed
        new_amt_raw = int(pos["amount_raw"]) - amount_raw
        new_amt_ui = pos["amount_ui"] - amount_ui
        
        if new_amt_raw <= 0:
            await db.execute("DELETE FROM positions WHERE id=?", (pos["id"],))
        else:
            await db.execute("UPDATE positions SET amount_raw=?, amount_ui=?, total_cost_usdc=total_cost_usdc-?, realized_pnl_usdc=realized_pnl_usdc+?, updated_at=? WHERE id=?",
                             (str(new_amt_raw), new_amt_ui, cost_removed, realized_pnl, now, pos["id"]))
        await db.commit()
    return {"realized_pnl": realized_pnl}

async def get_portfolio_summary(user_id):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM positions WHERE user_id=?", (user_id,)) as cur:
            rows = await cur.fetchall()
            
    positions, total_val, total_cost = [], 0.0, 0.0
    for r in rows:
        curr_price = get_token_price(r["token_mint"]) or r["avg_buy_price_usd"]
        curr_val = curr_price * r["amount_ui"]
        total_val += curr_val
        total_cost += r["total_cost_usdc"]
        positions.append({
            "token_mint": r["token_mint"], "token_symbol": r["token_symbol"],
            "amount_ui": r["amount_ui"], "avg_buy_price_usd": r["avg_buy_price_usd"],
            "current_price_usd": curr_price, "current_value_usdc": curr_val,
            "unrealized_pnl_usdc": curr_val - r["total_cost_usdc"],
            "pnl_pct": ((curr_val - r["total_cost_usdc"]) / r["total_cost_usdc"] * 100) if r["total_cost_usdc"] > 0 else 0,
            "realized_pnl_usdc": r["realized_pnl_usdc"]
        })
    return {
        "positions": positions, "position_count": len(positions),
        "total_value_usdc": total_val, "total_cost_usdc": total_cost,
        "total_unrealized_pnl": total_val - total_cost,
        "total_pnl": (total_val - total_cost) + sum(p["realized_pnl_usdc"] for p in positions)
                             }
