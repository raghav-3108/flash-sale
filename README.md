# Flash Sale API

A small order system for flash sales, where many people try to buy a few items at the same moment. The main goal is to **never sell more items than are in stock**.

Built with Python, FastAPI and PostgreSQL, with a simple web page for buying.

## The problem

The obvious way to handle an order is:

1. Read the stock.
2. If it is more than 0, save the stock minus 1.
3. Save the order.

This works for one buyer at a time. With many buyers, several requests can read "1 left" before any of them saves the new stock. They all think they got the last item. This is called a **race condition**.

## The solution

The stock check and the stock update happen in one SQL statement:

```sql
UPDATE products SET stock = stock - 1 WHERE id = ? AND stock > 0
```

PostgreSQL locks the product's row during the update, so no other buyer can get in between the check and the update. Buyers of other products do not have to wait. If no row was changed, the item is sold out and the buyer gets a `409` response.

The stock update and the new order are also in one **transaction**. If any step fails, everything is undone.

## Retrying safely

If a buyer's connection drops, they do not know whether the order was saved, so they try again. To avoid a second order, a request can include an `idempotency_key`, a unique value for that purchase:

```json
{"product_id": 1, "idempotency_key": "a-unique-value"}
```

The key column is `UNIQUE`, so the database itself refuses a second order with the same key, even if both requests arrive at the same moment. The retry gets the original order back.

The order is saved before the stock is checked. Otherwise, a buyer who got the last item and retried would be told "Sold out".

The web page creates a key for each purchase. It throws the key away after a clear answer, so the next click is a new purchase. If the connection drops or the server fails, it keeps the key, so trying again is safe, even after a page refresh.

## Load test results

`load_test.py` sends 1,000 orders at once for a product with 10 in stock:

| | Check, then update | One-step update (this project) |
|---|---|---|
| Orders accepted | 352 to 388 | **10 every time** |
| Oversold by | 342 to 378 | **0** |

The "check, then update" version was a temporary copy made for comparison, tested three times on SQLite, which this project used at first. The current version was tested four times on PostgreSQL.

### Why PostgreSQL

I also compared the two databases with 1,000 orders that all succeed, sent over 50 connections, six runs each:

| | SQLite | PostgreSQL |
|---|---|---|
| Total time | 16.5 to 19.7 s | 10.7 to 12.5 s |
| Failed orders (`500`) | 0 to 9 per run | **0** |

About 10 seconds of each run is the test script itself: 1,000 requests that do not use the database take that long too. So these numbers compare the two databases, but they do not show the most the server can handle.

All tests ran on one laptop (Intel i5-12500H, 16 GB RAM, Windows 11, Python 3.13).

## Run it

You need Python 3.10 or newer, and PostgreSQL (tested with version 17).

```bash
git clone https://github.com/raghav-3108/flash-sale.git
cd flash-sale
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Mac or Linux
pip install -r requirements.txt
createdb -h localhost -U postgres flash_sale
```

Copy `.env.example` to `.env` and put your PostgreSQL password in it. Then start the server:

```bash
fastapi dev main.py
```

- Web page: http://127.0.0.1:8000
- API docs: http://127.0.0.1:8000/docs

The tables are created with sample products the first time you start the app.

## API

| Method | Path | What it does |
|---|---|---|
| GET | `/products` | List all products |
| GET | `/products/in-stock` | List products that are not sold out |
| GET | `/products/count` | Count all products |
| GET | `/products/{id}` | Get one product |
| POST | `/products` | Add a product |
| POST | `/orders` | Buy one item |

`POST /orders` returns `201` if the order is saved, `404` if the product does not exist, and `409` if it is sold out.

## Tests

```bash
pytest                 # 18 automated tests
python load_test.py    # 1,000 buyers at once
```

The tests include 50 buyers competing for 10 items, and a forced database error halfway through an order to check that nothing is left half done. Both commands use their own separate databases, so your real data is not touched.

## Known limits

- **Popular products:** orders for the same product still wait for each other, because they change the same row.
- **No login:** anyone can add products or place orders.
