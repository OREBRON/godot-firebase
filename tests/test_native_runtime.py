#!/usr/bin/env python3
"""Run production Firebase C++ conversion, guards and callbacks in Linux x86_64 Godot.

From the repo root, with the pinned godot-cpp checkout in third_party/godot-cpp:
    FIREBASE_CPP_SDK=/path/to/firebase_cpp_sdk GODOT=/path/to/godot python3 tests/test_native_runtime.py

FIREBASE_CPP_SDK defaults to third_party/firebase_cpp_sdk. Use the pinned SDK
headers and Linux x86_64 libraries. SCONS optionally overrides the pinned uvx
invocation. The temporary project exercises conversion and callback delivery without an App.
"""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/native"


def main():
    pins = dict(re.findall(r"^([A-Z_]+)=(.+)$", (ROOT / "tools/versions.env").read_text(), re.M))
    scons = os.environ.get("SCONS")
    build = [scons] if scons else ["uvx", "--from", f"scons=={pins['SCONS_VERSION']}", "scons"]
    subprocess.run(
        [*build, "-f", "tests/fixtures/native/SConstruct", "-j", str(min(os.cpu_count() or 1, 8))],
        cwd=ROOT, check=True, timeout=600,
    )
    godot = os.environ.get("GODOT", "godot")
    if os.sep in godot:
        godot = str(Path(godot).resolve())
    with tempfile.TemporaryDirectory(prefix="firebase-native-test-") as directory:
        project = Path(directory)
        (project / "project.godot").write_text('config_version=5\n[application]\nconfig/name="Firebase Native Test"\n')
        shutil.copytree(
            ROOT / "addons/firebase", project / "addons/firebase",
            ignore=shutil.ignore_patterns("bin", "*.gdextension", "*.gdextension.uid"),
        )
        shutil.copy2(ROOT / "tests/firebase_test.gd", project)
        shutil.copy2(ROOT / "build/native-tests/libfirebase_test.so", project)
        for name in ("fixture.gdextension", "test_native_runtime.gd"):
            shutil.copy2(FIXTURE / name, project)

        # Pre-register the extension so the editor loads it during startup,
        # before importing scripts that reference its scene-level classes.
        cache = project / ".godot"
        cache.mkdir()
        (cache / "extension_list.cfg").write_text("res://fixture.gdextension\n")
        for args in (["--import"], ["--script", "res://test_native_runtime.gd"]):
            result = subprocess.run(
                [godot, "--headless", *args], cwd=project,
                text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60,
            )
            print(result.stdout, end="")
            if result.returncode or "SCRIPT ERROR" in result.stdout or "ERROR:" in result.stdout:
                print(f"Failed Godot {args[0]} (exit {result.returncode})")
                return 1
        return 0 if "test_native_runtime.gd: ok" in result.stdout else 1


if __name__ == "__main__":
    raise SystemExit(main())
