import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

# The load test sets FLASH_SALE_DB so it never touches your real data.
DB_PATH = os.environ.get("FLASH_SALE_DB") or Path(__file__).parent / "flash_sale.db"

STARTING_PRODUCTS = [
    ("Phone", 19999, 10),
    ("Headphones", 2499, 25),
    ("Smart Watch", 4999, 5),
    ("whoop", 3500, 45),
]


@contextmanager
def get_db():
    """Open the database, save changes if all goes well, and always close it."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row  # lets us use row["name"] instead of row[1]
    conn.execute("PRAGMA foreign_keys = ON")  # SQLite leaves this off by default
    try:
        with conn:  # commit on success, undo everything on error
            yield conn
    finally:
        conn.close()


def create_tables():
    with get_db() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                price INTEGER NOT NULL CHECK (price > 0),
                stock INTEGER NOT NULL CHECK (stock >= 0)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY,
                product_id INTEGER NOT NULL REFERENCES products(id),
                idempotency_key TEXT UNIQUE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # Add the starting products only when the table is empty.
        count = db.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        if count == 0:
            db.executemany(
                "INSERT INTO products (name, price, stock) VALUES (?, ?, ?)",
                STARTING_PRODUCTS,
            )
