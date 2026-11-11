import asyncio
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import AsyncMock, Mock, call, patch


def load_connection_module():
    fastapi = types.ModuleType("fastapi")
    fastapi.FastAPI = object

    aio_pika = types.ModuleType("aio_pika")
    aio_pika.ExchangeType = types.SimpleNamespace(TOPIC="topic")
    aio_pika.connect_robust = AsyncMock()

    database = types.ModuleType("database")
    database.Base = types.SimpleNamespace(metadata=types.SimpleNamespace(create_all=Mock()))
    database.engine = object()
    database.SessionLocal = Mock()

    models = types.ModuleType("models")
    models.__path__ = []
    models.database = types.ModuleType("models.database")

    consumer = types.ModuleType("mq.consumer")
    consumer.process_message = AsyncMock()

    dependencies = {
        "fastapi": fastapi,
        "aio_pika": aio_pika,
        "database": database,
        "models": models,
        "models.database": models.database,
        "mq.consumer": consumer,
    }
    path = Path(__file__).resolve().parents[1] / "mq" / "connection.py"
    spec = importlib.util.spec_from_file_location("mq_connection_under_test", path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, dependencies):
        spec.loader.exec_module(module)
    return module


class RabbitTopologyTest(unittest.IsolatedAsyncioTestCase):
    async def test_lifespan_limits_dlq_bindings_and_preserves_consumer_topology(self):
        module = load_connection_module()
        dlx, exchange = object(), object()
        dlq = types.SimpleNamespace(bind=AsyncMock())
        queue = types.SimpleNamespace(bind=AsyncMock(), consume=AsyncMock(return_value="consumer-tag"))
        channel = types.SimpleNamespace(
            set_qos=AsyncMock(),
            declare_exchange=AsyncMock(side_effect=[dlx, exchange]),
            declare_queue=AsyncMock(side_effect=[dlq, queue]),
        )
        connection = types.SimpleNamespace(
            channel=AsyncMock(return_value=channel), close=AsyncMock()
        )
        module.aio_pika.connect_robust.return_value = connection
        app = types.SimpleNamespace(state=types.SimpleNamespace())

        async with module.lifespan(app):
            await asyncio.sleep(0)
            self.assertEqual(
                dlq.bind.await_args_list,
                [
                    call(dlx, routing_key="#.requested"),
                    call(dlx, routing_key="applicant.profile.changed"),
                ],
            )
            self.assertEqual(
                queue.bind.await_args_list,
                [call(exchange, routing_key=key) for key in module.BINDING_KEYS],
            )
            self.assertEqual(
                channel.declare_exchange.await_args_list,
                [
                    call(module.DLX_NAME, "topic", durable=True),
                    call(module.EXCHANGE_NAME, "topic", durable=True),
                ],
            )
            self.assertEqual(
                channel.declare_queue.await_args_list,
                [
                    call(module.AI_DLQ_NAME, durable=True),
                    call(
                        module.AI_QUEUE_NAME,
                        durable=True,
                        arguments={"x-dead-letter-exchange": module.DLX_NAME},
                    ),
                ],
            )
            connection.channel.assert_awaited_once_with(publisher_confirms=True)
            channel.set_qos.assert_awaited_once_with(prefetch_count=1)
            queue.consume.assert_awaited_once()
            self.assertIs(app.state.amqp_connection, connection)
            self.assertIs(app.state.amqp_channel, channel)

        connection.close.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
