"""Opt-in integration tests for a future PostgreSQL migration runner.

These tests never consult DATABASE_URL. They require a loopback-only,
synthetic-test database and the migration runner/driver to be implemented.
Runner methods and exception types below are proposed contracts.
"""

import importlib.util
import os
import re
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from urllib.parse import unquote, urlparse
from uuid import uuid4

from postgres_migration_fixtures import (
    APPLICATION_TABLES,
    ORDER_STATES,
    SYNTHETIC_CIPHERTEXT,
    add_duplicate_legacy_request_ids,
    add_synthetic_active_wallet,
    add_synthetic_order_states,
    create_synthetic_sqlite,
)


_PG_DSN = os.environ.get("FLASHBOT_SYNTHETIC_PG_DSN")


def _is_safe_synthetic_dsn(dsn):
    if not dsn:
        return False
    try:
        parsed = urlparse(dsn)
        database = unquote(parsed.path.lstrip("/"))
        parsed.port
        return (
            parsed.scheme in {"postgres", "postgresql"}
            and parsed.hostname in {"127.0.0.1", "::1"}
            and re.fullmatch(r"flashbot_synthetic_test(?:_[a-z0-9_]+)?", database)
            is not None
            and parsed.path == "/" + database
            and not parsed.query
            and not parsed.fragment
        )
    except (TypeError, ValueError):
        return False


_HAS_DRIVER = importlib.util.find_spec("asyncpg") is not None
_HAS_MIGRATION_RUNNER = importlib.util.find_spec("db_migrations") is not None
_PG_TESTS_ENABLED = (
    _is_safe_synthetic_dsn(_PG_DSN) and _HAS_DRIVER and _HAS_MIGRATION_RUNNER
)


