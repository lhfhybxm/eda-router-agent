"""Unit tests for EdgeCloudRouter."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from eda_router_agent.router import EdgeCloudRouter, TaskTier


class TestEdgeCloudRouter(unittest.TestCase):
    """Verify task classification and automatic fallback behavior."""

    def test_task_classification_tiers(self) -> None:
        router = EdgeCloudRouter(policy="hybrid")
        self.assertEqual(router.classify_task("cli_doctor"), TaskTier.DETERMINISTIC)
        self.assertEqual(router.classify_task("intent_classify", "short prompt"), TaskTier.EDGE_LOCAL)
        self.assertEqual(router.classify_task("topology_synthesis", "design SV7 board"), TaskTier.CLOUD_STRONG)

    def test_cloud_failure_falls_back_to_edge_local(self) -> None:
        router = EdgeCloudRouter(policy="hybrid", edge_model="qwen2.5vl:3b")
        with patch.object(router, "_call_ollama", return_value=("edge repaired response", 120, 45)):
            result = router.execute(
                task_type="fault_repair_plan",
                prompt="Fix SV7 isolation boundary",
                simulate_cloud_failure=True,
            )
        self.assertEqual(result.content, "edge repaired response")
        self.assertTrue(result.metrics.fallback_triggered)
        self.assertEqual(result.metrics.selected_tier, TaskTier.CLOUD_STRONG.value)
        self.assertEqual(result.metrics.executed_tier, TaskTier.EDGE_LOCAL.value)
        self.assertEqual(result.metrics.estimated_cost_usd, 0.0)

    def test_cloud_and_edge_failure_degrades_to_deterministic(self) -> None:
        router = EdgeCloudRouter(policy="hybrid")
        with patch.object(router, "_call_ollama", side_effect=ConnectionError("Ollama down")):
            result = router.execute(
                task_type="topology_synthesis",
                prompt="Design board",
                deterministic_fn=lambda: "[safe-degraded] template",
                simulate_cloud_failure=True,
            )
        self.assertEqual(result.content, "[safe-degraded] template")
        self.assertTrue(result.metrics.fallback_triggered)
        self.assertEqual(result.metrics.executed_tier, TaskTier.DETERMINISTIC.value)


if __name__ == "__main__":
    unittest.main()
