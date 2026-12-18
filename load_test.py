"""Send 1,000 buyers at once and check whether we oversell.

Starts its own server with a temporary database, so your real data is safe.
"""
import asyncio
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import httpx

BUYERS = 1000
PRODUCT_ID = 1  # the Phone, which starts with 10 in stock
PORT = 8123
URL = f"http://127.0.0.1:{PORT}"


async def buy(client):
    try:
        response = await client.post("/orders", json={"product_id": PRODUCT_ID})
        return response.status_code
    except httpx.HTTPError as error:
        return type(error).__name__


async def send_all_buyers():
    limits = httpx.Limits(max_connections=BUYERS)
    async with httpx.AsyncClient(base_url=URL, limits=limits, timeout=120) as client:
        return await asyncio.gather(*(buy(client) for _ in range(BUYERS)))


def wait_for_server(server):
    for _ in range(100):
        if server.poll() is not None:
            sys.exit("The server stopped early. Is port 8123 already in use?")
        try:
            httpx.get(f"{URL}/products")
            return
        except httpx.HTTPError:
            time.sleep(0.2)
    sys.exit("The server did not start.")


def read_number(db_file, sql):
    conn = sqlite3.connect(db_file)
    try:
        return conn.execute(sql, (PRODUCT_ID,)).fetchone()[0]
    finally:
        conn.close()


def main():
    with tempfile.TemporaryDirectory() as folder:
        db_file = str(Path(folder) / "load_test.db")
        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "main:app",
             "--port", str(PORT), "--log-level", "critical"],
            cwd=Path(__file__).parent,
            env={**os.environ, "FLASH_SALE_DB": db_file},
        )
        try:
            wait_for_server(server)
            stock_sql = "SELECT stock FROM products WHERE id = ?"
            before = read_number(db_file, stock_sql)
            start = time.perf_counter()
            results = Counter(asyncio.run(send_all_buyers()))
            seconds = time.perf_counter() - start
            after = read_number(db_file, stock_sql)
            orders = read_number(
                db_file, "SELECT COUNT(*) FROM orders WHERE product_id = ?"
            )
        finally:
            server.terminate()
            server.wait()

    sold_out = results.pop(409, 0)
    accepted = results.pop(201, 0)
    print(f"Buyers:            {BUYERS}")
    print(f"Stock at start:    {before}")
    print(f"Orders accepted:   {accepted}")
    print(f"Told 'Sold out':   {sold_out}")
    print(f"Other errors:      {dict(results) or 0}")
    print(f"Orders saved:      {orders}")
    print(f"Stock at end:      {after}")
    print(f"Time:              {seconds:.1f} seconds")
    if orders > before:
        print(f"RESULT: OVERSOLD by {orders - before}")
    else:
        print("RESULT: no overselling")


if __name__ == "__main__":
    main()
