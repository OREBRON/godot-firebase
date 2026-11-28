#!/usr/bin/env python3
"""Exercise Android symbol upload arguments with ELFs and a local Gradle stand-in."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class CrashlyticsSymbolUploadTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="crashlytics scope ")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.shared = self.root / "shared symbols"
        self.shared.mkdir()
        self.staging = self.root / "staging"
        self.staging.mkdir()
        self.selected = self.shared / "libselected.so"
        self.sibling = self.shared / "libsibling.so"
        for path, suffix in ((self.selected, "11"), (self.sibling, "22")):
            subprocess.run(
                ["cc", "-shared", "-fPIC", "-g", "-x", "c", f"-Wl,--build-id=0x{suffix * 20}", "-", "-o", path],
                input="int fixture(void) { return 0; }\n",
                text=True,
                check=True,
            )
        self.game = self.root / "game export"
        self.game.mkdir()
        self.config = self.game / "google-services.json"
        self.config.write_text("{}\n")
        self.record = self.root / "gradle.json"
        self.gradle = self.root / "gradlew"
        self.gradle.write_text("""#!/usr/bin/env python3
import hashlib
import json
import os
from pathlib import Path
import sys

option = '-PfirebaseCrashlyticsUnstrippedNativeLibsDir='
directory = Path(next(arg[len(option):] for arg in sys.argv[1:] if arg.startswith(option)))
# Simulate a replacement in the source tree after verification.
Path(os.environ['SOURCE']).write_bytes(b'replaced')
Path(os.environ['RECORD']).write_text(json.dumps({
    'directory': str(directory),
    'files': {entry.name: hashlib.sha256(entry.read_bytes()).hexdigest() for entry in directory.iterdir()},
    'tasks': [arg for arg in sys.argv[1:] if arg.startswith('uploadCrashlytics')],
}))
sys.exit(int(os.environ['GRADLE_STATUS']))
""")
        self.gradle.chmod(0o700)

    def upload(self, *, binary=None, symbols=None, gradle_status=0, extra=()):
        return subprocess.run(
            [ROOT / "tools/upload_crashlytics_symbols.sh", "android",
             "--binary", binary or self.selected, "--symbols", symbols or self.selected,
             "--config", self.config, "--gradle-project", self.game, "--variant", "Debug",
             "--readelf", "readelf", "--upload-tool", self.gradle, *extra],
            text=True,
            capture_output=True,
            env={**os.environ, "SOURCE": str(self.selected), "RECORD": str(self.record),
                 "TMPDIR": str(self.staging), "GRADLE_STATUS": str(gradle_status)},
        )

    def test_gradle_receives_only_the_verified_file_and_stage_is_cleaned(self):
        expected_contents = hashlib.sha256(self.selected.read_bytes()).hexdigest()
        result = self.upload()
        self.assertEqual(result.returncode, 0, result.stderr)
        received = json.loads(self.record.read_text())
        self.assertEqual(received["files"], {self.selected.name: expected_contents})
        self.assertEqual(received["tasks"], ["uploadCrashlyticsSymbolFileDebug"])
        self.assertFalse(Path(received["directory"]).exists())
        self.assertEqual(list(self.staging.iterdir()), [])

    def test_gradle_failure_keeps_exit_status_and_cleans_staging(self):
        result = self.upload(gradle_status=37)
        self.assertEqual(result.returncode, 37, result.stderr)
        received = json.loads(self.record.read_text())
        self.assertFalse(Path(received["directory"]).exists())
        self.assertEqual(list(self.staging.iterdir()), [])

    def test_mismatched_elf_is_rejected_before_gradle_runs(self):
        result = self.upload(symbols=self.sibling)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("build ID/architecture do not match", result.stderr)
        self.assertFalse(self.record.exists())
        self.assertEqual(list(self.staging.iterdir()), [])

    def test_matching_mapping_requests_both_upload_tasks(self):
        mapping = self.game / "build/outputs/mapping/debug/mapping.txt"
        mapping.parent.mkdir(parents=True)
        mapping.write_text("# synthetic R8 mapping\n")
        result = self.upload(extra=("--mapping", mapping))
        self.assertEqual(result.returncode, 0, result.stderr)
        received = json.loads(self.record.read_text())
        self.assertEqual(received["tasks"], ["uploadCrashlyticsSymbolFileDebug", "uploadCrashlyticsMappingFileDebug"])


if __name__ == "__main__":
    unittest.main()
