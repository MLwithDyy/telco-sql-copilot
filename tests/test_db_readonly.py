import psycopg
import pytest

from telco_copilot.db import READONLY_DSN, execute_safe_query


def _postgres_available() -> bool:
    try:
        with psycopg.connect(READONLY_DSN, connect_timeout=2):
            return True
    except (psycopg.Error, OSError):
        return False


@pytest.mark.skipif(not _postgres_available(), reason="PostgreSQL container tidak aktif")
def test_readonly_role_enforces_select_only_at_db_level():
    with psycopg.connect(READONLY_DSN) as conn, conn.cursor() as cur, pytest.raises(
        psycopg.errors.InsufficientPrivilege
    ):
        cur.execute("UPDATE customers SET status = 'ACTIVE'")


@pytest.mark.skipif(not _postgres_available(), reason="PostgreSQL container tidak aktif")
def test_execute_safe_query_returns_seeded_regions():
    safe_sql, rows = execute_safe_query("SELECT region_code, region_name FROM regions ORDER BY region_id")
    assert "LIMIT 100" in safe_sql
    assert len(rows) == 5
