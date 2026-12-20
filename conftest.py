"""pytest loads this file before any test file."""
import os

# Choose the test database BEFORE importing the app, so real data is safe.
os.environ["PGDATABASE"] = "flash_sale_test"

import pytest
from fastapi.testclient import TestClient

import database
from main import app
from testing_tools import create_empty_database


@pytest.fixture(scope="session")
def running_app():
    """Start the app once for all tests, with a new test database."""
    create_empty_database("flash_sale_test")
    with TestClient(app) as client:
        yield client


@pytest.fixture
def client(running_app):
    """Give every test fresh tables."""
    with database.get_db() as db:
        row = db.execute("SELECT current_database() AS name").fetchone()
        assert row["name"] == "flash_sale_test"  # never delete the real tables
        db.execute("DROP TABLE IF EXISTS orders, products")
    database.create_tables()
    return running_app
