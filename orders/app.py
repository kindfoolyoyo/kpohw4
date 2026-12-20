from flask import Flask, abort, request

from api import amount, configure, user_id
from orders import service

app = Flask(__name__)
configure(app)
service.init_db()


@app.post("/orders")
def create():
    total = amount()
    description = request.get_json().get("description", "")
    if not isinstance(description, str):
        abort(400, "description должно быть строкой")
    try:
        description.encode("utf-8")
    except UnicodeEncodeError:
        abort(400, "Некорректный символ в описании заказа")
    return service.create(user_id(), total, description), 201


@app.get("/orders")
def list_orders():
    return service.list_orders(user_id())


@app.get("/orders/<order_id>/status")
def status(order_id):
    value = service.status(user_id(), order_id)
    if value is None:
        abort(404, "Заказ не найден")
    return {"id": order_id, "status": value}
