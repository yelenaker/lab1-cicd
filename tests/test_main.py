
import pytest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.database import Base, get_db


@pytest.fixture
def client():
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )

    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=test_engine
    )

    Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=test_engine)
    test_engine.dispose()


def test_create_item(client):
    response = client.post(
        "/api/items",
        json={
            "name": "Test Item",
            "description": "Test description",
            "price": 100
        }
    )

    assert response.status_code == 201

    data = response.json()

    assert data["id"] == 1
    assert data["name"] == "Test Item"
    assert data["description"] == "Test description"
    assert data["price"] == 100


def test_get_items(client):
    client.post(
        "/api/items",
        json={
            "name": "Test Item",
            "description": "Test description",
            "price": 100
        }
    )

    response = client.get("/api/items")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["name"] == "Test Item"


def test_get_item_not_found(client):
    response = client.get("/api/items/999999")

    assert response.status_code == 404


def test_update_item(client):
    create_response = client.post(
        "/api/items",
        json={
            "name": "Old Item",
            "description": "Old description",
            "price": 50
        }
    )

    item_id = create_response.json()["id"]

    response = client.put(
        f"/api/items/{item_id}",
        json={
            "name": "Updated Item",
            "description": "Updated description",
            "price": 150
        }
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Updated Item"
    assert response.json()["price"] == 150


def test_delete_item(client):
    create_response = client.post(
        "/api/items",
        json={
            "name": "Item to delete",
            "description": "Temporary item",
            "price": 25
        }
    )

    item_id = create_response.json()["id"]

    response = client.delete(f"/api/items/{item_id}")

    assert response.status_code == 200
    assert response.json()["message"] == "Item deleted"

    get_response = client.get(f"/api/items/{item_id}")

    assert get_response.status_code == 404
