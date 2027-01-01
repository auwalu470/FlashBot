"""Synthetic SQLite schemas and rows for the PostgreSQL migration tests."""

import sqlite3
from contextlib import closing
from pathlib import Path


APPLICATION_TABLES = frozenset({
    "trades",
    "referral_earnings",
    "positions",
    "alerts",
    "notifications",
    "trade_history",
    "user_security",
    "user_wallets",
    "user_settings",
    "limit_orders",
    "tracked_whales",
})

SYNTHETIC_CIPHERTEXT = "c3ludGhldGljLWVuY3J5cHRlZC1ub3QtYS1rZXk="
ORDER_STATES = ("active", "processing", "submitted", "needs_review", "expired", "cancelled")

SCHEMAS = {
    "trades": """
        CREATE TABLE trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            trade_id TEXT UNIQUE NOT NULL,
            amount_usd REAL NOT NULL,
            fee_usdc REAL NOT NULL,
            is_first_trade INTEGER NOT NULL,
            created_at TEXT NOT NULL
        )
    """,
    "referral_earnings": """
        CREATE TABLE referral_earnings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            referrer_id INTEGER NOT NULL,
            referee_id INTEGER NOT NULL,
            trade_id TEXT NOT NULL,
            reward_usdc REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL
        )
    """,
    "positions_extended": """
        CREATE TABLE positions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            token_mint TEXT NOT NULL,
            token_symbol TEXT,
            amount_raw TEXT NOT NULL,
            amount_ui REAL NOT NULL,
            avg_buy_price_usd REAL NOT NULL,
            total_cost_usdc REAL NOT NULL,
            realized_pnl_usdc REAL NOT NULL DEFAULT 0,
            opened_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(user_id, token_mint)
        )
    """,
    "positions_tracker": """
        CREATE TABLE positions (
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
    """,
    "alerts_extended": """
        CREATE TABLE alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            alert_type TEXT NOT NULL,
            target TEXT NOT NULL,
            threshold REAL,
            note TEXT,
            is_active INTEGER NOT NULL DEFAULT 1,
            triggered_at TEXT,
            created_at TEXT NOT NULL
        )
    """,
    "alerts_service": """
        CREATE TABLE alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            alert_type TEXT,
            target TEXT,
            threshold REAL,
            is_active INTEGER DEFAULT 1
        )
    """,
    "notifications": """
        CREATE TABLE notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            category TEXT NOT NULL,
            title TEXT NOT NULL,
            body TEXT,
            tx_signature TEXT,
            sent_at TEXT NOT NULL,
            read_at TEXT
        )
    """,
    "trade_history": """
        CREATE TABLE trade_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            trade_id TEXT NOT NULL,
            side TEXT NOT NULL,
            token_mint TEXT NOT NULL,
            token_symbol TEXT,
            amount_raw TEXT NOT NULL,
            amount_ui REAL NOT NULL,
            price_usd REAL NOT NULL,
            total_usdc REAL NOT NULL,
            fee_usdc REAL NOT NULL,
            slippage_bps INTEGER NOT NULL,
            tx_signature TEXT NOT NULL,
            status TEXT NOT NULL,
            error_msg TEXT,
            created_at TEXT NOT NULL
        )
    """,
    "user_security": """
        CREATE TABLE user_security (
            telegram_id INTEGER PRIMARY KEY,
            pin_hash TEXT,
            pin_enabled INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL
        )
    """,
    "user_wallets": """
        CREATE TABLE user_wallets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            telegram_id INTEGER NOT NULL,
            wallet_name TEXT DEFAULT 'Wallet',
            encrypted_key TEXT NOT NULL,
            is_active INTEGER DEFAULT 0
        )
    """,
    "user_settings_base": """
        CREATE TABLE user_settings (
            telegram_id INTEGER PRIMARY KEY,
            slippage_bps INTEGER NOT NULL DEFAULT 100,
            sl_slippage_bps INTEGER NOT NULL DEFAULT 2000,
            priority_fee_lamports INTEGER NOT NULL DEFAULT 5000,
            auto_slippage INTEGER NOT NULL DEFAULT 0,
            daily_summary INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL
        )
    """,
    "user_settings_current": """
        CREATE TABLE user_settings (
            telegram_id INTEGER PRIMARY KEY,
            slippage_bps INTEGER NOT NULL DEFAULT 100,
            sl_slippage_bps INTEGER NOT NULL DEFAULT 2000,
            priority_fee_lamports INTEGER NOT NULL DEFAULT 5000,
            auto_slippage INTEGER NOT NULL DEFAULT 0,
            daily_summary INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL,
            pnl_card INTEGER NOT NULL DEFAULT 1,
            chart_preview INTEGER NOT NULL DEFAULT 0,
            token_preview INTEGER NOT NULL DEFAULT 0,
            liquidity_protection INTEGER NOT NULL DEFAULT 1,
            buy_amt_1 REAL NOT NULL DEFAULT 5.0,
            buy_amt_2 REAL NOT NULL DEFAULT 10.0,
            buy_amt_3 REAL NOT NULL DEFAULT 25.0,
            buy_amt_4 REAL NOT NULL DEFAULT 50.0,
            sell_pct_1 INTEGER NOT NULL DEFAULT 25,
            sell_pct_2 INTEGER NOT NULL DEFAULT 50,
            sell_pct_3 INTEGER NOT NULL DEFAULT 75,
            sell_pct_4 INTEGER NOT NULL DEFAULT 100
        )
    """,
    "limit_orders_legacy": """
        CREATE TABLE limit_orders (
            id INTEGER PRIMARY KEY,
            user_id INTEGER,
            side TEXT,
            token_mint TEXT,
            token_symbol TEXT,
            amount_usdc REAL,
            amount_tokens INTEGER,
            limit_price_usd REAL,
            status TEXT,
            tx_signature TEXT,
            error_msg TEXT,
            expires_at TEXT,
            created_at TEXT
        )
    """,
    "limit_orders_pre_request_id": """
        CREATE TABLE limit_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            side TEXT,
            token_mint TEXT,
            token_symbol TEXT,
            amount_usdc REAL,
            amount_tokens INTEGER,
            limit_price_usd REAL,
            entry_mcap REAL,
            tp_data TEXT DEFAULT '[]',
            sl_price TEXT DEFAULT 'Not Set',
            sl_token_pct TEXT DEFAULT '00%',
            status TEXT DEFAULT 'active',
            tx_signature TEXT,
            error_msg TEXT,
            expires_at TEXT,
            created_at TEXT NOT NULL
        )
    """,
    "limit_orders_current": """
        CREATE TABLE limit_orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            side TEXT,
            token_mint TEXT,
            token_symbol TEXT,
            amount_usdc REAL,
            amount_tokens INTEGER,
            limit_price_usd REAL,
            entry_mcap REAL,
            tp_data TEXT DEFAULT '[]',
            sl_price TEXT DEFAULT 'Not Set',
            sl_token_pct TEXT DEFAULT '00%',
            status TEXT DEFAULT 'active',
            tx_signature TEXT,
            error_msg TEXT,
            expires_at TEXT,
            created_at TEXT NOT NULL,
            request_id TEXT,
            wallet_address TEXT,
            token_decimals INTEGER
        )
    """,
    "tracked_whales": """
        CREATE TABLE tracked_whales (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            wallet_address TEXT,
            label TEXT DEFAULT 'Whale'
        )
    """,
}