@unittest.skipUnless(
    _PG_TESTS_ENABLED,
    "requires asyncpg, db_migrations, and numeric loopback FLASHBOT_SYNTHETIC_PG_DSN "
    "for a database named flashbot_synthetic_test*",
)
class PostgreSQLMigrationIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import asyncpg
        import db_migrations

        self.migration_runner = db_migrations
        self.schema = f"synthetic_migration_{uuid4().hex}"
        admin = await asyncpg.connect(_PG_DSN)
        try:
            await admin.execute(f'CREATE SCHEMA "{self.schema}"')
            self.addAsyncCleanup(self.cleanup_schema)
        finally:
            await admin.close()

        self.pool = await asyncpg.create_pool(
            _PG_DSN,
            min_size=1,
            max_size=2,
            server_settings={"search_path": self.schema},
        )
        self.addAsyncCleanup(self.pool.close)
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)

    async def cleanup_schema(self):
        import asyncpg

        admin = await asyncpg.connect(_PG_DSN)
        try:
            await admin.execute(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE')
        finally:
            await admin.close()

    def source_path(self):
        return Path(self.tempdir.name) / f"source-{uuid4().hex}.sqlite"

    async def migrate(self, *, variants=None, null_columns=None):
        source = create_synthetic_sqlite(
            self.source_path(),
            variants=variants,
            null_columns=null_columns,
        )
        await self.migration_runner.migrate_sqlite_to_postgres(
            self.pool, str(source)
        )

    async def test_migration_preserves_all_table_rows_and_wallet_ciphertext(self):
        source = create_synthetic_sqlite(self.source_path())
        with closing(sqlite3.connect(source)) as source_connection, source_connection:
            add_synthetic_active_wallet(source_connection)
        await self.migration_runner.migrate_sqlite_to_postgres(self.pool, str(source))
        async with self.pool.acquire() as connection:
            actual_tables = await connection.fetch(
                """SELECT table_name FROM information_schema.tables
                   WHERE table_schema = $1 AND table_type = 'BASE TABLE'""",
                self.schema,
            )
            table_names = {row["table_name"] for row in actual_tables}
            self.assertTrue(APPLICATION_TABLES.issubset(table_names))
            self.assertFalse(table_names - APPLICATION_TABLES - {"schema_migrations"})
            for table in APPLICATION_TABLES:
                with self.subTest(table=table):
                    self.assertEqual(
                        await connection.fetchval(f"SELECT COUNT(*) FROM {table}"),
                        2 if table == "user_wallets" else 1,
                    )
            self.assertEqual(
                [
                    tuple(row) for row in await connection.fetch(
                        """SELECT id, encrypted_key, is_active FROM user_wallets
                           WHERE telegram_id = 101 ORDER BY id"""
                    )
                ],
                [(17, SYNTHETIC_CIPHERTEXT, 1), (20, "synthetic-ciphertext-2", 1)],
            )

    async def test_legacy_nulls_and_uncertain_order_state_are_preserved(self):
        await self.migrate(
            variants={
                "positions": "positions_tracker",
                "alerts": "alerts_service",
                "limit_orders": "limit_orders_legacy",
            },
            null_columns={
                "positions": ("realized_pnl_usdc",),
                "alerts": ("user_id", "alert_type", "target", "threshold"),
            },
        )
        async with self.pool.acquire() as connection:
            self.assertIsNone(
                await connection.fetchval(
                    "SELECT realized_pnl_usdc FROM positions WHERE id = 13"
                )
            )
            alert = await connection.fetchrow(
                "SELECT user_id, alert_type, target, threshold FROM alerts WHERE id = 14"
            )
            self.assertEqual(tuple(alert), (None, None, None, None))
            order = await connection.fetchrow(
                "SELECT amount_tokens, status FROM limit_orders WHERE id = 18"
            )
            self.assertEqual(tuple(order), (12345, "needs_review"))
            self.assertEqual(await connection.fetchval("SELECT COUNT(*) FROM trade_history"), 1)

    async def test_order_migration_does_not_execute_an_active_order(self):
        source = create_synthetic_sqlite(self.source_path())
        with closing(sqlite3.connect(source)) as connection, connection:
            connection.execute(
                "UPDATE limit_orders SET status = 'active' WHERE id = 18"
            )
            add_synthetic_order_states(connection)
            cancelled = connection.execute(
                """SELECT id, user_id, side, token_mint, token_symbol, amount_usdc,
                          amount_tokens, limit_price_usd, entry_mcap, tp_data, sl_price,
                          sl_token_pct, status, tx_signature, error_msg, expires_at,
                          created_at, request_id, wallet_address, token_decimals
                   FROM limit_orders WHERE id = 35"""
            ).fetchone()
        await self.migration_runner.migrate_sqlite_to_postgres(
            self.pool, str(source)
        )
        async with self.pool.acquire() as connection:
            order = await connection.fetchrow(
                """SELECT status, tp_data, sl_price, sl_token_pct
                   FROM limit_orders WHERE id = 18"""
            )
            self.assertEqual(
                tuple(order),
                (
                    "active",
                    '[{"pct":"+20%","token":"50%"}]',
                    "-10%",
                    "100%",
                ),
            )
            self.assertEqual(
                await connection.fetchval("SELECT COUNT(*) FROM trade_history"),
                1,
            )
            self.assertEqual(
                [
                    tuple(row) for row in await connection.fetch(
                        """SELECT status, tx_signature FROM limit_orders
                           WHERE id BETWEEN 30 AND 35 ORDER BY id"""
                    )
                ],
                [
                    (state, "synthetic-submitted-signature" if state == "submitted" else None)
                    for state in ORDER_STATES
                ],
            )
            self.assertEqual(
                tuple(await connection.fetchrow(
                    """SELECT id, user_id, side, token_mint, token_symbol, amount_usdc,
                              amount_tokens, limit_price_usd, entry_mcap, tp_data, sl_price,
                              sl_token_pct, status, tx_signature, error_msg, expires_at,
                              created_at, request_id, wallet_address, token_decimals
                       FROM limit_orders WHERE id = 35"""
                )),
                cancelled,
            )

    async def test_duplicate_legacy_request_ids_abort_preflight_without_data_loss(self):
        # Proposed runner contract: duplicate IDs raise DuplicateRequestIdError.
        source = create_synthetic_sqlite(
            self.source_path(),
            variants={"limit_orders": "limit_orders_legacy_duplicate_request_id"},
        )
        with closing(sqlite3.connect(source)) as connection, connection:
            add_duplicate_legacy_request_ids(connection)
            before = connection.execute(
                "SELECT * FROM limit_orders ORDER BY id"
            ).fetchall()
        self.assertEqual(len(before), 2)
        with self.assertRaises(self.migration_runner.DuplicateRequestIdError):
            await self.migration_runner.migrate_sqlite_to_postgres(self.pool, str(source))
        with closing(sqlite3.connect(source)) as connection:
            self.assertEqual(
                connection.execute("SELECT * FROM limit_orders ORDER BY id").fetchall(),
                before,
            )
        async with self.pool.acquire() as connection:
            for table in APPLICATION_TABLES:
                exists = await connection.fetchval(
                    "SELECT to_regclass($1)", f"{self.schema}.{table}"
                )
                if exists:
                    self.assertEqual(
                        await connection.fetchval(f"SELECT COUNT(*) FROM {table}"), 0
                    )

    async def test_request_id_uniqueness_and_legacy_null_update_safeguards(self):
        import asyncpg

        await self.migrate(
            variants={"limit_orders": "limit_orders_current"},
            null_columns={"limit_orders": ("request_id",)},
        )
        async with self.pool.acquire() as connection:
            await connection.execute(
                "UPDATE limit_orders SET status = 'needs_review' WHERE id = 18"
            )
            self.assertIsNone(
                await connection.fetchval(
                    "SELECT request_id FROM limit_orders WHERE id = 18"
                )
            )
            await connection.execute(
                """UPDATE limit_orders SET request_id = 'synthetic-request-18'
                   WHERE id = 18"""
            )
            with self.assertRaises(asyncpg.PostgresError):
                await connection.execute(
                    "UPDATE limit_orders SET request_id = '   ' WHERE id = 18"
                )
            with self.assertRaises(asyncpg.UniqueViolationError):
                await connection.execute(
                    """INSERT INTO limit_orders (
                           user_id, side, token_mint, token_symbol, amount_usdc,
                           amount_tokens, limit_price_usd, entry_mcap, tp_data,
                           sl_price, sl_token_pct, status, tx_signature, error_msg,
                           expires_at, created_at, request_id, wallet_address,
                           token_decimals
                       )
                       SELECT user_id, side, token_mint, token_symbol, amount_usdc,
                              amount_tokens, limit_price_usd, entry_mcap, tp_data,
                              sl_price, sl_token_pct, status, tx_signature, error_msg,
                              expires_at, created_at, request_id, wallet_address,
                              token_decimals
                       FROM limit_orders WHERE id = 18"""
                )

    async def test_identity_sequence_advances_past_migrated_ids(self):
        await self.migrate()
        async with self.pool.acquire() as connection:
            await connection.execute("DELETE FROM user_wallets WHERE id = 17")
            new_id = await connection.fetchval(
                """INSERT INTO user_wallets (telegram_id, encrypted_key)
                   VALUES (202, $1) RETURNING id""",
                SYNTHETIC_CIPHERTEXT,
            )
            self.assertGreater(new_id, 17)

    async def test_failed_migration_rolls_back_and_can_be_retried(self):
        source = create_synthetic_sqlite(self.source_path())
        # Proposed runner contract: injected failures have a dedicated exception.
        with self.assertRaises(self.migration_runner.InjectedMigrationFailure):
            await self.migration_runner.migrate_sqlite_to_postgres(
                self.pool, str(source), fail_after_table="positions"
            )
        async with self.pool.acquire() as connection:
            table_exists = await connection.fetchval(
                "SELECT to_regclass($1)", f"{self.schema}.positions"
            )
            if table_exists:
                self.assertEqual(
                    await connection.fetchval("SELECT COUNT(*) FROM positions"),
                    0,
                )

        await self.migration_runner.migrate_sqlite_to_postgres(
            self.pool, str(source)
        )
        async with self.pool.acquire() as connection:
            self.assertEqual(
                await connection.fetchval("SELECT COUNT(*) FROM positions"),
                1,
            )
