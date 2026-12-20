from flask import abort, request
from werkzeug.exceptions import HTTPException


def configure(app):
    @app.before_request
    def require_user():
        if not user_id():
            abort(400, "Укажите X-User-Id")

    @app.errorhandler(HTTPException)
    def error(exc):
        return {"error": exc.description}, exc.code


def user_id():
    return request.headers.get("X-User-Id", "").strip()


def amount():
    body = request.get_json()
    value = body.get("amount") if isinstance(body, dict) else None
    if type(value) is not int or not 0 < value <= 2**63 - 1:
        abort(400, "amount должен быть положительным целым числом копеек в пределах int64")
    return value
