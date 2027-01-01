"""Regressions for the request boundary, including raw ASGI chunked bodies."""

import json
import unittest

from fastapi.testclient import TestClient

from repolens.api import AskBodyLimitMiddleware, MAX_ASK_BODY_BYTES, create_app
from repolens.index import SourceIndex, demo_root


class AskBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app(SourceIndex.build(demo_root()))

    def test_large_json_rejected_before_schema_validation(self):
        with TestClient(self.app) as client:
            # Valid question plus irrelevant padding: a field cap alone cannot bound this.
            r = client.post("/api/ask", json={"question": "What is MAX_RETRIES?", "padding": "x" * MAX_ASK_BODY_BYTES})
            self.assertEqual(r.status_code, 413)
            self.assertEqual(r.json(), {"detail": "Request body exceeds 8192 bytes"})
            self.assertEqual(client.get("/health").status_code, 200)

    def test_character_limit_and_schema(self):
        with TestClient(self.app) as client:
            self.assertEqual(client.post("/api/ask", json={"question": "   "}).status_code, 422)
            self.assertEqual(client.post("/api/ask", json={"question": " a "}).status_code, 422)
            self.assertEqual(client.post("/api/ask", json={"question": "retry", "unrelated": 1}).status_code, 422)
            self.assertEqual(client.post("/api/ask", json={"question": "x" * 501}).status_code, 422)
            # JSON escape sequences may expand a valid 500-character question.
            encoded = json.dumps({"question": "🙂" * 500}).encode()
            r = client.post("/api/ask", content=encoded, headers={"Content-Type": "application/json"})
            self.assertLessEqual(len(encoded), MAX_ASK_BODY_BYTES)
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["status"], "insufficient_evidence")
            r = client.post("/api/ask", json={"question": "  Where are maximum retries configured?  "})
            self.assertEqual(r.json()["status"], "evidence_found")


class StreamingBoundaryTests(unittest.IsolatedAsyncioTestCase):
    async def run_request(self, headers, messages):
        """Direct ASGI harness preserves chunk events and absent/malformed headers."""
        downstream, output = [], []
        reads = 0

        async def app(scope, receive, send):
            downstream.append(await receive())

        async def receive():
            nonlocal reads
            reads += 1
            if not messages:
                raise AssertionError("Unexpected receive")
            return messages.pop(0)

        async def send(message):
            output.append(message)

        scope = {"type": "http", "method": "POST",
                 "path": "/mounted/api/ask", "root_path": "/mounted",
                 "headers": headers}
        await AskBodyLimitMiddleware(app)(scope, receive, send)
        return downstream, output, reads

    async def test_exact_limit_multi_chunk_replayed_once(self):
        result, output, reads = await self.run_request([], [
            {"type": "http.request", "body": b"x" * 4096, "more_body": True},
            {"type": "http.request", "body": b"y" * 4096, "more_body": False},
        ])
        self.assertEqual(reads, 2)
        self.assertEqual(output, [])
        self.assertEqual(result, [{"type": "http.request",
                                   "body": b"x" * 4096 + b"y" * 4096,
                                   "more_body": False}])

    async def test_stream_without_length_and_with_false_small_length(self):
        for headers in ([], [(b"content-length", b"1")]):
            with self.subTest(headers=headers):
                result, output, reads = await self.run_request(headers, [
                    {"type": "http.request", "body": b"x" * MAX_ASK_BODY_BYTES, "more_body": True},
                    {"type": "http.request", "body": b"x", "more_body": True},
                ])
                self.assertEqual(result, [])
                self.assertEqual(output[0]["status"], 413)
                self.assertEqual(reads, 2)

    async def test_reject_declared_oversize_before_receiving(self):
        result, output, reads = await self.run_request(
            [(b"content-length", str(MAX_ASK_BODY_BYTES + 1).encode())], [])
        self.assertEqual(result, [])
        self.assertEqual(output[0]["status"], 413)
        self.assertEqual(reads, 0)

    async def test_bad_lengths_and_incomplete_requests(self):
        for headers in (
            [(b"content-length", b"-1")],
            [(b"content-length", b"no")],
            [(b"content-length", b"1"), (b"content-length", b"2")],
        ):
            with self.subTest(headers=headers):
                result, output, reads = await self.run_request(headers, [])
                self.assertEqual(result, [])
                self.assertEqual(output[0]["status"], 400)
                self.assertEqual(reads, 0)
        result, output, reads = await self.run_request(
            [(b"content-length", b"2")], [{"type": "http.request", "body": b"x"}])
        self.assertEqual(result, [])
        self.assertEqual(output[0]["status"], 400)
        result, output, reads = await self.run_request([], [
            {"type": "http.request", "body": b"x", "more_body": True},
            {"type": "http.disconnect"},
        ])
        self.assertEqual(result, [])
        self.assertEqual(output, [])
