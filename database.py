import os
from contextlib import contextmanager
from pathlib import Path

from dotenv import load_dotenv
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

# Read the private settings. Settings that already exist are kept, which lets
# the tests choose their own database.
load_dotenv(Path(__file__).parent / ".env")

STARTING_PRODUCTS = [
    ("Phone", 19999, 10),
    ("Headphones", 2499, 25),
    ("Smart Watch", 4999, 5),
    ("whoop", 3500, 45),
]


def connection_settings(database=None):
    return make_conninfo(
        host=os.environ.get("PGHOST", "localhost"),
        port=os.environ.get("PGPORT", "5432"),
        user=os.environ.get("PGUSER", "postgres"),
        password=os.environ.get("PGPASSWORD", ""),
        dbname=database or os.environ.get("PGDATABASE", "flash_sale"),
    )


# Opening a PostgreSQL connection is slow, so we keep up to 10 open and share
# them. If all 10 are busy, a request waits for its turn.
# main.py opens the pool when the server starts and closes it when it stops.
pool = ConnectionPool(
    connection_settings(),
    min_size=1,
    max_size=10,
    kwargs={"row_factory": dict_row},  # lets us use row["name"]
    open=False,
)


@contextmanager
def get_db():
    """Borrow a connection. Save changes if all goes well, undo them on error."""
    with pool.connection() as conn:
        yield conn


def create_tables():
    with get_db() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                name TEXT NOT NULL,
                price INTEGER NOT NULL CHECK (price > 0),
                stock INTEGER NOT NULL CHECK (stock >= 0)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                product_id INTEGER NOT NULL REFERENCES products(id),
                idempotency_key TEXT UNIQUE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
        """)

        # Add the starting products only when the table is empty.
        row = db.execute("SELECT COUNT(*) AS count FROM products").fetchone()
        if row["count"] == 0:
            for product in STARTING_PRODUCTS:
                db.execute(
                    "INSERT INTO products (name, price, stock) VALUES (%s, %s, %s)",
                    product,
                )
