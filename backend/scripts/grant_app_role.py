"""Create/refresh the limited database login the app runs with (audit P6-03).

Migrations need an owner/superuser (CREATE EXTENSION, CREATE TABLE); the running app does not. The API, worker and
jobs therefore log in as APP_DB_USER, which can only read and write rows: no superuser, no CREATE/DROP, no new
roles, and no UPDATE/DELETE/TRUNCATE on the append-only money and audit tables (on top of their triggers). So a
bug or an SQL injection in the app cannot drop tables, read files on the server or rewrite the ledger.

Runs after `alembic upgrade head` on every start (idempotent; it also re-grants new tables):
    MIGRATION_DATABASE_URL=<owner url> APP_DB_USER=showcase_app APP_DB_PASSWORD=... python -m scripts.grant_app_role
"""
import os
import sys

import psycopg
from psycopg import sql

# Rows here are history (money and audit): the app may add rows, never change or remove them.
APPEND_ONLY_TABLES = ("wallet_ledger", "reward_payouts", "subscription_audit_log", "product_swaps")


def plain_url(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def grant(conn: psycopg.Connection, user: str, password: str) -> None:
    owner = conn.execute("SELECT current_user").fetchone()[0]
    if user == owner:
        raise SystemExit("APP_DB_USER must be a different login from the migration (owner) login")
    role = sql.Identifier(user)
    exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (user,)).fetchone()
    verb = sql.SQL("ALTER" if exists else "CREATE")
    conn.execute(sql.SQL("{} ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS "
                         "PASSWORD {}").format(verb, role, sql.Literal(password)))
    db = sql.Identifier(conn.execute("SELECT current_database()").fetchone()[0])
    for stmt in (
        "REVOKE CREATE ON SCHEMA public FROM PUBLIC",  # nobody but the owner creates objects
        "GRANT CONNECT ON DATABASE {db} TO {role}",
        "GRANT USAGE ON SCHEMA public TO {role}",
        "REVOKE CREATE ON SCHEMA public FROM {role}",
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {role}",
        "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {role}",
        "REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM {role}",  # schema version: migrations only
    ):
        conn.execute(sql.SQL(stmt).format(db=db, role=role))
    for table in APPEND_ONLY_TABLES:
        conn.execute(sql.SQL("REVOKE UPDATE, DELETE, TRUNCATE ON {} FROM {}").format(sql.Identifier(table), role))


def main() -> None:
    url = os.environ.get("MIGRATION_DATABASE_URL")
    user = os.environ.get("APP_DB_USER", "showcase_app")
    password = os.environ.get("APP_DB_PASSWORD", "")
    if not url or len(password) < 16:
        sys.exit("Set MIGRATION_DATABASE_URL and APP_DB_PASSWORD (at least 16 characters)")
    with psycopg.connect(plain_url(url), autocommit=True) as conn:
        grant(conn, user, password)
    print(f"database login '{user}' ready (read/write rows only)")


if __name__ == "__main__":
    main()
