"""Small deterministic regression corpus, not a general reasoning benchmark."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from repolens.index import SourceIndex, demo_root


CASES = (
    ("Where are maximum retries configured?", "parcel/retry.py", "MAX_RETRIES = 3"),
    ("How is express delivery fee calculated?", "parcel/pricing.py", "EXPRESS_SURCHARGE_CENTS"),
    ("Which response statuses are retryable?", "parcel/retry.py", "429, 500, 502, 503, 504"),
    ("What is the initial delay in seconds?", "parcel/retry.py", "INITIAL_DELAY_SECONDS = 0.25"),
    ("How is the parcel weight rounded?", "parcel/pricing.py", "math.ceil(weight_kg)"),
    ("What happens when the region is unknown?", "parcel/routing.py", "Unknown delivery region"),
    ("Which depot serves north?", "parcel/routing.py", '"north": "cedar"'),
    ("Does the service store customer information?", "README.md", "customer information are not stored"),
    ("What is the maximum parcel weight?", "parcel/pricing.py", "0 < weight_kg <= 30"),
    ("How does the pricing client handle transient failures?", "parcel/retry.py", "INITIAL_DELAY_SECONDS * 2"),
)

UNSUPPORTED = (
    "What is the database encryption algorithm?",
    "How is OAuth authentication validated?",
    "Where is the Redis cache configured?",
    "What is the Kubernetes autoscaling policy?",
    "How are credit card refunds processed?",
)


class RetrievalEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.index = SourceIndex.build(demo_root())

    def test_supported_questions_have_expected_evidence_in_top_three(self):
        for question, path, expected_quote in CASES:
            with self.subTest(question=question):
                citations = self.index.search(question, 3)
                self.assertTrue(any(c.path == path and expected_quote in c.quote for c in citations),
                                [(c.path, c.start_line, c.end_line) for c in citations])
                self.assertTrue(all(self.index.validate(c) for c in citations))

    def test_out_of_domain_questions_abstain(self):
        for question in UNSUPPORTED:
            with self.subTest(question=question):
                self.assertEqual(self.index.search(question), [])

    def test_path_terms_cannot_manufacture_evidence(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "parcel").mkdir()
            (root / "parcel" / "weight.py").write_text("MAX_RETRIES = 3\n")
            (root / "pricing.py").write_text("if not 0 < weight_kg <= 30:\n    raise ValueError('Parcel weight out of range')\n")
            index = SourceIndex.build(root)
            self.assertEqual([c.path for c in index.search("maximum parcel weight")], ["pricing.py"])

    def test_concurrent_searches_are_deterministic(self):
        questions = [q for q, _, _ in CASES] + list(UNSUPPORTED)
        expected = [self.index.search(q) for q in questions]
        with ThreadPoolExecutor(max_workers=4) as executor:
            observed = list(executor.map(self.index.search, questions * 3))
        self.assertEqual(observed, expected * 3)
