"""Unit tests for ElectricalMarginAuditor."""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from eda_router_agent.auditor import ElectricalMarginAuditor

CASES_DIR = Path(__file__).resolve().parents[1] / "benchmarks" / "cases"


class TestElectricalMarginAuditor(unittest.TestCase):
    """Verify pass/fail behavior across normal and fault-injected circuits."""

    def setUp(self) -> None:
        self.auditor = ElectricalMarginAuditor()

    def test_sv7_powerguard_passes(self) -> None:
        data = json.loads((CASES_DIR / "tc01_sv7_powerguard.json").read_text(encoding="utf-8"))
        report = self.auditor.audit(data["circuit"])
        self.assertTrue(report.passed, msg=f"Unexpected violations: {report.violations}")
        self.assertEqual(report.score, 100.0)

    def test_fault_injection_detects_all_five_rules_and_repairs(self) -> None:
        data = json.loads((CASES_DIR / "tc04_fault_injection_eco.json").read_text(encoding="utf-8"))
        bad_report = self.auditor.audit(data["circuit"])
        self.assertFalse(bad_report.passed)
        rule_ids = {v.rule_id for v in bad_report.violations}
        self.assertTrue(set(data["expected_initial_violations"]).issubset(rule_ids))

        repaired_report = self.auditor.audit(data["repaired_circuit"])
        self.assertTrue(repaired_report.passed, msg=f"Repaired still failed: {repaired_report.violations}")
        self.assertEqual(repaired_report.score, 100.0)


if __name__ == "__main__":
    unittest.main()
