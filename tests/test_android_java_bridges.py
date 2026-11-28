#!/usr/bin/env python3
"""Compile and execute the production Android Java bridges on a host JDK."""

import platform
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/android_java"
sys.dont_write_bytecode = True
sys.path.insert(0, str(FIXTURE))
from sdk_doubles import SOURCES


def run(*args):
    return subprocess.run(args, check=True, timeout=60)


def main():
    host = platform.system()
    jdk_os = {"Linux": "linux", "Darwin": "darwin"}.get(host)
    if jdk_os is None:
        sys.exit(f"Unsupported host for the bridge fixture: {host}")
    for tool in ("java", "javac", "cc"):
        if not shutil.which(tool):
            sys.exit(f"Android Java bridge tests need {tool} on PATH")
    java = subprocess.run(["java", "-XshowSettings:properties", "-version"], check=True,
                          capture_output=True, text=True, timeout=20)
    java_home = Path(re.search(r"^\s*java\.home = (.+)$", java.stderr, re.M).group(1))
    jni_headers = java_home / "include"

    with tempfile.TemporaryDirectory(prefix="android-java-bridges-") as directory:
        stage = Path(directory)
        doubles = []
        for qualified_name, source in SOURCES.items():
            *namespace, name = qualified_name.split(".")
            path = stage.joinpath(*namespace, name + ".java")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"package {'.'.join(namespace)};\n\n{source}\n", encoding="utf-8")
            doubles.append(path)
        bridge_dir = ROOT / "android/src/org/godotengine/godotfirebase"
        classes = stage / "classes"
        run("javac", "-encoding", "UTF-8", "--release", "17", "-d", classes,
            *doubles, FIXTURE / "BridgeBehavior.java", bridge_dir / "FirebaseAuthBridge.java",
            bridge_dir / "FirebaseCrashlyticsBridge.java")
        # Load a JNI callback sink while leaving the production Java sources unchanged.
        library = stage / ("callbacks.dylib" if host == "Darwin" else "callbacks.so")
        run("cc", "-dynamiclib" if host == "Darwin" else "-shared", "-fPIC",
            "-I", jni_headers, "-I", jni_headers / jdk_os,
            FIXTURE / "BridgeCallbacks.c", "-o", library)
        run("java", "--enable-native-access=ALL-UNNAMED", "-cp", classes, "BridgeBehavior", library)


if __name__ == "__main__":
    main()