# Legacy installations may have acquired request_id before its unique index.
SCHEMAS["limit_orders_legacy_duplicate_request_id"] = SCHEMAS["limit_orders_current"]

BASELINE_VARIANTS = {
    "trades": "trades",
    "referral_earnings": "referral_earnings",
    "positions": "positions_extended",
    "alerts": "alerts_extended",
    "notifications": "notifications",
    "trade_history": "trade_history",
    "user_security": "user_security",
    "user_wallets": "user_wallets",
    "user_settings": "user_settings_current",
    "limit_orders": "limit_orders_current",
    "tracked_whales": "tracked_whales",
}

SAMPLE_ROWS = {
    "trades": {
        "id": 11, "user_id": 101, "trade_id": "synthetic-trade-11",
        "amount_usd": 12.5, "fee_usdc": 0.025, "is_first_trade": 0,
        "created_at": "2027-01-01T00:00:00+00:00",
    },
    "referral_earnings": {
        "id": 12, "referrer_id": 101, "referee_id": 102,
        "trade_id": "synthetic-trade-12", "reward_usdc": 0.01,
        "status": "pending", "created_at": "2027-01-01T00:00:00+00:00",
    },
    "positions": {
        "id": 13, "user_id": 101, "token_mint": "synthetic-mint-position",
        "token_symbol": "SYN", "amount_raw": "123456789",
        "amount_ui": 12.3456789, "avg_buy_price_usd": 1.25,
        "total_cost_usdc": 15.43, "realized_pnl_usdc": 0.0,
        "opened_at": "2027-01-01T00:00:00+00:00",
        "updated_at": "2027-01-01T00:00:00+00:00",
    },
    "alerts": {
        "id": 14, "user_id": 101, "alert_type": "price_above",
        "target": "synthetic-mint-alert", "threshold": 2.5,
        "note": "synthetic alert", "is_active": 1,
        "triggered_at": None, "created_at": "2027-01-01T00:00:00+00:00",
    },
    "notifications": {
        "id": 15, "user_id": 101, "category": "info",
        "title": "Synthetic notification", "body": None,
        "tx_signature": None, "sent_at": "2027-01-01T00:00:00+00:00",
        "read_at": None,
    },
    "trade_history": {
        "id": 16, "user_id": 101, "trade_id": "synthetic-history-16",
        "side": "buy", "token_mint": "synthetic-mint-history",
        "token_symbol": None, "amount_raw": "99", "amount_ui": 0.99,
        "price_usd": 1.0, "total_usdc": 0.99, "fee_usdc": 0.0,
        "slippage_bps": 100, "tx_signature": "synthetic-signature",
        "status": "success", "error_msg": None,
        "created_at": "2027-01-01T00:00:00+00:00",
    },
    "user_security": {
        "telegram_id": 101, "pin_hash": "synthetic-pin-hash",
        "pin_enabled": 1, "updated_at": "2027-01-01T00:00:00+00:00",
    },
    "user_wallets": {
        "id": 17, "telegram_id": 101, "wallet_name": "Synthetic wallet",
        "encrypted_key": SYNTHETIC_CIPHERTEXT, "is_active": 1,
    },
    "user_settings": {
        "telegram_id": 101, "slippage_bps": 100, "sl_slippage_bps": 2000,
        "priority_fee_lamports": 5000, "auto_slippage": 0,
        "daily_summary": 1, "updated_at": "2027-01-01T00:00:00+00:00",
        "pnl_card": 1, "chart_preview": 0, "token_preview": 0,
        "liquidity_protection": 1, "buy_amt_1": 5.0, "buy_amt_2": 10.0,
        "buy_amt_3": 25.0, "buy_amt_4": 50.0, "sell_pct_1": 25,
        "sell_pct_2": 50, "sell_pct_3": 75, "sell_pct_4": 100,
    },
    "limit_orders": {
        "id": 18, "user_id": 101, "side": "sell",
        "token_mint": "synthetic-mint-order", "token_symbol": "SYN",
        "amount_usdc": 0.0, "amount_tokens": 12345,
        "limit_price_usd": None, "entry_mcap": 25000.0,
        "tp_data": '[{"pct":"+20%","token":"50%"}]',
        "sl_price": "-10%", "sl_token_pct": "100%",
        "status": "needs_review", "tx_signature": None,
        "error_msg": "synthetic review state", "expires_at": None,
        "created_at": "2027-01-01T00:00:00+00:00",
        "request_id": "synthetic-request-18",
        "wallet_address": "synthetic-wallet-address", "token_decimals": 6,
    },
    "tracked_whales": {
        "id": 19, "user_id": 101, "wallet_address": "synthetic-whale-address",
        "label": "Synthetic whale",
    },
}


