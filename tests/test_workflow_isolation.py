#!/usr/bin/env python3
"""Guard the CI trust boundary and single-build package selections."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github/workflows"
CONFIG_PATHS = sorted(WORKFLOWS.glob("*.yml")) + sorted((ROOT / ".github/actions").glob("*/action.yml"))
CONFIG = "\n".join(path.read_text() for path in CONFIG_PATHS)


class WorkflowIsolationTest(unittest.TestCase):
	def test_no_persistent_ci_runner_or_shared_build_cache(self):
		self.assertNotRegex(CONFIG, r"(?m)^[^#\n]*\bself-hosted\b")
		self.assertNotRegex(CONFIG, r"(?m)^\s*(?:uses: actions/cache@|THIRD_PARTY_CACHE:)")
		self.assertNotIn(".sconsign.dblite", CONFIG)
		self.assertNotIn("pull_request_target:", CONFIG)

	def test_one_mobile_build_entrypoint(self):
		self.assertEqual(CONFIG.count("tools/build.sh --platforms ios,android,macos"), 1)
		build = (WORKFLOWS / "build.yml").read_text()
		self.assertIn("  workflow_call:", build)
		self.assertNotIn("  workflow_dispatch:", build)

	def test_each_mobile_selection_appears_once(self):
		packages = (WORKFLOWS / "packages.yml").read_text()
		selections = re.findall(r"^\s+modules: (\w+(?:,\w+)*)$", packages, re.M)
		singles = {"auth", "firestore", "storage", "database", "functions", "analytics", "remote_config", "crashlytics"}
		expected = {frozenset({module}) for module in singles} | {
			frozenset(singles),
			frozenset({"analytics", "remote_config", "crashlytics"}),
			frozenset({"auth", "firestore"}),
			frozenset({"auth", "database"}),
		}
		self.assertEqual({frozenset(modules.split(",")) for modules in selections}, expected)
		self.assertEqual(len(selections), len(expected))

	def test_manual_artifacts_are_main_only(self):
		packages = (WORKFLOWS / "packages.yml").read_text()
		self.assertIn("github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/main'", packages)
		self.assertIn("android_export_fixture:", packages)


if __name__ == "__main__":
	unittest.main()
