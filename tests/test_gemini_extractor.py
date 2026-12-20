from concurrent.futures import ThreadPoolExecutor
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

import httpx

from app.schemas.extraction import ContractExtraction, ExtractedField
from app.services.gemini_extractor import GeminiExtractor


class TestGeminiExtractor(unittest.TestCase):

    def test_permanent_error_is_not_retried(self):
        chunk = {"page_number": 1, "text": "Sample contract text"}
        ex = GeminiExtractor(min_interval=0.0, rpm_limit=0)
        ex.client = MagicMock()
        perm_err = RuntimeError("401 UNAUTHENTICATED: API key not valid")
        ex.client.models.generate_content.side_effect = perm_err

        sleeps = []
        with patch("app.services.gemini_extractor.time.sleep", side_effect=sleeps.append):
            with self.assertRaises(RuntimeError) as ctx:
                ex.extract_from_chunk(chunk)

        self.assertIs(ctx.exception, perm_err)
        self.assertEqual(ex.client.models.generate_content.call_count, 1)
        self.assertEqual(len(sleeps), 0)

    def test_temporary_errors_retry_with_increasing_backoff_and_raise_original(self):
        chunk = {"page_number": 1, "text": "Sample contract text"}
        ex = GeminiExtractor(min_interval=0.0, rpm_limit=0)
        ex.client = MagicMock()
        err3 = httpx.ReadTimeout("timed out")
        ex.client.models.generate_content.side_effect = [
            RuntimeError("429 RESOURCE_EXHAUSTED"),
            RuntimeError("503 UNAVAILABLE"),
            err3,
        ]

        sleeps = []
        with patch("app.services.gemini_extractor.time.sleep", side_effect=sleeps.append):
            with self.assertRaises(httpx.ReadTimeout) as ctx:
                ex.extract_from_chunk(chunk)

        self.assertIs(ctx.exception, err3)
        self.assertEqual(ex.client.models.generate_content.call_count, 3)
        self.assertEqual(len(sleeps), 2)
        self.assertGreater(sleeps[1], sleeps[0])

    def test_recovery_on_third_attempt(self):
        chunk = {"page_number": 1, "text": "Sample contract text"}
        ex = GeminiExtractor(min_interval=0.0, rpm_limit=0)
        ex.client = MagicMock()
        valid = ContractExtraction(
            parties=[ExtractedField(value="Acme Corp", evidence="Acme Corp")],
        )
        ex.client.models.generate_content.side_effect = [
            RuntimeError("429 RESOURCE_EXHAUSTED"),
            RuntimeError("503 UNAVAILABLE"),
            MagicMock(text=valid.model_dump_json()),
        ]

        sleeps = []
        with patch("app.services.gemini_extractor.time.sleep", side_effect=sleeps.append):
            result = ex.extract_from_chunk(chunk)

        self.assertEqual(result.parties[0].value, "Acme Corp")
        self.assertEqual(ex.client.models.generate_content.call_count, 3)
        self.assertEqual(len(sleeps), 2)

    def test_four_concurrent_threads_are_staggered(self):
        rl_ex = GeminiExtractor(min_interval=0.25, rpm_limit=12)
        barrier = threading.Barrier(4)
        times = []
        lock = threading.Lock()

        def hit(_):
            barrier.wait()
            rl_ex.wait_for_rate_limit()
            with lock:
                times.append(time.monotonic())

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(hit, range(4)))

        times.sort()
        gaps = [times[i + 1] - times[i] for i in range(3)]
        for gap in gaps:
            self.assertGreaterEqual(gap, 0.20)


if __name__ == "__main__":
    unittest.main()
