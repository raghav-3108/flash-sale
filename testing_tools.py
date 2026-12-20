"""Helper for the tests. It never touches your real database."""
import psycopg
from psycopg import sql

from database import connection_settings


def create_empty_database(name):
    """Delete the test database if it exists, then create it again."""
    if not name.endswith("_test"):
        raise ValueError("Refusing to delete a database that is not for tests")
    with psycopg.connect(connection_settings("postgres"), autocommit=True) as conn:
        database = sql.Identifier(name)
        conn.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(database)
        )
        conn.execute(sql.SQL("CREATE DATABASE {}").format(database))
