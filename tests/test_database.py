import hashlib
import importlib.util
import os
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

if importlib.util.find_spec("dotenv") is None:
    dotenv_stub = types.ModuleType("dotenv")
    dotenv_stub.load_dotenv = lambda: None
    sys.modules["dotenv"] = dotenv_stub


def _reject_import_time_sqlite_connection(database_path, *args, **kwargs):
    raise AssertionError("SQLite connections are forbidden while test modules are imported")


_import_sqlite_guard = patch.object(
    sqlite3, "connect", side_effect=_reject_import_time_sqlite_connection
)
_import_sqlite_guard.start()
try:
    import config
    import aiosqlite

    _import_aiosqlite_guard = patch.object(
        aiosqlite, "connect", side_effect=_reject_import_time_sqlite_connection
    )
    _import_aiosqlite_guard.start()
    try:
        import database
        from postgres_migration_fixtures import APPLICATION_TABLES
        from postgres_migration_fixtures import create_synthetic_sqlite
    finally:
        _import_aiosqlite_guard.stop()
finally:
    _import_sqlite_guard.stop()


class FakeTransaction:
    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return False


class FakeConnection:
    def __init__(self):
        self.migrations = {}
        self.executed_migrations = []
        self.locked = False

    async def execute(self, query, *args):
        normalized = " ".join(query.split())
        if "pg_advisory_lock" in normalized:
            self.locked = True
        elif "pg_advisory_unlock" in normalized:
            self.locked = False
        elif normalized.startswith("INSERT INTO schema_migrations"):
            version, name, checksum = args
            self.migrations[version] = {
                "version": version,
                "name": name,
                "checksum": checksum,
            }
        elif normalized.startswith("CREATE TABLE") and "schema_migrations" in normalized:
            return "CREATE TABLE"
        elif normalized.startswith("CREATE TABLE"):
            self.executed_migrations.append(query)
        return "OK"

    async def fetch(self, query):
        return [self.migrations[key] for key in sorted(self.migrations)]

    def transaction(self):
        return FakeTransaction()


class FakeAcquire:
    def __init__(self, connection):
        self.connection = connection

    async def __aenter__(self):
        return self.connection

    async def __aexit__(self, exc_type, exc, traceback):
        return False


class FakePool:
    def __init__(self):
        self.connection = FakeConnection()

    def acquire(self):
        return FakeAcquire(self.connection)


class MigrationRunnerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.original_db_path_value = config.DB_PATH
        self.original_db_path = Path(self.original_db_path_value).expanduser().resolve()
        self.protected_db_paths = (
            self.original_db_path,
            Path(f"{self.original_db_path}-wal"),
            Path(f"{self.original_db_path}-shm"),
        )
        self.original_db_snapshots = {
            path: self._file_snapshot(path) for path in self.protected_db_paths
        }

        self.temp_dir = tempfile.TemporaryDirectory(prefix="flashbot-db-test-")
        self.addCleanup(self.temp_dir.cleanup)
        self.temp_path = Path(self.temp_dir.name).resolve()
        self.sqlite_db_path = self.temp_path / "synthetic.sqlite"
        self.temp_sidecar_paths = (
            Path(f"{self.sqlite_db_path}-wal"),
            Path(f"{self.sqlite_db_path}-shm"),
        )
        self.sqlite_connections = []
        self.aiosqlite_connections = []
        self.addCleanup(self._remove_temp_sidecars)
        self.addCleanup(self._close_sqlite_connections)
        self.addCleanup(self._assert_default_database_unchanged)
        self.addAsyncCleanup(self._close_aiosqlite_connections)

        self.db_path_env = patch.dict(os.environ, {"DB_PATH": str(self.sqlite_db_path)})
        self.db_path_env.start()
        self.addCleanup(self.db_path_env.stop)
        self.db_path_config = patch.object(config, "DB_PATH", str(self.sqlite_db_path))
        self.db_path_config.start()
        self.addCleanup(self.db_path_config.stop)

        self.real_sqlite_connect = sqlite3.connect
        self.real_aiosqlite_connect = aiosqlite.connect
        self.sqlite_connect_patch = patch.object(
            sqlite3, "connect", side_effect=self._connect_only_inside_temp
        )
        self.sqlite_connect_patch.start()
        self.addCleanup(self.sqlite_connect_patch.stop)
        self.aiosqlite_connect_patch = patch.object(
            aiosqlite, "connect", side_effect=self._aiosqlite_connect_only_inside_temp
        )
        self.aiosqlite_connect_patch.start()
        self.addCleanup(self.aiosqlite_connect_patch.stop)

    @staticmethod
    def _file_snapshot(path):
        exists = path.exists()
        digest = None
        if exists and path.is_file():
            hasher = hashlib.sha256()
            with path.open("rb") as file:
                for chunk in iter(lambda: file.read(1024 * 1024), b""):
                    hasher.update(chunk)
            digest = hasher.hexdigest()
        return {"exists": exists, "sha256": digest}

    def _assert_default_database_unchanged(self):
        current_snapshots = {
            path: self._file_snapshot(path) for path in self.protected_db_paths
        }
        self.assertEqual(current_snapshots, self.original_db_snapshots)

    def _database_path_inside_temp(self, database_path):
        path = Path(os.fspath(database_path)).expanduser().resolve()
        if not path.is_relative_to(self.temp_path):
            raise AssertionError(
                "SQLite connections must stay in this test's temporary directory"
            )
        return path

    def _connect_only_inside_temp(self, database_path, *args, **kwargs):
        self._database_path_inside_temp(database_path)
        connection = self.real_sqlite_connect(database_path, *args, **kwargs)
        self.sqlite_connections.append(connection)
        return connection

    def _aiosqlite_connect_only_inside_temp(self, database_path, *args, **kwargs):
        self._database_path_inside_temp(database_path)
        connection = self.real_aiosqlite_connect(database_path, *args, **kwargs)
        self.aiosqlite_connections.append(connection)
        return connection

    def _close_sqlite_connections(self):
        for connection in self.sqlite_connections:
            connection.close()

    async def _close_aiosqlite_connections(self):
        for connection in self.aiosqlite_connections:
            if connection.is_alive():
                await connection.close()

    def _remove_temp_sidecars(self):
        for path in self.temp_sidecar_paths:
            path.unlink(missing_ok=True)
            self.assertFalse(path.exists(), f"Temporary SQLite sidecar remains: {path.name}")

    def test_default_db_path_and_hash_are_captured_before_config_is_patched(self):
        self.assertEqual(Path(self.original_db_path_value).expanduser().resolve(), self.original_db_path)
        self.assertEqual(Path(config.DB_PATH), self.sqlite_db_path)
        self.assertNotEqual(self.original_db_path, self.sqlite_db_path)

    def test_synthetic_sqlite_fixture_uses_temp_db_and_leaves_default_untouched(self):
        self.assertEqual(Path(config.DB_PATH), self.sqlite_db_path)
        create_synthetic_sqlite(self.sqlite_db_path)
        self.assertTrue(self.sqlite_db_path.is_relative_to(self.temp_path))
        self.assertTrue(self.sqlite_db_path.is_file())
        self._assert_default_database_unchanged()

    def test_sqlite_connect_guards_default_database_and_sidecars(self):
        for path in self.protected_db_paths:
            with self.subTest(path=path.name):
                with self.assertRaises(AssertionError):
                    sqlite3.connect(path)
                with self.assertRaises(AssertionError):
                    aiosqlite.connect(path)
        self._assert_default_database_unchanged()

    def test_temporary_wal_and_shm_sidecars_are_removed(self):
        for path in self.temp_sidecar_paths:
            path.write_bytes(b"synthetic sidecar")
        self._remove_temp_sidecars()
        self.assertTrue(all(not path.exists() for path in self.temp_sidecar_paths))

    async def test_aiosqlite_connection_is_confined_and_closed(self):
        connection = await aiosqlite.connect(self.sqlite_db_path)
        try:
            await connection.execute("PRAGMA journal_mode=WAL")
            await connection.execute("CREATE TABLE isolated (value INTEGER)")
            await connection.commit()
        finally:
            await connection.close()

        self.assertTrue(self.sqlite_db_path.is_relative_to(self.temp_path))
        for path in self.temp_sidecar_paths:
            self.assertTrue(path.is_relative_to(self.temp_path))

    async def test_cleanup_closes_tracked_aiosqlite_connections(self):
        connection = await aiosqlite.connect(self.sqlite_db_path)
        self.assertIn(connection, self.aiosqlite_connections)
        self.assertTrue(connection.is_alive())

        await self._close_aiosqlite_connections()

        self.assertFalse(connection.is_alive())

    async def test_initial_schema_covers_every_application_table(self):
        sql_path = Path(database.__file__).with_name("migrations") / "0001_initial_schema.sql"
        sql = sql_path.read_text(encoding="utf-8")
        for table in APPLICATION_TABLES:
            with self.subTest(table=table):
                self.assertIn(f"CREATE TABLE {table} (", sql)
        self.assertIn("CREATE UNIQUE INDEX limit_orders_request_id", sql)
        self.assertIn("CREATE TRIGGER limit_orders_require_request_id", sql)
        self.assertIn("CREATE TRIGGER limit_orders_keep_request_id", sql)

    async def test_migrations_record_and_validate_checksums(self):
        directory = self.temp_path / "migrations"
        directory.mkdir()
        path = directory / "0001_first.sql"
        path.write_text("CREATE TABLE first_table (id BIGINT);", encoding="utf-8")
        pool = FakePool()

        await database.run_migrations(pool, directory)
        self.assertEqual(len(pool.connection.executed_migrations), 1)
        self.assertFalse(pool.connection.locked)

        await database.run_migrations(pool, directory)
        self.assertEqual(len(pool.connection.executed_migrations), 1)

        path.write_text("CREATE TABLE changed_table (id BIGINT);", encoding="utf-8")
        with self.assertRaises(database.MigrationError):
            await database.run_migrations(pool, directory)
        self.assertFalse(pool.connection.locked)

    async def test_applied_version_missing_from_release_stops_migration(self):
        directory = self.temp_path / "migrations-missing"
        directory.mkdir()
        pool = FakePool()
        pool.connection.migrations[1] = {
            "version": 1,
            "name": "0001_removed.sql",
            "checksum": "0" * 64,
        }
        path = directory / "0002_next.sql"
        path.write_text("CREATE TABLE next_table (id BIGINT);", encoding="utf-8")

        with self.assertRaises(database.MigrationError):
            await database.run_migrations(pool, directory)
        self.assertFalse(pool.connection.locked)

    async def test_invalid_or_duplicate_migration_versions_are_rejected(self):
        directory = self.temp_path / "migrations-invalid"
        directory.mkdir()
        first = directory / "0001_first.sql"
        second = directory / "0001_second.sql"
        first.write_text("SELECT 1;", encoding="utf-8")
        second.write_text("SELECT 2;", encoding="utf-8")
        with self.assertRaises(database.MigrationError):
            database._migration_files(directory)
        second.unlink()
        (directory / "bad.sql").write_text("SELECT 3;", encoding="utf-8")
        with self.assertRaises(database.MigrationError):
            database._migration_files(directory)
