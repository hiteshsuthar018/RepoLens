from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from fastapi.testclient import TestClient

from repolens.api import create_app
from repolens.index import SourceIndex, demo_root
from repolens.service import ask, select_agent_evidence


class RepoLensTests(unittest.TestCase):
    def setUp(self):
        self.index = SourceIndex.build(demo_root())

    def test_retry_query(self):
        result = ask(self.index, "Where are maximum retries configured?")
        self.assertEqual(result["status"], "evidence_found")
        self.assertTrue(any("MAX_RETRIES = 3" in x["quote"] for x in result["citations"]))

    def test_pricing_query(self):
        result = ask(self.index, "How is express delivery fee calculated?")
        self.assertEqual(result["status"], "evidence_found")
        self.assertTrue(any("EXPRESS_SURCHARGE_CENTS" in x["quote"] for x in result["citations"]))

    def test_insufficient_evidence(self):
        result = ask(self.index, "What is the database encryption algorithm?")
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["citations"], [])

    def test_independent_validation_and_agent_selection(self):
        q = "Where are maximum retries configured?"
        c = self.index.search(q, 5)[0]
        self.assertTrue(self.index.validate(c))
        self.assertFalse(self.index.validate(replace(c, quote="MAX_RETRIES = 9000")))
        self.assertEqual(select_agent_evidence(self.index, q, json.dumps([c.as_dict()]))["status"], "evidence_found")
        fake = replace(c, quote="fabricated").as_dict()
        self.assertEqual(select_agent_evidence(self.index, q, json.dumps([fake]))["status"], "insufficient_evidence")
        unrelated = self.index.read("parcel/routing.py", 1, 5)
        self.assertEqual(select_agent_evidence(self.index, q, json.dumps([unrelated.as_dict()]))["status"], "insufficient_evidence")
        self.assertEqual(select_agent_evidence(self.index, q, "not JSON")["status"], "insufficient_evidence")

    def test_traversal_and_span_bounds(self):
        for path in ("../README.md", "/etc/passwd", "parcel/../README.md", "parcel\\retry.py", ".env", "parcel/./retry.py"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.index.read(path, 1, 2)
        for start, end in ((0, 2), (4, 3), (1, 300)):
            with self.assertRaises(ValueError):
                self.index.read("parcel/retry.py", start, end)

    def test_scope_filters_and_snapshot(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            root = base / "allowed"
            root.mkdir()
            p = root / "notes.md"
            p.write_text("Original line\n")
            (base / "outside.txt").write_text("Never expose this")
            (root / "link.txt").symlink_to(base / "outside.txt")
            external = base / "external"
            external.mkdir()
            (external / "data.txt").write_text("Outside directory")
            (root / "shortcut").symlink_to(external, target_is_directory=True)
            (root / ".env").write_text("fixture: not a real credential")
            (root / "secrets.json").write_text("{}")
            (root / "payload.txt").write_text("x" * 70_000)
            (root / "binary.txt").write_bytes(b"abc\x00def")
            index = SourceIndex.build(root)
            self.assertEqual(set(index.sources), {"notes.md"})
            p.write_text("Changed")
            self.assertEqual(index.read("notes.md", 1, 1).quote, "Original line")

    def test_api(self):
        with TestClient(create_app(self.index)) as client:
            self.assertEqual(client.get("/health").json()["files"], 4)
            self.assertEqual(client.get("/").status_code, 200)
            self.assertEqual(client.get("/api/files").status_code, 200)
            reply = client.post("/api/ask", json={"question": "Where are maximum retries configured?"}).json()
            self.assertEqual(reply["status"], "evidence_found")
            self.assertTrue(reply["request_id"])
            c = reply["citations"][0]
            src = client.get("/api/source", params={"path": c["path"], "start": c["start_line"], "end": c["end_line"]})
            self.assertEqual(src.json(), c)
            self.assertEqual(client.get("/api/source", params={"path": "../secret.txt", "start": 1, "end": 4}).status_code, 404)
            self.assertEqual(client.post("/api/ask", json={"question": "x"*501}).status_code, 422)


if __name__ == "__main__":
    unittest.main()
