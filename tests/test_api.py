import os
import secrets
import time

import jwt
import pytest
from fastapi.testclient import TestClient

TRANSACTION = {"TransactionAmt": 125.75, "ProductCD": "W", "card1": 13926}


def test_info(client: TestClient) -> None:
    response = client.get("/info")
    assert response.status_code == 200
    description = response.json()["description"]
    assert "вероятность мошенничества" in description
    assert "логистическая регрессия" in description


@pytest.mark.parametrize(
    ("transaction", "expected"),
    [
        (TRANSACTION, 0.134172),
        ({"TransactionAmt": 39.99, "ProductCD": "C", "card1": 5812}, 0.107259),
    ],
)
def test_forward(
    client: TestClient, transaction: dict[str, str | int | float], expected: float
) -> None:
    response = client.post("/forward", json=transaction)
    assert response.status_code == 200
    assert response.json() == {"id": 1, "fraud_probability": pytest.approx(expected, abs=1e-6)}


@pytest.mark.parametrize("amount", [-1, 0])
def test_invalid_amount(client: TestClient, amount: int) -> None:
    response = client.post("/forward", json={**TRANSACTION, "TransactionAmt": amount})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "TransactionAmt"]


@pytest.mark.parametrize("path", ["/history", "/history/1"])
def test_history_without_token(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 401


def test_wrong_password(client: TestClient) -> None:
    response = client.post("/login", data={"username": "admin", "password": "wrong"})
    assert response.status_code == 401


def test_login_and_history(client: TestClient) -> None:
    credentials = {"username": "admin", "password": os.environ["API_PASSWORD"]}
    response = client.post("/login", data=credentials)
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    token = response.json()["access_token"]
    claims = jwt.decode(token, os.environ["JWT_SECRET"], algorithms=["HS256"])
    assert claims["sub"] == "admin"
    assert claims["exp"] > time.time()
    headers = {"Authorization": f"Bearer {token}"}

    assert client.get("/history", headers=headers).json() == []
    prediction = client.post("/forward", json=TRANSACTION).json()
    history = client.get("/history", headers=headers)
    assert history.status_code == 200
    items = history.json()
    assert len(items) == 1
    item = items[0]
    assert item["id"] == prediction["id"]
    assert item["fraud_probability"] == prediction["fraud_probability"]
    assert item["amount"] == TRANSACTION["TransactionAmt"]
    assert item["product"] == TRANSACTION["ProductCD"]


def test_expired_token(client: TestClient) -> None:
    claims = {"sub": "admin", "exp": int(time.time()) - 60}
    token = jwt.encode(claims, os.environ["JWT_SECRET"], algorithm="HS256")
    response = client.get("/history", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_wrong_signature(client: TestClient) -> None:
    claims = {"sub": "admin", "exp": int(time.time()) + 60}
    token = jwt.encode(claims, secrets.token_hex(32), algorithm="HS256")
    response = client.get("/history", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
