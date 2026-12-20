import json
import os
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from database import publish_one, transaction
from orders import service as orders
from payments import service as payments
from worker import consume


def events():
    with transaction() as db:
        return [json.loads(row["body"]) for row in db.execute("SELECT body FROM outbox ORDER BY id")]


class MarketTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, DB_PATH=folder.name + "/payments.db")
        env.start()
        self.addCleanup(env.stop)
        self.orders_path = folder.name + "/orders.db"
        payments.init_db()
        payments.create("alice")
        payments.deposit("alice", 100)
        self.event = {"order_id": "1", "user_id": "alice", "amount": 70}

    def test_parallel_start(self):
        with patch.dict(os.environ, DB_PATH=self.orders_path):
            with ThreadPoolExecutor(2) as pool:
                jobs = [pool.submit(orders.init_db) for _ in range(2)]
                for job in jobs:
                    job.result()
            self.assertEqual(orders.list_orders("alice"), [])

    def test_publish_retry(self):
        payments.charge(self.event)
        publish = Mock(side_effect=[ConnectionError, None])
        with self.assertRaises(ConnectionError):
            publish_one(publish)
        self.assertEqual(events(), [{"order_id": "1", "paid": True}])
        self.assertTrue(publish_one(publish))
        self.assertEqual(publish.call_args_list[0], publish.call_args_list[1])
        self.assertFalse(publish_one(publish))
        self.assertEqual(events(), [])

    def test_cancelled_order_stays_cancelled(self):
        with patch.dict(os.environ, DB_PATH=self.orders_path):
            orders.init_db()
            order_id = orders.create("alice", 200, "")["id"]
            orders.apply_result({"order_id": order_id, "paid": False})
            orders.apply_result({"order_id": order_id, "paid": True})
            self.assertEqual(orders.status("alice", order_id), "CANCELLED")

    def test_invalid_messages(self):
        channel = Mock()
        method = Mock(delivery_tag=1)
        with self.assertLogs(level="ERROR"):
            for body in [b"bad json", b"{}", json.dumps(dict(self.event, amount=-1))]:
                consume(channel, method, body, payments.charge)
        self.assertEqual(channel.basic_reject.call_count, 3)
        channel.basic_reject.assert_called_with(delivery_tag=1, requeue=False)
        channel.basic_ack.assert_not_called()
        self.assertEqual(payments.balance("alice"), 100)
        self.assertEqual(events(), [])

    def test_ack_only_after_commit(self):
        channel = Mock()
        method = Mock(delivery_tag=1)
        body = json.dumps(self.event)
        with patch.object(payments, "enqueue", side_effect=sqlite3.OperationalError):
            with self.assertRaises(sqlite3.OperationalError):
                consume(channel, method, body, payments.charge)
        channel.basic_ack.assert_not_called()
        channel.basic_reject.assert_not_called()
        consume(channel, method, body, payments.charge)
        channel.basic_ack.assert_called_once_with(delivery_tag=1)
        self.assertEqual(payments.balance("alice"), 30)

    def test_round_trip(self):
        with patch.dict(os.environ, DB_PATH=self.orders_path):
            orders.init_db()
            order = orders.create("alice", 70, "Кружка")
            self.assertEqual(order["status"], "NEW")
            self.assertEqual(orders.list_orders("alice")[0]["description"], "Кружка")
            self.assertEqual(orders.list_orders("bob"), [])
            self.assertIsNone(orders.status("bob", order["id"]))
            request, = events()

        payments.charge(request)
        result, = events()
        self.assertEqual(payments.balance("alice"), 30)
        with patch.dict(os.environ, DB_PATH=self.orders_path):
            orders.apply_result(result)
            orders.apply_result(result)
            self.assertEqual(orders.status("alice", order["id"]), "FINISHED")

    def test_account_unique(self):
        self.assertFalse(payments.create("alice"))
        self.assertEqual(payments.balance("alice"), 100)
        self.assertIsNone(payments.deposit("bob", 10))

    def test_declined_payment_cannot_be_retried_after_deposit(self):
        payments.charge(dict(self.event, user_id="bob"))
        payments.charge(dict(self.event, order_id="2", amount=101))
        payments.deposit("alice", 50)
        payments.charge(dict(self.event, order_id="2", amount=101))
        self.assertEqual(payments.balance("alice"), 150)
        self.assertEqual(events(), [{"order_id": "1", "paid": False},
                                    {"order_id": "2", "paid": False}])

    def test_parallel_duplicates(self):
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(payments.charge, [dict(self.event, amount=5)] * 20))
        self.assertEqual(payments.balance("alice"), 95)
        self.assertEqual(events(), [{"order_id": "1", "paid": True}])

    def test_parallel_orders(self):
        requests = [dict(self.event, order_id=str(i), amount=30) for i in range(10)]
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(payments.charge, requests))
        self.assertEqual(payments.balance("alice"), 10)
        self.assertEqual(len(events()), 10)
        self.assertEqual(sum(event["paid"] for event in events()), 3)

    def test_parallel_deposits_and_debit(self):
        with ThreadPoolExecutor(8) as pool:
            jobs = [pool.submit(payments.deposit, "alice", 5) for _ in range(20)]
            jobs.append(pool.submit(payments.charge, self.event))
            for job in jobs:
                job.result()
        self.assertEqual(payments.balance("alice"), 130)

    def test_payment_rollback(self):
        with patch.object(payments, "enqueue", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                payments.charge(self.event)
        self.assertEqual(payments.balance("alice"), 100)
        self.assertEqual(events(), [])
        payments.charge(self.event)
        self.assertEqual(payments.balance("alice"), 30)

    def test_order_rollback(self):
        with patch.dict(os.environ, DB_PATH=self.orders_path):
            orders.init_db()
            with patch.object(orders, "enqueue", side_effect=RuntimeError):
                with self.assertRaises(RuntimeError):
                    orders.create("alice", 70, "")
            self.assertEqual(orders.list_orders("alice"), [])
            self.assertEqual(events(), [])
