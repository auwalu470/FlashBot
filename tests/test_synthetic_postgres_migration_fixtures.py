import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from postgres_migration_fixtures import (
    APPLICATION_TABLES,
    ORDER_STATES,
    SAMPLE_ROWS,
    SYNTHETIC_CIPHERTEXT,
    add_duplicate_legacy_request_ids,
    add_synthetic_active_wallet,
    add_synthetic_order_states,
    column_info,
    create_synthetic_sqlite,
    table_names,
)
from test_postgres_migration_integration import _is_safe_synthetic_dsn


class PostgreSQLTargetGuardTests(unittest.TestCase):
    def test_only_explicit_numeric_loopback_synthetic_targets_are_accepted(self):
        self.assertTrue(_is_safe_synthetic_dsn(
            "postgresql://test@127.0.0.1:5432/flashbot_synthetic_test_example"
        ))
        for dsn in (
            None,
            "postgresql://test@localhost/flashbot_synthetic_test",
            "postgresql://test@192.0.2.1/flashbot_synthetic_test",
            "postgresql://test@127.0.0.1/production",
            "postgresql://test@127.0.0.1/flashbot_synthetic_test?host=192.0.2.1",
            "postgresql://test@127.0.0.1/flashbot_synthetic_test?database=production",
            "postgresql://test@127.0.0.1/flashbot_synthetic_test#fragment",
            "postgresql://test@127.0.0.1/flashbot_synthetic_test%2Fproduction",
        ):
            with self.subTest(dsn=dsn):
                self.assertFalse(_is_safe_synthetic_dsn(dsn))


class SyntheticSQLiteFixtureTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.database_path = Path(self.tempdir.name) / "synthetic-source.sqlite"

    def open_database(self):
        return sqlite3.connect(self.database_path)

    def test_baseline_fixture_contains_all_eleven_tables_and_rows(self):
        create_synthetic_sqlite(self.database_path)

        with closing(self.open_database()) as connection, connection:
            self.assertEqual(table_names(connection), APPLICATION_TABLES)
            for table in APPLICATION_TABLES:
                with self.subTest(table=table):
                    self.assertEqual(
                        connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0],
                        1,
                    )

    def test_legacy_positions_and_alerts_variants_preserve_nullable_values(self):
        create_synthetic_sqlite(
            self.database_path,
            variants={
                "positions": "positions_tracker",
                "alerts": "alerts_service",
            },
            null_columns={
                "positions": ("realized_pnl_usdc",),
                "alerts": ("user_id", "alert_type", "target", "threshold"),
            },
        )

        with closing(self.open_database()) as connection, connection:
            position = connection.execute(
                "SELECT realized_pnl_usdc FROM positions"
            ).fetchone()
            alert = connection.execute(
                "SELECT user_id, alert_type, target, threshold FROM alerts"
            ).fetchone()
            self.assertEqual(position, (None,))
            self.assertEqual(alert, (None, None, None, None))
            self.assertTrue(column_info(connection, "positions")["token_symbol"]["not_null"])
            self.assertFalse(column_info(connection, "positions")["realized_pnl_usdc"]["not_null"])

    def test_legacy_user_settings_schemas_are_distinct(self):
        for variant, expected in (
            ("user_settings_base", {"slippage_bps", "updated_at"}),
            ("user_settings_current", {"sell_pct_4", "buy_amt_4"}),
        ):
            with self.subTest(variant=variant):
                self.database_path.unlink(missing_ok=True)
                create_synthetic_sqlite(
                    self.database_path,
                    variants={"user_settings": variant},
                )
                with closing(self.open_database()) as connection, connection:
                    self.assertTrue(expected.issubset(column_info(connection, "user_settings")))

    def test_limit_order_legacy_shapes_and_current_constraints(self):
        for variant, has_request_id in (
            ("limit_orders_legacy", False),
            ("limit_orders_pre_request_id", False),
            ("limit_orders_current", True),
        ):
            with self.subTest(variant=variant):
                self.database_path.unlink(missing_ok=True)
                create_synthetic_sqlite(
                    self.database_path,
                    variants={"limit_orders": variant},
                )
                with closing(self.open_database()) as connection, connection:
                    columns = column_info(connection, "limit_orders")
                    self.assertEqual("request_id" in columns, has_request_id)
                    row = connection.execute(
                        "SELECT id, amount_tokens, status FROM limit_orders"
                    ).fetchone()
                    self.assertEqual(row, (18, 12345, "needs_review"))
                    if variant != "limit_orders_legacy":
                        self.assertEqual(
                            connection.execute(
                                "SELECT tp_data, sl_price, sl_token_pct FROM limit_orders"
                            ).fetchone(),
                            (
                                SAMPLE_ROWS["limit_orders"]["tp_data"],
                                SAMPLE_ROWS["limit_orders"]["sl_price"],
                                SAMPLE_ROWS["limit_orders"]["sl_token_pct"],
                            ),
                        )
                    if has_request_id:
                        self.assertEqual(
                            connection.execute(
                                "SELECT request_id FROM limit_orders"
                            ).fetchone()[0],
                            SAMPLE_ROWS["limit_orders"]["request_id"],
                        )

    def test_current_limit_order_request_id_contract_matches_sqlite_guards(self):
        create_synthetic_sqlite(
            self.database_path,
            variants={"limit_orders": "limit_orders_current"},
            null_columns={"limit_orders": ("request_id",)},
        )
        with closing(self.open_database()) as connection, connection:
            # Existing NULL request IDs are tolerated on unrelated updates.
            connection.execute(
                "UPDATE limit_orders SET status = 'needs_review' WHERE id = 18"
            )
            self.assertEqual(
                connection.execute(
                    "SELECT request_id, status FROM limit_orders WHERE id = 18"
                ).fetchone(),
                (None, "needs_review"),
            )

            for request_id in (None, "", "   "):
                with self.subTest(request_id=request_id):
                    with self.assertRaises(sqlite3.IntegrityError):
                        connection.execute(
                            """INSERT INTO limit_orders
                               (id, request_id, created_at)
                               VALUES (?, ?, ?)""",
                            (20, request_id, "2027-01-01T00:00:00+00:00"),
                        )

            connection.execute(
                "UPDATE limit_orders SET request_id = 'synthetic-request-18' WHERE id = 18"
            )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "UPDATE limit_orders SET request_id = '  ' WHERE id = 18"
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    """INSERT INTO limit_orders (id, request_id, created_at)
                       VALUES (21, 'synthetic-request-18', '2027-01-01')"""
                )

    def test_synthetic_wallet_ciphertext_is_preserved_verbatim(self):
        create_synthetic_sqlite(self.database_path)
        with closing(self.open_database()) as connection, connection:
            value = connection.execute(
                "SELECT encrypted_key FROM user_wallets WHERE telegram_id = 101"
            ).fetchone()[0]
            self.assertEqual(value, SYNTHETIC_CIPHERTEXT)

    def test_multiple_active_wallets_remain_distinct(self):
        create_synthetic_sqlite(self.database_path)
        with closing(self.open_database()) as connection, connection:
            add_synthetic_active_wallet(connection)
            self.assertEqual(
                connection.execute(
                    """SELECT id, encrypted_key, is_active FROM user_wallets
                       WHERE telegram_id = 101 ORDER BY id"""
                ).fetchall(),
                [(17, SYNTHETIC_CIPHERTEXT, 1), (20, "synthetic-ciphertext-2", 1)],
            )

    def test_duplicate_primary_and_trade_keys_are_rejected(self):
        create_synthetic_sqlite(self.database_path)
        with closing(self.open_database()) as connection, connection:
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT INTO user_wallets (id, telegram_id, encrypted_key) VALUES (17, 202, ?)",
                    (SYNTHETIC_CIPHERTEXT,),
                )
            with self.assertRaises(sqlite3.IntegrityError):
                connection.execute(
                    """INSERT INTO trades
                       (user_id, trade_id, amount_usd, fee_usdc, is_first_trade, created_at)
                       VALUES (202, 'synthetic-trade-11', 1, 0, 0, '2027-01-01')"""
                )
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM trades").fetchone()[0], 1)

    def test_malformed_legacy_values_remain_available_for_migration_review(self):
        create_synthetic_sqlite(self.database_path)
        with closing(self.open_database()) as connection, connection:
            connection.execute(
                """UPDATE limit_orders SET amount_tokens = ?, tp_data = ?,
                   token_decimals = ?, status = ? WHERE id = 18""",
                ("not-an-integer", "{malformed-json", "not-decimals", "unexpected-state"),
            )
            self.assertEqual(
                connection.execute(
                    """SELECT amount_tokens, tp_data, token_decimals, status
                       FROM limit_orders WHERE id = 18"""
                ).fetchone(),
                ("not-an-integer", "{malformed-json", "not-decimals", "unexpected-state"),
            )

    def test_order_states_and_submitted_signature_remain_distinct(self):
        create_synthetic_sqlite(self.database_path)
        with closing(self.open_database()) as connection, connection:
            add_synthetic_order_states(connection)
            self.assertEqual(
                connection.execute(
                    """SELECT status, tx_signature FROM limit_orders
                       WHERE id BETWEEN 30 AND 35 ORDER BY id"""
                ).fetchall(),
                [
                    (state, "synthetic-submitted-signature" if state == "submitted" else None)
                    for state in ORDER_STATES
                ],
            )

    def test_cancelled_order_retains_stored_fields(self):
        create_synthetic_sqlite(self.database_path)
        with closing(self.open_database()) as connection, connection:
            add_synthetic_order_states(connection)
            self.assertEqual(
                connection.execute(
                    """SELECT id, user_id, side, token_mint, amount_tokens, status,
                              tx_signature, tp_data, sl_price, sl_token_pct, created_at,
                              request_id, wallet_address, token_decimals
                       FROM limit_orders WHERE id = 35"""
                ).fetchone(),
                (35, 101, "sell", "synthetic-mint-order", 12345, "cancelled",
                 None, "[]", "-10%", "100%", "2027-01-01",
                 "synthetic-state-35", "synthetic-wallet-address", 6),
            )

    def test_legacy_fixture_retains_duplicate_non_null_request_ids(self):
        create_synthetic_sqlite(
            self.database_path,
            variants={"limit_orders": "limit_orders_legacy_duplicate_request_id"},
        )
        with closing(self.open_database()) as connection, connection:
            add_duplicate_legacy_request_ids(connection)
            rows = connection.execute(
                """SELECT id, user_id, token_mint, amount_tokens, status, request_id
                   FROM limit_orders ORDER BY id"""
            ).fetchall()
            self.assertEqual(
                rows,
                [(18, 101, "synthetic-mint-order", 12345, "needs_review",
                  "synthetic-request-18"),
                 (19, 202, "synthetic-duplicate-mint", 678, "cancelled",
                  "synthetic-request-18")],
            )

    def test_autoincrement_high_water_mark_survives_deleting_highest_row(self):
        create_synthetic_sqlite(self.database_path)
        with closing(self.open_database()) as connection, connection:
            connection.execute("DELETE FROM user_wallets WHERE id = 17")
            cursor = connection.execute(
                """INSERT INTO user_wallets (telegram_id, encrypted_key)
                   VALUES (?, ?)""",
                (202, SYNTHETIC_CIPHERTEXT),
            )
            self.assertGreater(cursor.lastrowid, 17)

    def test_sqlite_transaction_rollback_leaves_seed_records_unchanged(self):
        create_synthetic_sqlite(self.database_path)
        with closing(self.open_database()) as connection, connection:
            connection.execute("BEGIN")
            connection.execute(
                "UPDATE limit_orders SET status = 'executing' WHERE id = 18"
            )
            connection.execute(
                """INSERT INTO trade_history
                   (user_id, trade_id, side, token_mint, amount_raw, amount_ui,
                    price_usd, total_usdc, fee_usdc, slippage_bps, tx_signature,
                    status, created_at)
                   VALUES (101, 'synthetic-rolled-back', 'sell', 'synthetic-mint',
                           '1', 0.000001, 1, 0.000001, 0, 100,
                           'synthetic-signature', 'success', '2027-01-01')"""
            )
            connection.rollback()
            self.assertEqual(
                connection.execute(
                    "SELECT status FROM limit_orders WHERE id = 18"
                ).fetchone()[0],
                "needs_review",
            )
            self.assertEqual(
                connection.execute(
                    "SELECT COUNT(*) FROM trade_history WHERE trade_id = 'synthetic-rolled-back'"
                ).fetchone()[0],
                0,
            )
