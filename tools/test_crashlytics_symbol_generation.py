#!/usr/bin/env python3
"""Check the Gradle symbol generation scope with two synthetic ELFs, offline.

Requires Linux (cc, readelf), Godot, Java 17, Android SDK 36, and Gradle 8.11.1
with the Android export's Gradle dependencies already cached.
"""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TASK = "generateCrashlyticsSymbolFileDebug"
UPLOAD = "uploadCrashlyticsSymbolFileDebug"
PROPERTY = "firebaseCrashlyticsUnstrippedNativeLibsDir"
PACKAGE = "org.example.symbolscope"
SELECTED_ID = "11" * 20
SIBLING_ID = "22" * 20


def run(*args, env=None):
    result = subprocess.run(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, timeout=120)
    if result.returncode:
        raise RuntimeError(result.stdout)
    return result.stdout


def prepare_game(workspace, godot):
    game = workspace / "game"
    (game / "src/main").mkdir(parents=True)
    config = workspace / "input.json"
    config.write_text(json.dumps({
        "project_info": {"project_number": "123456789", "project_id": "sdk-export-fixture"},
        "client": [{"client_info": {
            "mobilesdk_app_id": "1:123456789:android:0123456789abcdef",
            "android_client_info": {"package_name": PACKAGE},
        }, "api_key": [{"current_key": "synthetic-not-a-real-api-key"}]}],
        "configuration_version": "1",
    }))
    (game / "config.gradle").write_text(
        "ext.versions = [kotlinVersion: '2.1.21', androidGradlePlugin: '8.6.1']\n"
    )
    (game / "settings.gradle").write_text("""pluginManagement {
    apply from: 'config.gradle'
    plugins {
        id 'com.android.application' version versions.androidGradlePlugin
        id 'org.jetbrains.kotlin.android' version versions.kotlinVersion
    }
    repositories { google(); mavenCentral(); gradlePluginPortal() }
}
dependencyResolutionManagement { repositories { google(); mavenCentral() } }
rootProject.name = 'firebase-symbol-fixture'
""")
    (game / "build.gradle").write_text(f"""plugins {{ id 'com.android.application' }}
android {{
    namespace '{PACKAGE}'
    compileSdk 36
    defaultConfig {{ applicationId '{PACKAGE}'; minSdk 24 }}
}}
""")
    # Import only the scripts used by the fixture. It needs no native library or bridge AAR.
    fixture = workspace / "godot"
    fixture.mkdir()
    (fixture / "project.godot").write_text("config_version=5\n")
    script = "tests/fixtures/prepare_android_gradle.gd"
    for rel in (
        script,
        "addons/firebase/core/firebase_android_config.gd",
        "addons/firebase/export/firebase_android_gradle.gd",
        "addons/firebase/export/firebase_android_transaction.gd",
    ):
        target = fixture / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, target)
    run(godot, "--headless", "--editor", "--path", fixture, "--import")
    run(godot, "--headless", "--path", fixture, "--script", f"res://{script}", "--",
        game, config, PACKAGE, "crashlytics", "")
    return game


def generated_ids(directory):
    return sorted(re.search(r"^INFO CODE_ID ([0-9a-f]+)$", path.read_text(), re.M).group(1)
                  for path in directory.glob("*.sym"))


def verify_generation(workspace, gradle, godot):
    game = prepare_game(workspace, godot)
    shared = workspace / "shared symbols"
    shared.mkdir()
    source = workspace / "fixture.c"
    source.write_text("int fixture(void) { return 0; }\n")
    selected = shared / "libselected.so"
    for path, build_id in ((selected, SELECTED_ID), (shared / "libsibling.so", SIBLING_ID)):
        run("cc", "-shared", "-fPIC", "-g", f"-Wl,--build-id=0x{build_id}", source, "-o", path)

    gradle_version = re.search(r"^Gradle (.+)$", run(gradle, "--version"), re.M).group(1)
    classpath = (game / "build.gradle").read_text()
    plugin_version = re.search(r"firebase-crashlytics-gradle:([^']+)", classpath).group(1)
    log = run(gradle, "--offline", "--no-daemon", "--no-build-cache",
              "--console=plain", "--max-workers=2", "-p", game,
              "-PfirebaseCrashlyticsUploadEnabled=true", f"-P{PROPERTY}={shared}", TASK)
    baseline_dir = game / "build/crashlytics/debug/nativeSymbols"
    baseline = generated_ids(baseline_dir)
    if baseline != [SELECTED_ID, SIBLING_ID]:
        raise AssertionError(f"Expected both shared directory IDs, generated {baseline}\n{log}")

    # The real wrapper constructs the inputs. The shim substitutes the generation
    # task and inspects its output before the wrapper removes the temporary directory.
    shim = workspace / "generate-only"
    shim.write_text(f"""#!/usr/bin/env python3
import os
from pathlib import Path
import subprocess
import sys

args = sys.argv[1:]
if [arg for arg in args if arg.startswith("uploadCrashlytics")] != ["{UPLOAD}"]:
    sys.exit("Expected only the Android Debug symbol upload task")
args[args.index("{UPLOAD}")] = "{TASK}"
subprocess.run([os.environ["SYMBOL_TEST_GRADLE"], "--offline", "--console=plain",
                "--max-workers=2", *args], check=True)
option = "-P{PROPERTY}="
inputs = Path(next(arg.removeprefix(option) for arg in args if arg.startswith(option)))
output = inputs.parent / "output"
for sym in sorted(output.glob("*.sym")):
    for line in sym.read_text().splitlines():
        if line.startswith("INFO CODE_ID "):
            print(line)
""")
    shim.chmod(0o700)
    log = run(ROOT / "tools/upload_crashlytics_symbols.sh", "android",
              "--binary", selected, "--symbols", selected, "--readelf", "readelf",
              "--config", game / "google-services.json", "--gradle-project", game,
              "--variant", "Debug", "--upload-tool", shim,
              env={**os.environ, "SYMBOL_TEST_GRADLE": gradle})
    staged = re.findall(r"^INFO CODE_ID ([0-9a-f]+)$", log, re.M)
    if staged != [SELECTED_ID] or generated_ids(baseline_dir) != baseline:
        raise AssertionError(f"Expected only selected ID in the isolated output, got {staged}\n{log}")
    print(json.dumps({
        "gradle": gradle_version,
        "crashlytics_gradle_plugin": plugin_version,
        "selected_build_id": SELECTED_ID,
        "sibling_build_id": SIBLING_ID,
        "shared_directory_generated_ids": baseline,
        "isolated_directory_generated_ids": staged,
    }, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gradle", default=os.environ.get("GRADLE", "gradle"))
    parser.add_argument("--godot", default=os.environ.get("GODOT", "godot"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="crashlytics-symbol-generation-") as directory:
        verify_generation(Path(directory), args.gradle, args.godot)


if __name__ == "__main__":
    main()
