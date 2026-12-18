"""Unit tests for SV7 PowerGuard V2 generator spec, audit integration, and STL enclosures."""

from __future__ import annotations

from pathlib import Path
import re
import tempfile
import unittest

from eda_router_agent.auditor import ElectricalMarginAuditor
from eda_router_agent.eda_generator import (
    SV7_COMPONENTS,
    SV7_MOUNTING_HOLES_MIL,
    SV7_PCB_BOARD_MIL,
    SV7_PCB_PLACEMENT,
    SV7_PIN_CONNECTIONS,
    build_sv7_auditor_circuit,
    serialize_sv7_components,
)
from eda_router_agent.enclosure_gen import generate_sv7_enclosures


class TestSV7GeneratorSpec(unittest.TestCase):
    """Validate SV7 V2 BOM, CH552G ISP connections, PCB coordinates, and watertight STL enclosures."""

    def test_components_unique_and_valid_lcsc(self) -> None:
        designators = [c.designator for c in SV7_COMPONENTS]
        self.assertEqual(len(designators), 18)
        self.assertEqual(len(set(designators)), 18)
        by_ref = {c.designator: c for c in SV7_COMPONENTS}
        self.assertEqual(by_ref["U1"].lcsc_id, "C111292")  # CH552G USB-ISP MCU
        self.assertEqual(by_ref["LED1"].lcsc_id, "C2286")   # KT-0603R active 2.0V LED
        self.assertIn("SW2", by_ref)
        self.assertIn("R7", by_ref)
        for c in SV7_COMPONENTS:
            self.assertRegex(c.lcsc_id, r"^C\d+$")
            # Ensure every component stays within A4 sheet bounds and above bottom-right title block.
            self.assertGreaterEqual(c.x, 40)
            self.assertLessEqual(c.x, 1130)
            self.assertGreaterEqual(c.y, 250)
            self.assertLessEqual(c.y, 790)

    def test_pin_connections_v2_isp_and_switch_poles(self) -> None:
        known = {c.designator for c in SV7_COMPONENTS}
        self.assertEqual(len(SV7_PIN_CONNECTIONS), 61)
        by_key = {(c["designator"], c["pinNumber"]): c["net"] for c in SV7_PIN_CONNECTIONS}
        for conn in SV7_PIN_CONNECTIONS:
            self.assertIn(conn["designator"], known)
            self.assertTrue(conn["net"])

        # USB D+/D- wired from Type-C J1 to CH552G U1 for programmer-free ISP
        self.assertEqual(by_key[("J1", "A6")], "USB_DP")
        self.assertEqual(by_key[("U1", "12")], "USB_DP")
        self.assertEqual(by_key[("J1", "A7")], "USB_DM")
        self.assertEqual(by_key[("U1", "13")], "USB_DM")

        # Tactile switches TS-1187A-B-A-B must span opposite poles 1 and 3 (never shorted 1-2)
        self.assertEqual(by_key[("SW1", "1")], "MODE_SEL")
        self.assertEqual(by_key[("SW1", "3")], "GND")
        self.assertNotIn(("SW1", "2"), by_key)
        self.assertEqual(by_key[("SW2", "1")], "BOOT_PULLUP")
        self.assertEqual(by_key[("SW2", "3")], "USB_DP")
        self.assertNotIn(("SW2", "2"), by_key)

        # KT-0603R LED1: pin 1 = Anode, pin 2 = Cathode
        self.assertEqual(by_key[("LED1", "1")], "LED_ANODE")
        self.assertEqual(by_key[("LED1", "2")], "GND")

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

    def test_pcb_placement_and_mounting_holes_within_outline(self) -> None:
        sch_designators = {c.designator for c in SV7_COMPONENTS}
        pcb_designators = [p.designator for p in SV7_PCB_PLACEMENT]
        self.assertEqual(len(pcb_designators), 18)
        self.assertEqual(set(pcb_designators), sch_designators)
        w, h = SV7_PCB_BOARD_MIL
        self.assertEqual((w, h), (2165, 1417))
        for p in SV7_PCB_PLACEMENT:
            self.assertGreater(p.x, 0)
            self.assertLess(p.x, w)
            self.assertLess(p.y, 0)
            self.assertGreater(p.y, -h)
        self.assertEqual(len(SV7_MOUNTING_HOLES_MIL), 4)
        for hx, hy in SV7_MOUNTING_HOLES_MIL:
            self.assertGreater(hx, 80)
            self.assertLess(hx, w - 80)
            self.assertLess(hy, -80)
            self.assertGreater(hy, -(h - 80))

    def test_enclosure_stls_are_watertight_manifolds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            report = generate_sv7_enclosures(Path(tmp))
            self.assertTrue(report["allWatertightManifold"])
            self.assertTrue(report["allWithin100mmCube"])
            self.assertEqual(len(report["stlModels"]), 3)
            for item in report["stlModels"]:
                self.assertEqual(item["boundaryEdges"], 0)
                self.assertEqual(item["nonManifoldEdges"], 0)
                self.assertEqual(item["degenerateTriangles"], 0)
                self.assertGreater(item["signedVolumeMm3"], 0.0)


if __name__ == "__main__":
    unittest.main()
