import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import database
from main import NewOrder, app, create_order


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Give every test its own fresh database, so your real data is safe."""
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "test.db")
    database.create_tables()
    return TestClient(app)


def add_product(client, stock):
    response = client.post(
        "/products", json={"name": "Test item", "price": 100, "stock": stock}
    )
    assert response.status_code == 201
    return response.json()["id"]


def get_stock(client, product_id):
    return client.get(f"/products/{product_id}").json()["stock"]


def count_orders():
    with database.get_db() as db:
        return db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]


# ---------- Web page ----------

def test_home_page_loads(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


# ---------- Products ----------

def test_list_and_count_agree(client):
    products = client.get("/products").json()
    assert len(products) == 4
    assert client.get("/products/count").json() == {"count": 4}


def test_missing_product_returns_404(client):
    assert client.get("/products/999").status_code == 404


def test_new_product_is_saved(client):
    product_id = add_product(client, stock=7)
    assert client.get(f"/products/{product_id}").json() == {
        "id": product_id, "name": "Test item", "price": 100, "stock": 7,
    }


@pytest.mark.parametrize("bad_value", [{"price": -5}, {"stock": -1}, {"name": ""}])
def test_bad_product_is_rejected(client, bad_value):
    product = {"name": "Test item", "price": 100, "stock": 1, **bad_value}
    assert client.post("/products", json=product).status_code == 422


def test_in_stock_hides_sold_out_products(client):
    sold_out_id = add_product(client, stock=0)
    ids = [product["id"] for product in client.get("/products/in-stock").json()]
    assert len(ids) == 4
    assert sold_out_id not in ids


# ---------- Orders ----------

def test_buying_last_item_then_sold_out(client):
    product_id = add_product(client, stock=1)

    # The first buyer gets the last item
    first = client.post("/orders", json={"product_id": product_id})
    assert first.status_code == 201
    assert get_stock(client, product_id) == 0

    # The second buyer is too late
    second = client.post("/orders", json={"product_id": product_id})
    assert second.status_code == 409

    # Only one order was saved
    assert count_orders() == 1


def test_buying_reduces_stock_and_saves_order(client):
    product_id = add_product(client, stock=3)
    response = client.post("/orders", json={"product_id": product_id})
    assert response.status_code == 201
    assert get_stock(client, product_id) == 2
    assert count_orders() == 1


def test_buying_sold_out_product_returns_409(client):
    product_id = add_product(client, stock=0)
    response = client.post("/orders", json={"product_id": product_id})
    assert response.status_code == 409
    assert count_orders() == 0


def test_buying_missing_product_returns_404(client):
    assert client.post("/orders", json={"product_id": 999}).status_code == 404


def test_error_halfway_puts_the_stock_back(client):
    product_id = add_product(client, stock=5)

    # Make the database refuse new orders, so saving the order fails
    # AFTER the stock has already been reduced.
    with database.get_db() as db:
        db.execute("""
            CREATE TRIGGER refuse_orders BEFORE INSERT ON orders
            BEGIN SELECT RAISE(ABORT, 'forced error'); END
        """)

    with pytest.raises(sqlite3.IntegrityError, match="forced error"):
        client.post("/orders", json={"product_id": product_id})

    assert get_stock(client, product_id) == 5
    assert count_orders() == 0


def test_many_buyers_cannot_oversell(client):
    buyers = 50
    product_id = add_product(client, stock=10)
    everyone_ready = Barrier(buyers)

    def buy(_):
        everyone_ready.wait()  # hold all buyers here, then release them together
        try:
            create_order(NewOrder(product_id=product_id))
            return "bought"
        except HTTPException as error:
            return error.status_code

    with ThreadPoolExecutor(max_workers=buyers) as pool:
        results = list(pool.map(buy, range(buyers)))

    assert results.count("bought") == 10
    assert results.count(409) == 40
    assert get_stock(client, product_id) == 0
    assert count_orders() == 10
