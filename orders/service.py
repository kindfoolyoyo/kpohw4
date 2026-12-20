from uuid import uuid4

from database import enqueue, initialize, transaction


def init_db():
    initialize("""
        CREATE TABLE IF NOT EXISTS orders (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            amount INTEGER NOT NULL CHECK (amount > 0),
            description TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('NEW', 'FINISHED', 'CANCELLED'))
        );
        CREATE INDEX IF NOT EXISTS by_user ON orders(user_id);
    """)


def create(user_id, amount, description):
    order_id = str(uuid4())
    with transaction() as db:
        db.execute("""
            INSERT INTO orders(id, user_id, amount, description, status)
            VALUES (?, ?, ?, ?, 'NEW')
        """, (order_id, user_id, amount, description))
        enqueue(db, {"order_id": order_id, "user_id": user_id, "amount": amount})
    return {"id": order_id, "status": "NEW"}


def list_orders(user_id):
    with transaction() as db:
        rows = db.execute("SELECT * FROM orders WHERE user_id = ? ORDER BY rowid DESC",
                          (user_id,))
        return [dict(row) for row in rows]


def status(user_id, order_id):
    with transaction() as db:
        row = db.execute("SELECT status FROM orders WHERE id = ? AND user_id = ?",
                         (order_id, user_id)).fetchone()
        return row["status"] if row else None


def apply_result(event):
    if not isinstance(event["paid"], bool):
        raise ValueError("Поле paid должно быть логическим")
    new_status = "FINISHED" if event["paid"] else "CANCELLED"
    with transaction() as db:
        db.execute("""
            UPDATE orders SET status = ? WHERE id = ? AND status = 'NEW'
        """, (new_status, event["order_id"]))
