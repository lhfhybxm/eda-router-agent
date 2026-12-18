"""Unit tests for SV7 PowerGuard generator spec and circuit audit integration."""

from __future__ import annotations

import re
import unittest

from eda_router_agent.auditor import ElectricalMarginAuditor
from eda_router_agent.eda_generator import (
    SV7_COMPONENTS,
    SV7_PCB_BOARD_MIL,
    SV7_PCB_PLACEMENT,
    SV7_PIN_CONNECTIONS,
    build_sv7_auditor_circuit,
    serialize_sv7_components,
)


class TestSV7GeneratorSpec(unittest.TestCase):
    """Validate SV7 BOM, coordinates, pin mappings, and electrical safety margin compliance."""

    def test_components_unique_and_valid_lcsc(self) -> None:
        designators = [c.designator for c in SV7_COMPONENTS]
        self.assertEqual(len(designators), 18)
        self.assertEqual(len(set(designators)), 18)
        for c in SV7_COMPONENTS:
            self.assertRegex(c.lcsc_id, r"^C\d+$")
            # Ensure every component stays within A4 sheet bounds and above bottom-right title block.
            self.assertGreaterEqual(c.x, 40)
            self.assertLessEqual(c.x, 1130)
            self.assertGreaterEqual(c.y, 250)
            self.assertLessEqual(c.y, 790)

    def test_pin_connections_reference_known_components(self) -> None:
        known = {c.designator for c in SV7_COMPONENTS}
        self.assertEqual(len(SV7_PIN_CONNECTIONS), 52)
        for conn in SV7_PIN_CONNECTIONS:
            self.assertIn(conn["designator"], known)
            self.assertTrue(conn["net"])

    def test_camel_case_serialization(self) -> None:
        payload = serialize_sv7_components()
        self.assertEqual(len(payload), 18)
        for item in payload:
            self.assertIn("lcscId", item)
            self.assertNotIn("lcsc_id", item)
            self.assertTrue(re.match(r"^C\d+$", item["lcscId"]))

    def test_sv7_circuit_passes_electrical_margin_auditor(self) -> None:
        report = ElectricalMarginAuditor().audit(build_sv7_auditor_circuit())
        self.assertTrue(report.passed, msg=f"Audit failed: {report.violations}")
        self.assertEqual(report.score, 100.0)

    def test_pcb_placement_covers_all_components_within_outline(self) -> None:
        sch_designators = {c.designator for c in SV7_COMPONENTS}
        pcb_designators = [p.designator for p in SV7_PCB_PLACEMENT]
        self.assertEqual(len(pcb_designators), 18)
        self.assertEqual(set(pcb_designators), sch_designators)
        w, h = SV7_PCB_BOARD_MIL
        for p in SV7_PCB_PLACEMENT:
            self.assertGreater(p.x, 0)
            self.assertLess(p.x, w)
            self.assertLess(p.y, 0)
            self.assertGreater(p.y, -h)


if __name__ == "__main__":
    unittest.main()
