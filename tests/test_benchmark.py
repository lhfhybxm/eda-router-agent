"""Unit tests for multi-case benchmark runner."""

from __future__ import annotations

from pathlib import Path
import unittest
from unittest.mock import patch

from eda_router_agent.benchmark import format_markdown_report, run_benchmark
from eda_router_agent.router import EdgeCloudRouter

CASES_DIR = Path(__file__).resolve().parents[1] / "benchmarks" / "cases"


class TestBenchmarkRunner(unittest.TestCase):
    """Verify dry-run benchmark passes >=80% weighted completion and generates report."""

    def test_dry_run_benchmark_passes(self) -> None:
        router = EdgeCloudRouter(policy="hybrid")
        with patch.object(router, "_call_ollama", side_effect=ConnectionError("skip live ollama in unit test")):
            summary = run_benchmark(CASES_DIR, router, profile_name="hybrid-test", mode="dry-run")
        self.assertEqual(summary.total_cases, 4)
        self.assertEqual(summary.passed_cases, 4)
        self.assertGreaterEqual(summary.weighted_completion_rate, 0.80)
        md = format_markdown_report([summary])
        self.assertIn("TC-01", md)
        self.assertIn("100.0%", md)


if __name__ == "__main__":
    unittest.main()
