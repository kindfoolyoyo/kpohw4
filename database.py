import json
import os
import sqlite3
from contextlib import contextmanager


@contextmanager
def transaction():
    db = sqlite3.connect(os.environ["DB_PATH"], timeout=10)
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize(schema):
    with transaction() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS outbox (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                body TEXT NOT NULL
            )
        """)
        db.executescript(schema)


def enqueue(db, event):
    db.execute("INSERT INTO outbox(body) VALUES (?)", (json.dumps(event),))


def publish_one(publish):
    with transaction() as db:
        row = db.execute("SELECT id, body FROM outbox ORDER BY id LIMIT 1").fetchone()
    if row is None:
        return False

    # Не держим транзакцию во время сетевого запроса.
    # При ошибке публикации строка останется для повторной отправки.
    publish(row["body"].encode())
    with transaction() as db:
        db.execute("DELETE FROM outbox WHERE id = ?", (row["id"],))
    return True
