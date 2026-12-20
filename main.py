from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, Field

from database import create_tables, get_db, pool


@asynccontextmanager
async def lifespan(app):
    # Runs when the server starts. Fails within 10 seconds if it can't connect.
    pool.open(wait=True, timeout=10)
    create_tables()
    yield
    # Runs when the server stops.
    pool.close()


app = FastAPI(title="Raghav's Flash Sale API", lifespan=lifespan)


# The data someone must send to create a product.
class NewProduct(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    price: int = Field(gt=0, le=10_000_000)
    stock: int = Field(ge=0, le=1_000_000)


# The data someone must send to buy a product.
class NewOrder(BaseModel):
    product_id: int
    # A unique key for this purchase. A retry sends the same key again.
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=100)


# The web page. It is not part of the API, so we hide it from /docs.
@app.get("/", include_in_schema=False)
def home_page():
    return FileResponse(Path(__file__).parent / "index.html")


@app.get("/products")
def list_products():
    with get_db() as db:
        rows = db.execute("SELECT * FROM products ORDER BY id").fetchall()
    return [dict(row) for row in rows]


@app.get("/products/count")
def get_count():
    with get_db() as db:
        row = db.execute("SELECT COUNT(*) AS count FROM products").fetchone()
    return {"count": row["count"]}


@app.get("/products/in-stock")
def list_products_in_stock():
    with get_db() as db:
        rows = db.execute(
            "SELECT * FROM products WHERE stock > 0 ORDER BY id"
        ).fetchall()
    return [dict(row) for row in rows]


@app.get("/products/{product_id}")
def get_product(product_id: int):
    with get_db() as db:
        row = db.execute(
            "SELECT * FROM products WHERE id = %s", (product_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return dict(row)


@app.post("/products", status_code=201)
def create_product(product: NewProduct):
    with get_db() as db:
        new = db.execute(
            "INSERT INTO products (name, price, stock) VALUES (%s, %s, %s) RETURNING id",
            (product.name, product.price, product.stock),
        ).fetchone()
    return {"id": new["id"], **product.model_dump()}


# Safe for many buyers (stock check and update are one step)
# and safe to retry (the same key never creates a second order).
@app.post("/orders", status_code=201)
def create_order(order: NewOrder):
    try:
        with get_db() as db:
            # 1. Check the product exists
            row = db.execute(
                "SELECT id FROM products WHERE id = %s", (order.product_id,)
            ).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Product not found")

            # 2. Save the order first, so a repeated key is caught before the
            #    stock check. Otherwise a retry for the last item says "Sold out".
            new = db.execute(
                "INSERT INTO orders (product_id, idempotency_key)"
                " VALUES (%s, %s) RETURNING id",
                (order.product_id, order.idempotency_key),
            ).fetchone()

            # 3. Check and reduce the stock in one step. If it is sold out,
            #    the error also removes the order saved above.
            result = db.execute(
                "UPDATE products SET stock = stock - 1 WHERE id = %s AND stock > 0",
                (order.product_id,),
            )
            if result.rowcount == 0:
                raise HTTPException(status_code=409, detail="Sold out")
        return {"order_id": new["id"], "product_id": order.product_id}
    except UniqueViolation:
        # This key was already used. Find the original order.
        with get_db() as db:
            saved = db.execute(
                "SELECT id, product_id FROM orders WHERE idempotency_key = %s",
                (order.idempotency_key,),
            ).fetchone()
        return {"order_id": saved["id"], "product_id": saved["product_id"]}
