"""Audit P6-03: the app logs in to Postgres with a limited login, not the owner/superuser."""
import os
import uuid

import psycopg
import pytest
from sqlalchemy.engine import make_url

from scripts.grant_app_role import APPEND_ONLY_TABLES, grant, plain_url

USER = "showcase_app_pytest"
PASSWORD = "pytest-" + uuid.uuid4().hex


@pytest.fixture
def app_conn(engine):  # engine: the migrated test database
    owner_url = plain_url(os.environ["DATABASE_URL"])
    with psycopg.connect(owner_url, autocommit=True) as owner:
        grant(owner, USER, PASSWORD)
        grant(owner, USER, PASSWORD)  # idempotent: runs on every start
        u = make_url(os.environ["DATABASE_URL"]).set(username=USER, password=PASSWORD, drivername="postgresql")
        with psycopg.connect(u.render_as_string(hide_password=False), autocommit=True) as conn:
            yield conn
        owner.execute(f"DROP OWNED BY {USER}")
        owner.execute(f"DROP ROLE {USER}")


def refused(conn, stmt):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(stmt)


def test_app_login_reads_and_writes_rows_only(app_conn):
    row = app_conn.execute("SELECT rolsuper, rolcreaterole, rolcreatedb FROM pg_roles WHERE rolname = current_user")
    assert row.fetchone() == (False, False, False)
    assert app_conn.execute("SELECT count(*) FROM plans").fetchone()[0] >= 3  # can read
    with app_conn.transaction(force_rollback=True):  # can write ordinary rows
        app_conn.execute("UPDATE plans SET updated_at = updated_at")
        app_conn.execute("DELETE FROM shop_events WHERE false")
    refused(app_conn, "CREATE TABLE evil (id int)")
    refused(app_conn, "DROP TABLE plans")
    refused(app_conn, "ALTER TABLE plans ADD COLUMN x int")
    refused(app_conn, "TRUNCATE users")
    refused(app_conn, "UPDATE alembic_version SET version_num = 'x'")
    refused(app_conn, "SELECT pg_read_file('/etc/passwd')")
    refused(app_conn, "CREATE ROLE sneaky LOGIN SUPERUSER")


@pytest.mark.parametrize("table", APPEND_ONLY_TABLES)
def test_app_login_cannot_change_money_and_audit_history(app_conn, table):
    refused(app_conn, f"UPDATE {table} SET id = id")
    refused(app_conn, f"DELETE FROM {table}")
    refused(app_conn, f"TRUNCATE {table}")


def test_grant_refuses_the_owner_login_itself(engine):
    with psycopg.connect(plain_url(os.environ["DATABASE_URL"]), autocommit=True) as owner:
        me = owner.execute("SELECT current_user").fetchone()[0]
        with pytest.raises(SystemExit):
            grant(owner, me, PASSWORD)
