"""Shared asynchronous PostgreSQL pool and checksum-tracked migrations."""

import asyncio
import hashlib
import re
from pathlib import Path

from config import (
    POSTGRES_DSN,
    POSTGRES_POOL_MAX_SIZE,
    POSTGRES_POOL_MIN_SIZE,
)


_MIGRATION_FILE = re.compile(r"^(?P<version>[0-9]{4})_[a-z0-9_]+\.sql$")
_ADVISORY_LOCK_KEY = 724198330451
_MIGRATIONS_DIR = Path(__file__).with_name("migrations")
_pool = None


class DatabaseConfigurationError(RuntimeError):
    """Raised when PostgreSQL is not explicitly configured."""


class MigrationError(RuntimeError):
    """Raised when the database schema cannot be safely advanced."""


async def open_pool():
    """Create the process-wide pool without consulting DATABASE_URL."""
    global _pool
    if _pool is not None:
        return _pool
    if not POSTGRES_DSN:
        raise DatabaseConfigurationError(
            "FLASHBOT_POSTGRES_DSN must be explicitly configured"
        )
    if POSTGRES_POOL_MIN_SIZE < 1 or POSTGRES_POOL_MAX_SIZE < POSTGRES_POOL_MIN_SIZE:
        raise DatabaseConfigurationError("Invalid PostgreSQL pool size configuration")

    try:
        import asyncpg
    except ImportError as exc:
        raise DatabaseConfigurationError(
            "PostgreSQL support requires the asyncpg dependency"
        ) from exc

    _pool = await asyncpg.create_pool(
        dsn=POSTGRES_DSN,
        min_size=POSTGRES_POOL_MIN_SIZE,
        max_size=POSTGRES_POOL_MAX_SIZE,
        command_timeout=30,
        timeout=10,
    )
    return _pool


def get_pool():
    if _pool is None:
        raise DatabaseConfigurationError("PostgreSQL pool has not been opened")
    return _pool


async def close_pool():
    global _pool
    if _pool is not None:
        pool, _pool = _pool, None
        await pool.close()


def _migration_files(directory):
    files = []
    seen_versions = set()
    for path in sorted(Path(directory).glob("*.sql")):
        match = _MIGRATION_FILE.fullmatch(path.name)
        if not match:
            raise MigrationError(f"Invalid migration filename: {path.name}")
        version = int(match.group("version"))
        if version in seen_versions:
            raise MigrationError(f"Duplicate migration version: {version}")
        seen_versions.add(version)
        files.append((version, path))
    return files


async def run_migrations(pool, directory=_MIGRATIONS_DIR, *, lock_timeout=15):
    """Apply immutable SQL migrations; require checksums to match on restart."""
    files = _migration_files(directory)
    if not files:
        raise MigrationError("No versioned PostgreSQL migrations were found")

    async with pool.acquire() as connection:
        try:
            await asyncio.wait_for(
                connection.execute("SELECT pg_advisory_lock($1)", _ADVISORY_LOCK_KEY),
                timeout=lock_timeout,
            )
        except asyncio.TimeoutError as exc:
            raise MigrationError("Timed out waiting for the PostgreSQL migration lock") from exc

        try:
            await connection.execute("""
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    checksum TEXT NOT NULL,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)
            applied = await connection.fetch(
                "SELECT version, name, checksum FROM schema_migrations ORDER BY version"
            )
            applied_by_version = {row["version"]: row for row in applied}
            file_by_version = {version: path for version, path in files}

            unknown_versions = set(applied_by_version) - set(file_by_version)
            if unknown_versions:
                raise MigrationError(
                    "Database contains migration versions absent from this release"
                )

            for version, path in files:
                sql = path.read_text(encoding="utf-8")
                checksum = hashlib.sha256(sql.encode("utf-8")).hexdigest()
                existing = applied_by_version.get(version)
                if existing:
                    if existing["name"] != path.name or existing["checksum"] != checksum:
                        raise MigrationError(
                            f"Applied migration {version} does not match its stored checksum"
                        )
                    continue

                async with connection.transaction():
                    await connection.execute(sql)
                    await connection.execute(
                        """INSERT INTO schema_migrations (version, name, checksum)
                           VALUES ($1, $2, $3)""",
                        version, path.name, checksum,
                    )

            expected_versions = {version for version, _ in files}
            if expected_versions != set(file_by_version):
                raise MigrationError("Migration inventory changed while applying migrations")
        finally:
            await connection.execute(
                "SELECT pg_advisory_unlock($1)", _ADVISORY_LOCK_KEY
            )


async def init_database(pool=None):
    """Apply schema before application repositories or engines start."""
    await run_migrations(pool or get_pool())
