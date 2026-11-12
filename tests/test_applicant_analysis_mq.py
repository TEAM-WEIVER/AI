"""Opt-in real RabbitMQ integration using synthetic SQLite/model fixtures."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import unittest
import uuid
from unittest.mock import MagicMock, patch

from test_applicant_analysis import AnalysisFixture, ROOT, load_dispatcher


class MQRegression(AnalysisFixture):
    async def asyncSetUp(self):
        import aio_pika
        from mq.queue import configure_consumer_bindings
        from mq import producer
        prefix = "wei12.test." + uuid.uuid4().hex
        exchange_name, dlx_name = prefix + ".events", prefix + ".dlx"
        self.stack.enter_context(patch.object(producer, "EXCHANGE_NAME", exchange_name))
        self.connection = await aio_pika.connect_robust(os.environ["WEIVER_TEST_RABBITMQ_URL"])
        self.channel = await self.connection.channel(publisher_confirms=True)
        await self.channel.set_qos(prefetch_count=1)
        self.dlx = await self.channel.declare_exchange(dlx_name, aio_pika.ExchangeType.TOPIC, durable=True)
        self.dlq = await self.channel.declare_queue(prefix + ".dlq", durable=True)
        await self.dlq.bind(self.dlx, routing_key="#")
        self.exchange = await self.channel.declare_exchange(exchange_name, aio_pika.ExchangeType.TOPIC, durable=True)
        self.queue = await self.channel.declare_queue(prefix + ".queue", durable=True,
            arguments={"x-dead-letter-exchange": dlx_name})
        await self.queue.bind(self.exchange, routing_key="applicant.profile.changed")
        await configure_consumer_bindings(self.queue, self.exchange)
        self.responses = await self.channel.declare_queue(exclusive=True, auto_delete=True)
        await self.responses.bind(self.exchange, routing_key="applicant.analysis.completed")
        self.sync_responses = await self.channel.declare_queue(exclusive=True, auto_delete=True)
        await self.sync_responses.bind(self.exchange, routing_key="applicant.profile.sync.completed")
        self.dispatcher = load_dispatcher(real_mq=True)
        self.dispatcher.Embedding.model.encode = self.encoder
        with patch.dict(sys.modules, {"mq.handlers.dispatcher": self.dispatcher}):
            spec = importlib.util.spec_from_file_location("wei12_mq_consumer", ROOT / "mq/consumer.py")
            self.consumer = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.consumer)
        self.sessions = []

    async def asyncTearDown(self):
        await self.queue.delete(if_empty=False, if_unused=False)
        await self.dlq.delete(if_empty=False, if_unused=False)
        await self.exchange.delete(if_unused=False)
        await self.dlx.delete(if_unused=False)
        await self.connection.close()

    def session_factory(self):
        db = self.factory()
        db.close = MagicMock(wraps=db.close)
        self.sessions.append(db)
        return db

    async def publish_request(self, event=None):
        from mq.producer import publish_event
        await publish_event(self.channel, event or self.request(), "applicant.analysis.requested")
        return await self.queue.get(timeout=5)

    async def consume(self, message):
        await self.consumer.process_message(message, self.channel, self.session_factory)
        self.assertTrue(message.processed)
        for db in self.sessions:
            db.close.assert_called_once()

    async def response(self):
        from models.event_queue import EventParser
        message = await self.responses.get(timeout=5)
        result = EventParser.validate_json(message.body)
        await message.ack()
        return result

    async def assert_no_message(self, queue):
        self.assertIsNone(await queue.get(fail=False, timeout=1))

    async def test_request_to_completed_persists_before_reply_and_acks(self):
        await self.consume(await self.publish_request())
        reply = await self.response()
        self.assertEqual(reply.data.submission_version, 1)
        self.assertEqual(reply.correlation_id, "analysis-1")
        with self.factory() as db:
            self.assertEqual(db.query(self.models.ApplicantAnalysisState).one().completed_result,
                             reply.data.model_dump())
            self.assertEqual(db.query(self.models.PortfolioGroup).count(), 1)
            self.assertEqual(db.query(self.models.UserSkillKeyword).count(), 1)
        await self.assert_no_message(self.queue)
        await self.assert_no_message(self.dlq)
        await self.assert_no_message(self.sync_responses)

    async def test_duplicate_request_reuses_saved_result_and_never_redownloads(self):
        await self.consume(await self.publish_request())
        first = await self.response()
        self.extract.side_effect = AssertionError("Object deleted")
        await self.consume(await self.publish_request())
        second = await self.response()
        self.assertEqual(first.data, second.data)
        self.assertNotEqual(first.event_id, second.event_id)
        self.assertEqual(self.extract.call_count, 1)
        self.assertEqual(self.generator.forward.call_count, 1)

    async def test_broker_redelivery_is_processed_once(self):
        message = await self.publish_request()
        await message.reject(requeue=True)
        redelivered = await self.queue.get(timeout=5)
        self.assertTrue(redelivered.redelivered)
        await self.consume(redelivered)
        await self.response()
        self.assertEqual(self.extract.call_count, 1)
        await self.assert_no_message(self.queue)

    async def test_retired_profile_binding_is_removed(self):
        import aio_pika
        await self.exchange.publish(aio_pika.Message(body=b"synthetic retired flow"),
                                    routing_key="applicant.profile.changed", mandatory=False)
        await self.assert_no_message(self.queue)

    async def test_pdf_failure_completes_without_portfolio_and_without_dlq(self):
        from modules.portfolio import PortfolioProcessingError
        self.extract.side_effect = PortfolioProcessingError("Synthetic NoSuchKey")
        with self.assertLogs(self.analysis_service.logger, level="WARNING"):
            await self.consume(await self.publish_request())
        await self.response()
        with self.factory() as db:
            self.assertEqual(db.query(self.models.ApplicantAnalysisState).one().portfolio_status, "unavailable")
            self.assertIsNone(db.query(self.models.PortfolioGroup).one().file_key)
        await self.assert_no_message(self.dlq)

    async def test_invalid_old_id_only_payload_is_rejected_to_dlq(self):
        import aio_pika
        import json
        event = self.request().model_dump(mode="json")
        event["data"] = {"applicant_id": 42}
        body = json.dumps(event).encode()
        await self.exchange.publish(aio_pika.Message(body=body), routing_key="applicant.analysis.requested")
        await self.consume(await self.queue.get(timeout=5))
        rejected = await self.dlq.get(timeout=5)
        self.assertEqual(rejected.body, body)
        self.assertEqual(rejected.headers["x-death"][0]["reason"], "rejected")
        await rejected.ack()
        await self.assert_no_message(self.responses)
        self.extract.assert_not_called()

    async def test_existing_consumer_retry_reuses_checkpoint_after_transient_failure(self):
        result = self.generator.forward.return_value
        self.generator.forward.side_effect = [RuntimeError("Synthetic provider failure"), result]
        await self.consume(await self.publish_request())
        await self.response()
        self.assertEqual(self.generator.forward.call_count, 2)
        self.assertEqual(self.extract.call_count, 1)
        self.assertEqual(len(self.sessions), 2)
        await self.assert_no_message(self.dlq)

    async def test_existing_three_attempt_limit_rejects_persistent_model_failure(self):
        self.generator.forward.side_effect = RuntimeError("Synthetic provider outage")
        await self.consume(await self.publish_request())
        rejected = await self.dlq.get(timeout=5)
        await rejected.ack()
        self.assertEqual(self.generator.forward.call_count, 3)
        self.assertEqual(self.extract.call_count, 1)
        self.assertEqual(len(self.sessions), 3)
        with self.factory() as db:
            self.assertIsNone(db.query(self.models.ApplicantAnalysisState).one().completed_result)
        await self.assert_no_message(self.responses)


@unittest.skipUnless(os.getenv("WEIVER_TEST_RABBITMQ_URL"), "Set a dedicated test RabbitMQ URL")
class IsolatedMQRegression(unittest.TestCase):
    def test_real_rabbitmq_regressions(self):
        result = subprocess.run([sys.executable, str(Path(__file__).resolve())], cwd=ROOT,
            env=dict(os.environ, WEIVER_ANALYSIS_MQ_CHILD="1"), text=True, capture_output=True, timeout=90)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        print(result.stdout + result.stderr, end="")


def load_tests(loader, tests, pattern):
    cls = MQRegression if os.getenv("WEIVER_ANALYSIS_MQ_CHILD") == "1" else IsolatedMQRegression
    return loader.loadTestsFromTestCase(cls)


if __name__ == "__main__":
    unittest.main()
