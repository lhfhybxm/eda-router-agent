"""Unit and live-probe tests for EasyEDACLIBridge."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from eda_router_agent.cli_bridge import EasyEDACLIBridge, parse_version_tuple


class TestEasyEDACLIBridge(unittest.TestCase):
    """Test version parsing and live JLCEDA Pro 4.1.x CLI detection."""

    def test_parse_version_tuple(self) -> None:
        ver, tup = parse_version_tuple("JLCEDA Pro 4.1.128.eafc08c8\nUsage:")
        self.assertEqual(ver, "4.1.128")
        self.assertEqual(tup, (4, 1, 128))

    def test_live_detect_doctor_and_doc_search(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            bridge = EasyEDACLIBridge(runs_dir=Path(tmpdir))
            info = bridge.detect()
            self.assertTrue(info.ok, msg=f"detect failed: {info}")
            self.assertTrue(info.version_ok, msg=f"version gate failed: {info.version}")
            self.assertEqual(info.distribution, "lceda-pro")

            doc_res = bridge.doctor()
            self.assertTrue(doc_res.ok, msg=f"doctor failed: {doc_res.raw}")
            self.assertIn("endpoint", doc_res.raw.get("value", {}))
            self.assertIsNotNone(doc_res.evidence_path)
            self.assertTrue(Path(doc_res.evidence_path).is_file())

            api_res = bridge.doc_api_search("SCH_SourcePrimitiveComponent")
            self.assertTrue(api_res.ok, msg=f"doc api search failed: {api_res.raw}")
            self.assertGreater(api_res.raw.get("value", {}).get("total", 0), 0)


if __name__ == "__main__":
    unittest.main()
