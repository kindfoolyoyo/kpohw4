"""Запуск после docker compose up. Используется только стандартная библиотека."""
import json
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

user = str(uuid4())


def call(path, body=None, expected=200):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"X-User-Id": user, "Content-Type": "application/json"}
    request = Request("http://localhost:8080" + path, data=data, headers=headers)
    try:
        response = urlopen(request, timeout=5)
    except HTTPError as error:
        response = error
    with response:
        assert response.status == expected, (path, response.status, response.read())
        return json.load(response)


def order(amount, expected):
    result = call("/orders", {"amount": amount, "description": "Кружка"}, 201)
    assert result["status"] == "NEW"
    for _ in range(100):
        status = call(f"/orders/{result['id']}/status")["status"]
        if status != "NEW":
            assert status == expected, (status, expected)
            print(result["id"], status)
            return
        time.sleep(0.2)
    raise TimeoutError("Заказ остался в NEW")


if __name__ == "__main__":
    call("/orders", {"amount": 100, "description": "\ud800"}, 400)
    call("/orders", {"amount": True}, 400)
    call("/orders", {"amount": 1.5}, 400)
    call("/accounts/balance", expected=404)
    order(100, "CANCELLED")
    call("/accounts", {}, 201)
    call("/accounts", {}, 409)
    call("/accounts/deposit", {"amount": -50}, 400)
    call("/accounts/deposit", {"amount": 10000})
    order(3500, "FINISHED")
    order(9000, "CANCELLED")
    assert len(call("/orders")) == 3
    assert call("/accounts/balance")["balance"] == 6500
    print("Все проверки пройдены. Остаток 6500 копеек.")
