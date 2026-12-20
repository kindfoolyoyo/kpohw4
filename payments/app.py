import sqlite3

from flask import Flask, abort

from api import amount, configure, user_id
from payments import service

app = Flask(__name__)
configure(app)
service.init_db()


@app.post("/accounts")
def create():
    if not service.create(user_id()):
        abort(409, "Счёт уже существует")
    return {"user_id": user_id(), "balance": 0}, 201


def response(balance):
    if balance is None:
        abort(404, "Счёт не найден")
    return {"user_id": user_id(), "balance": balance}


@app.post("/accounts/deposit")
def deposit():
    try:
        return response(service.deposit(user_id(), amount()))
    except sqlite3.IntegrityError:
        abort(400, "Превышен максимальный баланс")


@app.get("/accounts/balance")
def balance():
    return response(service.balance(user_id()))
