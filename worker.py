import json
import logging
import os
import time

from database import publish_one
from orders import service as orders
from payments import service as payments


def consume(channel, method, body, handle):
    try:
        event = json.loads(body)
        order_id = event.get("order_id") if isinstance(event, dict) else None
        if not isinstance(order_id, str) or not order_id:
            raise ValueError("Некорректный order_id")
        handle(event)
    except (ValueError, KeyError):
        # Повторная доставка не исправит повреждённое сообщение.
        logging.exception("Некорректное сообщение")
        channel.basic_reject(delivery_tag=method.delivery_tag, requeue=False)
        return
    channel.basic_ack(delivery_tag=method.delivery_tag)


def run(incoming, outgoing, handle):
    import pika

    params = pika.URLParameters(os.environ["AMQP_URL"])
    params.blocked_connection_timeout = 30
    connection = pika.BlockingConnection(params)
    try:
        channel = connection.channel()
        for queue in (incoming, outgoing):
            channel.queue_declare(queue=queue, durable=True)
        channel.confirm_delivery()

        def publish(body):
            channel.basic_publish(
                exchange="", routing_key=outgoing, body=body,
                properties=pika.BasicProperties(delivery_mode=2), mandatory=True,
            )

        while True:
            sent = publish_one(publish)
            method, _, body = channel.basic_get(queue=incoming, auto_ack=False)
            if method:
                consume(channel, method, body, handle)
            elif not sent:
                connection.sleep(0.1)
    finally:
        if connection.is_open:
            connection.close()


if __name__ == "__main__":
    service = os.environ["SERVICE"]
    if service == "orders":
        orders.init_db()
        routes = ("payment.results", "payment.requests", orders.apply_result)
    elif service == "payments":
        payments.init_db()
        routes = ("payment.requests", "payment.results", payments.charge)
    else:
        raise ValueError(f"Неизвестный сервис: {service}")

    while True:
        try:
            run(*routes)
        except Exception:
            logging.exception("Ошибка обработки, повтор через 2 секунды")
            time.sleep(2)
