from database import enqueue, initialize, transaction


def init_db():
    initialize("""
        CREATE TABLE IF NOT EXISTS accounts (
            user_id TEXT PRIMARY KEY,
            balance INTEGER NOT NULL DEFAULT 0
                CHECK (typeof(balance) = 'integer' AND balance >= 0)
        );
        CREATE TABLE IF NOT EXISTS inbox (
            order_id TEXT PRIMARY KEY
        );
    """)


def create(user_id):
    with transaction() as db:
        result = db.execute("""
            INSERT INTO accounts(user_id) VALUES (?) ON CONFLICT DO NOTHING
        """, (user_id,))
        return result.rowcount == 1


def deposit(user_id, amount):
    with transaction() as db:
        row = db.execute("""
            UPDATE accounts SET balance = balance + ?
            WHERE user_id = ? RETURNING balance
        """, (amount, user_id)).fetchone()
        return row["balance"] if row else None


def balance(user_id):
    with transaction() as db:
        row = db.execute("SELECT balance FROM accounts WHERE user_id = ?",
                         (user_id,)).fetchone()
        return row["balance"] if row else None


def charge(event):
    order_id = event["order_id"]
    amount = event["amount"]
    if type(amount) is not int or not 0 < amount <= 2**63 - 1:
        raise ValueError("Некорректная сумма платежа")
    if not isinstance(event["user_id"], str) or not event["user_id"]:
        raise ValueError("Некорректный user_id")
    with transaction() as db:
        # Только первая доставка заказа получает право списать деньги.
        receipt = db.execute("""
            INSERT INTO inbox(order_id) VALUES (?) ON CONFLICT DO NOTHING
        """, (order_id,))
        if receipt.rowcount == 0:
            return

        debit = db.execute("""
            UPDATE accounts SET balance = balance - :amount
            WHERE user_id = :user_id AND balance >= :amount
        """, event)
        enqueue(db, {"order_id": order_id, "paid": debit.rowcount == 1})
