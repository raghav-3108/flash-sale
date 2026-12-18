from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from database import create_tables, get_db

app = FastAPI(title="Raghav's Flash Sale API")

create_tables()


# The data someone must send to create a product.
class NewProduct(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    price: int = Field(gt=0, le=10_000_000)
    stock: int = Field(ge=0, le=1_000_000)


# The data someone must send to buy a product.
class NewOrder(BaseModel):
    product_id: int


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
        count = db.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    return {"count": count}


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
            "SELECT * FROM products WHERE id = ?", (product_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return dict(row)


@app.post("/products", status_code=201)
def create_product(product: NewProduct):
    with get_db() as db:
        cursor = db.execute(
            "INSERT INTO products (name, price, stock) VALUES (?, ?, ?)",
            (product.name, product.price, product.stock),
        )
    return {"id": cursor.lastrowid, **product.model_dump()}


# Safe: the stock check and the update happen in one step.
@app.post("/orders", status_code=201)
def create_order(order: NewOrder):
    with get_db() as db:
        # 1. Read the stock
        row = db.execute(
            "SELECT stock FROM products WHERE id = ?", (order.product_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Product not found")

        # 2. stock check and reduction happens at same time
        result = db.execute(
            "UPDATE products SET stock = stock - 1 WHERE id = ? AND stock >0",
            (order.product_id,),
        )
        if result.rowcount == 0:
            raise HTTPException(status_code=409, detail="Sold out")

        # 3. Save the order
        cursor = db.execute(
            "INSERT INTO orders (product_id) VALUES (?)", (order.product_id,)
        )
    return {"order_id": cursor.lastrowid, "product_id": order.product_id}
