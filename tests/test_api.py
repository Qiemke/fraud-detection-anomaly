import os
import secrets
import time

import jwt
import pytest
from fastapi.testclient import TestClient

TRANSACTION = {"TransactionAmt": 125.75, "ProductCD": "W", "card1": 13926}


@pytest.fixture
def auth_headers(client: TestClient) -> dict[str, str]:
    credentials = {"username": "admin", "password": os.environ["API_PASSWORD"]}
    response = client.post("/login", data=credentials)
    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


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


def test_login_and_history(client: TestClient, auth_headers: dict[str, str]) -> None:
    token = auth_headers["Authorization"].removeprefix("Bearer ")
    claims = jwt.decode(token, os.environ["JWT_SECRET"], algorithms=["HS256"])
    assert claims["sub"] == "admin"
    assert claims["exp"] > time.time()

    assert client.get("/history", headers=auth_headers).json() == []
    prediction = client.post("/forward", json=TRANSACTION).json()
    history = client.get("/history", headers=auth_headers)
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


def test_history_filters_before_pagination(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    for product in ["W", "C"] * 5 + ["W"]:
        response = client.post("/forward", json={**TRANSACTION, "ProductCD": product})
        assert response.status_code == 200

    def page(**params: str | int) -> list[int]:
        response = client.get("/history", params=params, headers=auth_headers)
        assert response.status_code == 200
        return [item["id"] for item in response.json()]

    assert page() == list(range(11, 1, -1))
    assert page(product="W", limit=2) == [11, 9]
    assert page(product="W", limit=2, offset=2) == [7, 5]
    assert page(product="C", offset=4) == [2]
    assert page(product="S") == []


@pytest.mark.parametrize("params", [{"limit": 0}, {"offset": -1}])
def test_history_invalid_page(
    client: TestClient, auth_headers: dict[str, str], params: dict[str, int]
) -> None:
    response = client.get("/history", params=params, headers=auth_headers)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["query", *params]


def test_delete_history_requires_jwt(client: TestClient, auth_headers: dict[str, str]) -> None:
    prediction = client.post("/forward", json=TRANSACTION).json()
    assert client.delete("/history").status_code == 401
    invalid = {"Authorization": "Bearer invalid"}
    assert client.delete("/history", headers=invalid).status_code == 401
    item = client.get(f"/history/{prediction['id']}", headers=auth_headers)
    assert item.status_code == 200
    assert item.json()["id"] == prediction["id"]


def test_delete_history(client: TestClient, auth_headers: dict[str, str]) -> None:
    for product in ("W", "C"):
        response = client.post("/forward", json={**TRANSACTION, "ProductCD": product})
        assert response.status_code == 200

    response = client.delete("/history", headers=auth_headers)
    assert response.status_code == 204
    assert response.content == b""
    assert client.get("/history", headers=auth_headers).json() == []
    assert client.get("/history/1", headers=auth_headers).status_code == 404
    assert client.delete("/history", headers=auth_headers).status_code == 204


def test_stats_count_completed_requests(client: TestClient) -> None:
    first = client.get("/stats")
    assert first.status_code == 200
    assert first.json() == {
        "overall": {"total_requests": 0, "by_status": {}, "response_time_ms": None},
        "routes": {},
    }
    second = client.get("/stats").json()
    assert second["overall"]["total_requests"] == 1
    assert second["routes"]["GET /stats"]["by_status"] == {"200": 1}


def test_stats_survive_history_deletion(client: TestClient, auth_headers: dict[str, str]) -> None:
    assert client.get("/info").status_code == 200
    assert client.get("/health").status_code == 200
    assert client.get("/history").status_code == 401
    assert client.post("/forward", json={}).status_code == 422
    assert client.post("/forward", json=TRANSACTION).status_code == 200
    assert client.get("/history/1", headers=auth_headers).status_code == 200
    assert client.get("/history/42", headers=auth_headers).status_code == 404
    assert client.delete("/history", headers=auth_headers).status_code == 204

    stats = client.get("/stats").json()
    assert stats["overall"]["total_requests"] == 9
    assert stats["overall"]["by_status"] == {"200": 5, "204": 1, "401": 1, "404": 1, "422": 1}
    assert {route: data["by_status"] for route, data in stats["routes"].items()} == {
        "POST /login": {"200": 1},
        "GET /info": {"200": 1},
        "GET /health": {"200": 1},
        "GET /history": {"401": 1},
        "POST /forward": {"200": 1, "422": 1},
        "GET /history/{prediction_id}": {"200": 1, "404": 1},
        "DELETE /history": {"204": 1},
    }


def test_stats_quantiles(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    ticks = iter([0.0, 0.125, 1.0, 1.375, 2.0, 2.5])
    monkeypatch.setattr("app.main.perf_counter", lambda: next(ticks))
    client.get("/info")
    client.get("/info")
    stats = client.get("/stats").json()
    expected = {"p50": 250.0, "p95": 362.5, "p99": 372.5}
    assert stats["overall"]["response_time_ms"] == pytest.approx(expected)
    assert stats["routes"]["GET /info"]["response_time_ms"] == pytest.approx(expected)


def test_stats_group_unknown_paths(client: TestClient) -> None:
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200
    assert client.get("/unknown/abc").status_code == 404
    assert client.get("/unknown/xyz").status_code == 404
    routes = client.get("/stats").json()["routes"]
    assert set(routes) == {"GET /docs", "GET /openapi.json", "GET <unmatched>"}
    assert routes["GET <unmatched>"]["by_status"] == {"404": 2}


def test_stats_record_server_error(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def failed_prediction(row: dict[str, str | int | float]) -> float:
        raise RuntimeError("model unavailable")

    monkeypatch.setattr("app.ml.predict", failed_prediction)
    with pytest.raises(RuntimeError, match="model unavailable"):
        client.post("/forward", json=TRANSACTION)
    stats = client.get("/stats").json()
    assert stats["overall"]["by_status"] == {"500": 1}
    assert stats["routes"]["POST /forward"]["by_status"] == {"500": 1}