def _variant_for(table, variants):
    return variants.get(table, BASELINE_VARIANTS[table])


def _insert_sample(connection, table, row, null_columns):
    columns = {
        item[1]
        for item in connection.execute(f"PRAGMA table_info({table})")
    }
    values = {name: value for name, value in row.items() if name in columns}
    for name in null_columns.get(table, ()):
        if name in columns:
            values[name] = None
    names = ", ".join(values)
    placeholders = ", ".join("?" for _ in values)
    connection.execute(
        f"INSERT INTO {table} ({names}) VALUES ({placeholders})",
        tuple(values.values()),
    )


def create_synthetic_sqlite(path, *, variants=None, null_columns=None, seed_rows=True):
    """Create a synthetic SQLite source database at the caller's temp path."""
    variants = variants or {}
    null_columns = null_columns or {}
    path = Path(path)
    with closing(sqlite3.connect(path)) as connection, connection:
        for table in sorted(APPLICATION_TABLES):
            variant = _variant_for(table, variants)
            ddl = SCHEMAS[variant]
            connection.execute(ddl)
            if seed_rows:
                _insert_sample(
                    connection, table, SAMPLE_ROWS[table], null_columns
                )

        if _variant_for("limit_orders", variants) == "limit_orders_current":
            connection.executescript("""
                CREATE UNIQUE INDEX limit_orders_request_id
                    ON limit_orders(request_id);
                CREATE TRIGGER limit_orders_require_request_id
                BEFORE INSERT ON limit_orders
                WHEN NEW.request_id IS NULL OR trim(NEW.request_id) = ''
                BEGIN
                    SELECT RAISE(ABORT, 'request_id is required');
                END;
                CREATE TRIGGER limit_orders_keep_request_id
                BEFORE UPDATE OF request_id ON limit_orders
                WHEN OLD.request_id IS NOT NULL
                    AND (NEW.request_id IS NULL OR trim(NEW.request_id) = '')
                BEGIN
                    SELECT RAISE(ABORT, 'request_id is required');
                END;
            """)
    return path


