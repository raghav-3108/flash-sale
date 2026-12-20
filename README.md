# Flash Sale API

A small order system for flash sales, where many people try to buy a few items at the same moment. The main goal is to **never sell more items than are in stock**.

Built with Python, FastAPI and SQLite, with a simple web page for buying.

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

The database runs one write at a time, so no other buyer can get in between the check and the update. If no row was changed, the item is sold out and the buyer gets a `409` response.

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

`load_test.py` sends 1,000 orders at once for a product with 10 in stock. I ran it three times on the first version and four times on the current one:

| | Check, then update | One-step update (this project) |
|---|---|---|
| Orders accepted | 352 to 388 | **10 every time** |
| Oversold by | 342 to 378 | **0** |
| Time for 1,000 requests | 9.4 to 10.3 s | 8.1 to 12.4 s |

Measured on a laptop (Intel i5-12500H, 16 GB RAM, Windows 11, Python 3.13), with the server and the test on the same machine. The "check, then update" version is not in this repository. It was a temporary copy made for comparison. Times vary a lot between runs, so the important result is the number of orders, not the speed.

## Run it

You need Python 3.10 or newer.

```bash
git clone https://github.com/raghav-3108/flash-sale.git
cd flash-sale
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Mac or Linux
pip install -r requirements.txt
fastapi dev main.py
```

- Web page: http://127.0.0.1:8000
- API docs: http://127.0.0.1:8000/docs

The database is created with sample products the first time you start the app.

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

The tests include 50 buyers competing for 10 items, and a forced database error halfway through an order to check that nothing is left half done. Both commands use temporary databases, so your real data is not touched.

## Known limits

- **Speed:** SQLite allows only one write at a time, which limits how many orders it can handle. Moving to PostgreSQL is planned.
- **No login:** anyone can add products or place orders.
