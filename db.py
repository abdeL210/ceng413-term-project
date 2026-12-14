"""Database adapter supporting PostgreSQL (via DATABASE_URL) and SQLite fallback."""

from contextlib import contextmanager
from datetime import datetime, timezone
import os
import sqlite3
from urllib.parse import quote_plus

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:
    psycopg = None
    dict_row = None


def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_database_url() -> str | None:
    """Resolve PostgreSQL connection URL from standard environment variables."""
    for key in ("DATABASE_URL", "POSTGRES_URL", "POSTGRESQL_URL"):
        val = os.environ.get(key, "").strip()
        if val:
            if val.startswith("postgres://"):
                return "postgresql://" + val[len("postgres://"):]
            return val

    pg_host = os.environ.get("PGHOST", "").strip()
    if pg_host:
        pg_user = quote_plus(os.environ.get("PGUSER", "postgres"))
        pg_pass = quote_plus(os.environ.get("PGPASSWORD", ""))
        pg_port = os.environ.get("PGPORT", "5432")
        pg_db = os.environ.get("PGDATABASE", "postgres")
        auth = f"{pg_user}:{pg_pass}@" if pg_pass else f"{pg_user}@"
        return f"postgresql://{auth}{pg_host}:{pg_port}/{pg_db}"

    return None


class Database:
    """Lightweight DB wrapper that runs the same SQL on PostgreSQL and SQLite."""

    def __init__(self, database_url: str | None = None, sqlite_path: str | None = None):
        self.database_url = database_url if database_url is not None else resolve_database_url()
        self.sqlite_path = sqlite_path or os.environ.get("SQLITE_PATH", "/tmp/ceng413_tracker.db")
        self.is_postgres = bool(self.database_url and self.database_url.startswith("postgresql://"))

        if self.is_postgres and psycopg is None:
            raise RuntimeError("DATABASE_URL is set to PostgreSQL, but psycopg is not installed.")

    @property
    def engine_name(self) -> str:
        return "postgresql" if self.is_postgres else "sqlite"

    def _adapt_sql(self, sql: str) -> str:
        if self.is_postgres:
            return sql.replace("?", "%s")
        return sql

    @contextmanager
    def connect(self):
        if self.is_postgres:
            conn = psycopg.connect(self.database_url, row_factory=dict_row)
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
        else:
            conn = sqlite3.connect(self.sqlite_path)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    def fetchall(self, conn, sql: str, params=()) -> list[dict]:
        cur = conn.execute(self._adapt_sql(sql), params)
        return [dict(row) for row in cur.fetchall()]

    def fetchone(self, conn, sql: str, params=()) -> dict | None:
        cur = conn.execute(self._adapt_sql(sql), params)
        row = cur.fetchone()
        return dict(row) if row is not None else None

    def execute(self, conn, sql: str, params=()):
        return conn.execute(self._adapt_sql(sql), params)

    def insert_returning_id(self, conn, sql: str, params=()) -> int:
        cur = conn.execute(self._adapt_sql(sql + " RETURNING id"), params)
        row = cur.fetchone()
        return int(dict(row)["id"])

    def ping(self) -> bool:
        try:
            with self.connect() as conn:
                self.fetchone(conn, "SELECT 1 AS ok")
            return True
        except Exception:
            return False

    def init_db(self):
        pk = "SERIAL PRIMARY KEY" if self.is_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
        statements = [
            f"""
            CREATE TABLE IF NOT EXISTS projects (
                id {pk},
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                archived INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS epics (
                id {pk},
                project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                priority TEXT NOT NULL DEFAULT 'Medium',
                archived INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS requirements (
                id {pk},
                project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                epic_id INTEGER NOT NULL REFERENCES epics(id) ON DELETE CASCADE,
                code TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                acceptance_criteria TEXT NOT NULL DEFAULT '',
                priority TEXT NOT NULL DEFAULT 'Medium',
                archived INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS test_cases (
                id {pk},
                requirement_id INTEGER NOT NULL REFERENCES requirements(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS test_steps (
                id {pk},
                test_case_id INTEGER NOT NULL REFERENCES test_cases(id) ON DELETE CASCADE,
                step_order INTEGER NOT NULL,
                action TEXT NOT NULL,
                expected_result TEXT NOT NULL DEFAULT ''
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS sprints (
                id {pk},
                project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                goal TEXT NOT NULL DEFAULT '',
                start_date TEXT NOT NULL DEFAULT '',
                end_date TEXT NOT NULL DEFAULT '',
                state TEXT NOT NULL DEFAULT 'planned',
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS sprint_requirements (
                sprint_id INTEGER NOT NULL REFERENCES sprints(id) ON DELETE CASCADE,
                requirement_id INTEGER NOT NULL REFERENCES requirements(id) ON DELETE CASCADE,
                PRIMARY KEY (sprint_id, requirement_id)
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS test_runs (
                id {pk},
                test_case_id INTEGER NOT NULL REFERENCES test_cases(id) ON DELETE CASCADE,
                sprint_id INTEGER REFERENCES sprints(id) ON DELETE SET NULL,
                executed_by TEXT NOT NULL DEFAULT 'qa',
                status TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                executed_at TEXT NOT NULL
            )
            """,
            f"""
            CREATE TABLE IF NOT EXISTS test_run_steps (
                id {pk},
                test_run_id INTEGER NOT NULL REFERENCES test_runs(id) ON DELETE CASCADE,
                test_step_id INTEGER REFERENCES test_steps(id) ON DELETE SET NULL,
                step_order INTEGER NOT NULL,
                action TEXT NOT NULL,
                expected_result TEXT NOT NULL DEFAULT '',
                result TEXT NOT NULL,
                evidence_note TEXT NOT NULL DEFAULT ''
            )
            """,
        ]
        with self.connect() as conn:
            for stmt in statements:
                conn.execute(stmt)
