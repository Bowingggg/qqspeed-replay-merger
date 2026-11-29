"""Lockfile / line-ending / tooling contract tests (no recordings required).

These tests pin the properties that make a fresh clone verifiable on Windows,
Linux and a GitHub ZIP download: text resources are hashed in canonical LF
form, binary resources stay byte-exact, and the documented commands match the
tools that actually exist.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_resources_module():
    spec = importlib.util.spec_from_file_location("tools_resources", ROOT / "tools" / "resources.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LockContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.resources = load_resources_module()
        cls.lock = json.loads((ROOT / "resource-lock.json").read_text(encoding="utf-8"))

    def test_text_entries_are_lf_locked(self):
        text_entries = [name for name, rec in self.lock.items() if rec.get("eol") == "lf"]
        self.assertIn("qqmerge/resources/asset_manifest.json", text_entries)
        self.assertIn("qqmerge/resources/official_game_maps.json", text_entries)
        self.assertIn("savmerge/data/item_classes.json", text_entries)

    def test_recordings_stay_byte_exact(self):
        for name in ("qqmerge/resources/native_double.sav.z", "qqmerge/resources/rose_reference.sav.z"):
            self.assertNotIn("eol", self.lock[name])

    def test_crlf_checkout_still_verifies(self):
        name = "qqmerge/resources/asset_manifest.json"
        rec = self.lock[name]
        raw = (ROOT / name).read_bytes()
        self.assertNotIn(b"\r\n", raw, "repository copy must be canonical LF")
        crlf = raw.replace(b"\n", b"\r\n")
        with tempfile.TemporaryDirectory() as td:
            copy = Path(td) / "asset_manifest.json"
            copy.write_bytes(crlf)
            self.assertEqual(self.resources.check(copy, rec), "OK")
            copy.write_bytes(raw)
            self.assertEqual(self.resources.check(copy, rec), "OK")
            copy.write_bytes(raw + b" ")
            self.assertEqual(self.resources.check(copy, rec), "SIZE_MISMATCH")

    def test_binary_is_not_normalised(self):
        record = {"bytes": 3, "sha256": hashlib.sha256(b"abc").hexdigest()}
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "blob.bin"
            path.write_bytes(b"abc")
            self.assertEqual(self.resources.check(path, record), "OK")
            path.write_bytes(b"ab\r\n")
            self.assertEqual(self.resources.check(path, record), "SIZE_MISMATCH")
            path.write_bytes(b"abd")
            self.assertEqual(self.resources.check(path, record), "HASH_MISMATCH")

    def test_gitattributes_force_lf_for_text(self):
        rules = (ROOT / ".gitattributes").read_text(encoding="utf-8")
        self.assertIn("* text=auto eol=lf", rules)
        self.assertIn("savmerge/codec/*.py -text", rules)

    def test_resource_tool_has_documented_actions(self):
        source = (ROOT / "tools" / "resources.py").read_text(encoding="utf-8")
        for action in ('"status"', '"verify"', '"install"', '"fetch"'):
            self.assertIn(action, source)
        # The repository must not ship a default download source for the two
        # recordings: they contain recording-embedded identity fields.
        self.assertNotIn("DEFAULT_PACK_URL", source)
        self.assertNotIn("releases/download", source)

    def test_fetch_requires_explicit_url(self):
        source = (ROOT / "tools" / "resources.py").read_text(encoding="utf-8")
        self.assertIn("if not args.url:", source)
        self.assertIn("does not publish the two fixed recordings", source)


class DocsBehaviourContractTests(unittest.TestCase):
    """Cheap drift guards: documented commands must match the real tooling."""

    @classmethod
    def setUpClass(cls):
        cls.readme = (ROOT / "README.md").read_text(encoding="utf-8")
        cls.agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        cls.maintain = (ROOT / "docs" / "MAINTAIN.md").read_text(encoding="utf-8")
        cls.bootstrap = (ROOT / "bootstrap.ps1").read_text(encoding="utf-8")

    def test_skipresources_is_real(self):
        self.assertIn("SkipResources", self.bootstrap)
        for doc in (self.readme, self.agents, self.maintain):
            self.assertIn("SkipResources", doc)

    def test_diagnose_requires_resources_in_docs(self):
        # The tool exits non-zero without resources; docs must not claim otherwise.
        self.assertIn("非零", self.readme)
        self.assertNotIn("--diagnose`、测试、结构检查仍然可用", self.readme)

    def test_venv_python_path_documented(self):
        self.assertIn(".venv\\Scripts\\python.exe", self.readme)
        self.assertIn(".venv\\Scripts\\python.exe", self.agents)

    def test_regress_scope_is_honest(self):
        self.assertIn("不要把它当成", self.agents)
        self.assertIn("专用测试", self.maintain)


if __name__ == "__main__":
    unittest.main()