def add_duplicate_legacy_request_ids(connection):
    connection.execute(
        """INSERT INTO limit_orders
           (id, user_id, side, token_mint, amount_tokens, status, created_at, request_id)
           VALUES (19, 202, 'sell', 'synthetic-duplicate-mint', 678, 'cancelled',
                   '2027-01-02', ?)""",
        (SAMPLE_ROWS["limit_orders"]["request_id"],),
    )


def add_synthetic_order_states(connection):
    for order_id, state in enumerate(ORDER_STATES, start=30):
        connection.execute(
            """INSERT INTO limit_orders
               (id, user_id, side, token_mint, amount_tokens, status,
                tx_signature, tp_data, sl_price, sl_token_pct, created_at,
                request_id, wallet_address, token_decimals)
               VALUES (?, 101, 'sell', 'synthetic-mint-order', 12345, ?,
                       ?, '[]', '-10%', '100%', '2027-01-01', ?, ?, 6)""",
            (
                order_id, state,
                "synthetic-submitted-signature" if state == "submitted" else None,
                f"synthetic-state-{order_id}", "synthetic-wallet-address",
            ),
        )


def add_synthetic_active_wallet(connection):
    connection.execute(
        """INSERT INTO user_wallets
           (id, telegram_id, wallet_name, encrypted_key, is_active)
           VALUES (20, 101, 'Synthetic wallet 2', ?, 1)""",
        ("synthetic-ciphertext-2",),
    )


def table_names(connection):
    return {
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite_%'"
        )
    }


def column_info(connection, table):
    return {
        row[1]: {
            "type": row[2],
            "not_null": bool(row[3]),
            "default": row[4],
            "primary_key": bool(row[5]),
        }
        for row in connection.execute(f"PRAGMA table_info({table})")
    }
