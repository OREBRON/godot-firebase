"""Development selection ZIP checks; these do not claim composable native artifacts."""
import configparser
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MODULES = ["auth", "firestore", "storage", "database", "functions", "analytics", "remote_config", "crashlytics"]


def smoke_package(package_path, api_only=False):
    """Import a built selection ZIP into a fresh desktop game and start its APIs."""
    godot = os.environ.get("GODOT", "godot")
    with tempfile.TemporaryDirectory() as directory:
        game = Path(directory)
        with zipfile.ZipFile(package_path) as archive:
            archive.extractall(game)
        if api_only:
            for descriptor in game.rglob("*.gdextension"):
                descriptor.unlink()
        (game / "project.godot").write_text('config_version=5\n[application]\nconfig/name="Firebase package smoke"\n')
        (game / "smoke.gd").write_text('''extends SceneTree
const API_ONLY := __API_ONLY__
func _initialize() -> void:
    _run.call_deferred()
func _run() -> void:
    if not API_ONLY and not GDExtensionManager.is_extension_loaded("res://addons/firebase/godot_firebase.gdextension"):
        push_error("packaged native GDExtension did not load")
        quit(1)
        return
    var firebase: Node = load("res://addons/firebase/core/firebase.gd").new()
    root.add_child(firebase)
    var selected := FileAccess.get_file_as_string("res://addons/firebase/bin/modules.txt").strip_edges().split(",")
    for module in firebase.MODULES:
        if selected.has(module):
            if firebase.get(module) == null or not firebase.is_available(module) or not firebase.is_mock(module):
                push_error("selected API failed desktop startup: " + module)
                quit(1)
                return
        elif firebase.get(module) != null:
            push_error("unselected API was installed: " + module)
            quit(1)
            return
    var calls := {"auth": ["sign_in_anonymously"], "firestore": ["set_doc", "smoke/doc", {"value": 1}], "database": ["set_value", "smoke", 1], "analytics": ["log_event", "smoke"], "remote_config": ["set_defaults", {"smoke": true}], "crashlytics": ["log_message", "smoke"]}
    for module in selected:
        if not calls.has(module):
            continue
        var arguments: Array = calls[module].duplicate()
        var method: String = arguments.pop_front()
        var task: RefCounted = firebase.get(module).callv(method, arguments)
        var result: Variant = await task.wait()
        if not result.ok:
            push_error("selected API request failed: " + module)
            quit(1)
            return
    print("packaged selection desktop smoke: ok (API-only)" if API_ONLY else "packaged selection desktop smoke: ok (native extension loaded)")
    quit(0)
'''.replace("__API_ONLY__", "true" if api_only else "false"))
        for args in [["--editor", "--quit"], ["--script", "res://smoke.gd"]]:
            result = subprocess.run([godot, "--headless", "--path", str(game), *args], capture_output=True, text=True, timeout=60)
            if result.returncode or "ERROR:" in result.stdout + result.stderr or "Failed to load script" in result.stdout + result.stderr:
                raise RuntimeError(result.stdout + result.stderr)
        if "packaged selection desktop smoke: ok" not in result.stdout:
            raise RuntimeError("Package smoke did not report completion: " + result.stdout + result.stderr)
        print(result.stdout.strip())


class DevelopmentPackageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "tools").mkdir()
        shutil.copy2(ROOT / "tools/package.sh", self.root / "tools/package.sh")
        self.addon = self.root / "addons/firebase"
        for module in MODULES:
            folder = self.addon / module
            folder.mkdir(parents=True)
            (folder / f"firebase_{module}.gd").write_text(f"# {module} API\n")
            (folder / f"firebase_{module}_mock.gd").write_text(f"# {module} mock\n")
        (self.addon / "core").mkdir()
        (self.addon / "core/firebase.gd").write_text("# shared Core\n")
        (self.addon / "bin").mkdir()
        (self.addon / "bin/native.so").write_bytes(b"fixture-selected-monolith")

    def package(self, modules):
        (self.addon / "bin/modules.txt").write_text(modules + "\n")
        result = subprocess.run(["bash", str(self.root / "tools/package.sh")], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        path = Path(result.stdout.strip().splitlines()[-1])
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
        return path.name, names

    def test_three_new_single_payloads(self):
        for module in MODULES[5:]:
            with self.subTest(module=module):
                name, files = self.package(module)
                self.assertEqual(name, f"godot-firebase-{module.replace('_', '-')}.zip")
                for candidate in MODULES:
                    self.assertEqual(f"addons/firebase/{candidate}/firebase_{candidate}.gd" in files, candidate == module)
                self.assertIn("addons/firebase/core/firebase.gd", files)
                self.assertIn("addons/firebase/bin/native.so", files)

    def test_combination_contains_only_selected_apis(self):
        _, files = self.package("auth,database,remote_config")
        for module in MODULES:
            self.assertEqual(f"addons/firebase/{module}/firebase_{module}_mock.gd" in files, module in ["auth", "database", "remote_config"])

    def test_only_full_selection_is_named_godot_firebase(self):
        full, files = self.package(",".join(MODULES))
        self.assertEqual(full, "godot-firebase.zip")
        self.assertTrue(all(f"addons/firebase/{module}/firebase_{module}.gd" in files for module in MODULES))
        five, files = self.package(",".join(MODULES[:5]))
        self.assertEqual(five, "godot-firebase-auth-firestore-storage-database-functions.zip")
        self.assertNotIn("addons/firebase/analytics/firebase_analytics.gd", files)

    def test_game_config_excluded_including_custom_names(self):
        (self.addon / "google-services.dev.json").write_text("invalid but sensitive filename")
        (self.addon / "core/GoogleService-Info.plist").write_text("invalid but sensitive filename")
        (self.addon / "game.json").write_text(json.dumps({"project_info": {"project_id": "game"}, "client": []}))
        (self.addon / "custom.plist").write_bytes(plistlib.dumps({"GOOGLE_APP_ID": "1:game:ios:id", "BUNDLE_ID": "test.game"}, fmt=plistlib.FMT_BINARY))
        (self.addon / "bin/Info.plist").write_bytes(plistlib.dumps({"CFBundleIdentifier": "native.resource"}))
        _, files = self.package("crashlytics")
        for relative in ["google-services.dev.json", "core/GoogleService-Info.plist", "game.json", "custom.plist"]:
            self.assertNotIn("addons/firebase/" + relative, files)
        self.assertIn("addons/firebase/bin/Info.plist", files)

    def test_license_and_notice_files_are_shipped(self):
        notices = ["LICENSE.md", "bin/NOTICE", "auth/THIRD_PARTY_NOTICES.txt"]
        for relative in notices:
            (self.addon / relative).write_text("notice text\n")
        _, files = self.package("auth")
        for relative in notices:
            self.assertIn("addons/firebase/" + relative, files)

    def test_upstream_notices_ship_unchanged_in_single_and_full_packages(self):
        addon = ROOT / "addons/firebase"
        index = addon / "THIRD_PARTY_NOTICES.md"
        self.assertTrue(index.is_file(), "The addon must ship a third-party notice index")
        notices = list((addon / "third_party_notices").glob("*/*"))
        self.assertTrue(notices, "The addon must ship the upstream notice texts")
        for source in [index, *notices]:
            destination = self.addon / source.relative_to(addon)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)

        for selection in ("auth", ",".join(MODULES)):
            with self.subTest(selection=selection):
                name, _ = self.package(selection)
                with zipfile.ZipFile(self.root / "build/dist" / name) as archive:
                    for source in [index, *notices]:
                        member = "addons/firebase/" + source.relative_to(addon).as_posix()
                        self.assertEqual(archive.read(member), source.read_bytes(), member)

    def test_files_outside_allowlist_fail_the_package(self):
        (self.addon / "bin/modules.txt").write_text("auth\n")
        bom_config = b"\xef\xbb\xbf" + json.dumps({"project_info": {}, "client": []}).encode()
        for relative, content in [("google-services.json.bak", b"{}"), ("core/game.json", bom_config),
                                  ("release.jks", b"key"), ("bin/upload.keystore", b"key"), ("core/cert.p12", b"key"),
                                  (".env", b"TOKEN=x"), ("bin/game.mobileprovision", b"profile"), ("auth/notes.txt", b"x"),
                                  ("LICENSE.bak", b"x")]:
            with self.subTest(file=relative):
                path = self.addon / relative
                path.write_bytes(content)
                result = subprocess.run(["bash", str(self.root / "tools/package.sh")], capture_output=True, text=True)
                path.unlink()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(relative, result.stderr)
                self.assertFalse(list((self.root / "build/dist").glob("*.zip")))

    def test_invalid_selection_rejected(self):
        for selection in ["", "auth,auth", "auth,unknown", "../core", "auth,,database"]:
            with self.subTest(selection=selection):
                (self.addon / "bin/modules.txt").write_text(selection)
                result = subprocess.run(["bash", str(self.root / "tools/package.sh")], capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)


class BuildSelectionTests(unittest.TestCase):
    """Runs the real tools/build.sh with a stand-in SCons that writes placeholder Android libraries."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "tools").mkdir()
        for name in ["build.sh", "versions.env"]:
            shutil.copy2(ROOT / "tools" / name, self.root / "tools" / name)
        (self.root / "tools/build_android_aar.sh").write_text("")
        for module in MODULES:
            api = self.root / "addons/firebase" / module / f"firebase_{module}.gd"
            api.parent.mkdir(parents=True)
            api.write_text(f"# {module} API\n")
        self.selection = self.root / "addons/firebase/bin/modules.txt"
        self.selection.parent.mkdir()
        self.selection.write_text("auth,firestore\n")
        self.scons = self.root / "scons.sh"
        self.scons.write_text('''for arg; do [[ $arg != target=* ]] || target=${arg#target=}; done
mkdir -p build/android
echo placeholder > "build/android/libgodot_firebase.android.$target.so"
''')

    def build(self, *args):
        return subprocess.run(["bash", "tools/build.sh", *args], cwd=self.root,
            env={**os.environ, "SCONS": f"bash {self.scons}"}, capture_output=True, text=True)

    def test_invalid_selection_fails_before_anything_is_built_or_written(self):
        for platforms, modules in [("andriod", "auth"), ("", "auth"), ("android,", "auth"), ("android, macos", "auth"),
                                   ("android", "auth, firestore"), ("android", ""), ("android", "auth,unknown"),
                                   ("android", "auth,auth"), ("android", "auth,,firestore"), ("android", "../core")]:
            with self.subTest(platforms=platforms, modules=modules):
                result = self.build("--platforms", platforms, "--modules", modules)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertTrue(result.stderr.strip())
                self.assertEqual(self.selection.read_text(), "auth,firestore\n")
                self.assertFalse((self.root / "build").exists())

    def test_valid_selection_is_built_and_recorded(self):
        result = self.build("--platforms", "android", "--modules", "storage,remote_config")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.selection.read_text(), "storage,remote_config\n")
        for target in ["template_debug", "template_release"]:
            self.assertTrue((self.root / f"addons/firebase/bin/android/libgodot_firebase.android.{target}.so").is_file())


class ReleasePreconditionTests(unittest.TestCase):
    """Runs the real tools/release.sh in a tagged fixture repo whose tag is pushed to a local origin,
    with stand-in tools; a stand-in git-lfs stops it at the first step after the checks."""
    MACOS_STUBS = ["addons/firebase/bin/macos/libgodot_firebase.macos.arm64.dylib",
                   "addons/firebase/bin/macos/libgodot_firebase.macos.x86_64.dylib"]
    OTHER_FILES = ["addons/firebase/bin/linux/libgodot_firebase.linux.x86_64.so", "src/desktop/godot_firebase_stub.c"]

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        temp = Path(self.temp.name)
        self.root = temp / "repo"
        (self.root / "tools").mkdir(parents=True)
        for name in ["release.sh", "versions.env"]:
            shutil.copy2(ROOT / "tools" / name, self.root / "tools" / name)
        for relative in [*self.MACOS_STUBS, *self.OTHER_FILES]:
            (self.root / relative).parent.mkdir(parents=True, exist_ok=True)
            (self.root / relative).write_text("committed\n")
        (self.root / "addons/firebase/plugin.cfg").write_text('version="1.2.3"\n')
        for args in [["init", "-q"], ["add", "."], ["commit", "-qm", "fixture"], ["tag", "v1.2.3"],
                     ["init", "-q", "--bare", str(temp / "origin.git")], ["remote", "add", "origin", str(temp / "origin.git")],
                     ["push", "-q", "origin", "v1.2.3"]]:
            self.git(*args)
        pins = dict(re.findall(r"^(\w+)=(.*)$", (ROOT / "tools/versions.env").read_text(), re.M))
        sdk = temp / "android-sdk"
        self.android_jar = sdk / f"platforms/android-{pins['ANDROID_PLATFORM_VERSION']}/android.jar"
        self.android_jar.parent.mkdir(parents=True)
        self.android_jar.write_text("")
        self.ndk = sdk / "ndk" / pins["ANDROID_NDK_VERSION"]
        self.ndk.mkdir(parents=True)
        self.stubs = temp / "bin"
        self.stubs.mkdir()
        # Only these and the stubs are on PATH, so an installed gh, pod or uvx cannot stand in for a stub.
        for tool in ["bash", "cut", "dirname", "git", "rm", "sed"]:
            (self.stubs / tool).symlink_to(shutil.which(tool))
        # No published release yet; git lfs pull is the first step after the checks.
        for name, body in {"gh": "echo 'release not found' >&2; exit 1", "git-lfs": "echo checks passed; exit 42",
                           "javac": "", "pod": "", "uvx": ""}.items():
            self.stub(name, body)
        env = {key: value for key, value in os.environ.items() if key not in {"ANDROID_SDK_ROOT", "NDK_VERSION", "SCONS"}}
        self.env = {**env, "PATH": str(self.stubs), "ANDROID_HOME": str(sdk)}

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid",
                        "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args],
                       cwd=self.root, check=True, capture_output=True)

    def stub(self, name, body):
        (self.stubs / name).write_text("#!/usr/bin/env bash\n" + body + "\n")
        (self.stubs / name).chmod(0o755)

    def release(self):
        return subprocess.run(["bash", "tools/release.sh", "v1.2.3"], cwd=self.root, env=self.env, capture_output=True, text=True)

    def assert_stops_before_build(self, result, message):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(message, result.stderr)
        self.assertNotIn("checks passed", result.stdout)

    def test_pushed_tag_and_tools_reach_the_first_step_after_the_checks(self):
        result = self.release()
        self.assertEqual(result.returncode, 42, result.stderr)
        self.assertIn("checks passed", result.stdout)
        # SCONS replaces uvx in tools/build.sh, so uvx is then not required.
        (self.stubs / "uvx").unlink()
        self.env["SCONS"] = "scons"
        self.assertEqual(self.release().returncode, 42)

    def test_tag_not_pushed_to_origin_fails_before_any_build_step(self):
        self.git("push", "-q", "origin", ":refs/tags/v1.2.3")
        self.assert_stops_before_build(self.release(), "origin tag v1.2.3 is missing or not at HEAD; push v1.2.3 first")

    def test_existing_release_still_fails(self):
        self.stub("gh", "echo 'tag: v1.2.3'")
        self.assert_stops_before_build(self.release(), "Release v1.2.3 already exists")

    def test_gh_login_or_network_failure_fails_before_any_build_step(self):
        for body in ["echo 'To get started with GitHub CLI, please run:  gh auth login' >&2; exit 4",
                     "echo 'HTTP 401: Bad credentials' >&2; exit 1",
                     "echo 'error connecting to api.github.com' >&2; exit 1"]:
            with self.subTest(gh=body):
                self.stub("gh", body)
                self.assert_stops_before_build(self.release(), "gh could not check release v1.2.3")

    def test_missing_build_tool_fails_before_any_build_step(self):
        for path, message in {self.android_jar: "Android SDK platform", self.ndk: "Android NDK", self.stubs / "javac": "JDK",
                              self.stubs / "pod": "CocoaPods", self.stubs / "uvx": "uvx"}.items():
            with self.subTest(missing=path.name):
                hidden = path.with_name(path.name + ".hidden")
                path.rename(hidden)
                result = self.release()
                hidden.rename(path)
                self.assert_stops_before_build(result, message)

    def test_macos_stubs_rebuilt_by_an_earlier_build_do_not_block_the_release(self):
        for relative in self.MACOS_STUBS:
            (self.root / relative).write_text("rebuilt with another Xcode\n")
        result = self.release()
        self.assertEqual(result.returncode, 42, result.stderr)
        self.assertIn("checks passed", result.stdout)

    def test_other_local_changes_still_block_the_release(self):
        for relative in self.MACOS_STUBS:
            (self.root / relative).write_text("rebuilt with another Xcode\n")
        for relative in self.OTHER_FILES:
            with self.subTest(file=relative):
                (self.root / relative).write_text("local change\n")
                result = self.release()
                (self.root / relative).write_text("committed\n")
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("Commit or stash local changes first", result.stderr)


@unittest.skipUnless(shutil.which("shasum"), "shasum required by tools/bootstrap.sh")
class BootstrapDownloadTests(unittest.TestCase):
    """Runs the real tools/bootstrap.sh with stand-in git, curl and unzip and a small pinned payload."""
    PAYLOAD = "pinned payload"
    DOWNLOADS = ["firebase_cpp_sdk", "Firebase.zip", "firebase-bom-"]

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "tools").mkdir()
        shutil.copy2(ROOT / "tools/bootstrap.sh", self.root / "tools/bootstrap.sh")
        self.sha = hashlib.sha256(self.PAYLOAD.encode()).hexdigest()
        pins = "".join(f"FIREBASE_{name}_SHA256={self.sha}\n" for name in ["CPP", "IOS", "ANDROID_BOM"])
        (self.root / "tools/versions.env").write_text((ROOT / "tools/versions.env").read_text() + pins)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        stubs = {
            "git": '[ "$3 $4" != "remote get-url" ] || echo https://github.com/godotengine/godot-cpp.git\n',
            # Writes $PAYLOAD, or part of it and fails like a dropped connection for URLs containing $INTERRUPT.
            "curl": '''while [ "$1" != --output ]; do shift; done
echo "$3" >> "$CURL_LOG"
if [ -n "$INTERRUPT" ] && [[ $3 == *"$INTERRUPT"* ]]; then printf %s "${PAYLOAD:0:4}" > "$2"; exit 18; fi
printf %s "$PAYLOAD" > "$2"
''',
            "unzip": 'mkdir -p "third_party/${3%%/*}"\n',
        }
        for name, body in stubs.items():
            (self.bin / name).write_text("#!/usr/bin/env bash\n" + body)
            (self.bin / name).chmod(0o755)
        self.third_party = self.root / "third_party"

    def bootstrap(self, payload=PAYLOAD, interrupt=""):
        log = self.root / "curl.log"
        log.unlink(missing_ok=True)
        result = subprocess.run(["bash", "tools/bootstrap.sh"], cwd=self.root, capture_output=True, text=True,
            env={**os.environ, "PATH": f"{self.bin}:{os.environ['PATH']}", "PAYLOAD": payload,
                 "INTERRUPT": interrupt, "CURL_LOG": str(log)})
        return result, log.read_text() if log.exists() else ""

    def downloads(self):
        return sorted(path.name for path in self.third_party.iterdir() if path.suffix in {".zip", ".pom", ".part"})

    def test_verified_downloads_are_kept_and_not_downloaded_again(self):
        result, requested = self.bootstrap()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(all(name in requested for name in self.DOWNLOADS), requested)
        # Extracted archives are deleted; only the verified BoM POM stays.
        self.assertRegex(" ".join(self.downloads()), r"^firebase-bom-[\d.]+\.pom$")
        for directory in ["firebase_cpp_sdk", "Firebase"]:
            self.assertIn(self.sha, (self.third_party / directory / ".complete").read_text())
        result, requested = self.bootstrap()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(requested, "")

    def test_interrupted_download_is_not_kept_and_next_run_downloads_again(self):
        for download in self.DOWNLOADS:
            with self.subTest(download=download):
                shutil.rmtree(self.third_party, ignore_errors=True)
                result, _ = self.bootstrap(interrupt=download)
                self.assertNotEqual(result.returncode, 0)
                # Only the partial file is left; nothing sits at the final path.
                self.assertRegex(" ".join(self.downloads()), r"^\S+\.part$")
                result, requested = self.bootstrap()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(download, requested)
                self.assertFalse([name for name in self.downloads() if name.endswith(".part")])

    def test_hash_mismatch_fails_and_removes_the_download(self):
        result, _ = self.bootstrap(payload="tampered payload")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SHA-256 mismatch", result.stderr)
        self.assertEqual(self.downloads(), [])


class SymbolIdentityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def verify(self, platform, binary, symbols, *options):
        return subprocess.run(["python3", str(ROOT / "tools/verify_crashlytics_symbols.py"), platform,
            "--binary", str(binary), "--symbols", str(symbols), *map(str, options)], capture_output=True, text=True, cwd=self.root)

    @unittest.skipUnless(shutil.which("xcrun"), "Xcode required for real Mach-O/dSYM fixtures")
    def test_macho_uuid_and_nonempty_dwarf(self):
        source = self.root / "fixture.cpp"
        for name, number in [("one", 7), ("two", 8)]:
            source.write_text('extern "C" int symbol_fixture() { return %d; }\n' % number)
            obj, binary, dsym = [self.root / (name + suffix) for suffix in [".o", ".dylib", ".dSYM"]]
            subprocess.run(["xcrun", "clang++", "-g", "-c", str(source), "-o", str(obj)], check=True, capture_output=True)
            subprocess.run(["xcrun", "clang++", "-dynamiclib", str(obj), "-o", str(binary)], check=True, capture_output=True)
            subprocess.run(["xcrun", "dsymutil", str(binary), "-o", str(dsym)], check=True, capture_output=True)
        result = self.verify("ios", self.root / "one.dylib", self.root / "one.dSYM")
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads(result.stdout)
        self.assertEqual(len(manifest["binary"]["sha256"]), 64)
        # Published identity.json files must not leak the builder's absolute paths.
        self.assertEqual(manifest["binary"]["path"], "one.dylib")
        self.assertTrue(all(record["path"].startswith("one.dSYM/") for record in manifest["symbols"]))
        result = self.verify("ios", self.root / "one.dylib", self.root / "two.dSYM")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("do not match", result.stderr)
        (self.root / "one.o").unlink()
        subprocess.run(["xcrun", "dsymutil", str(self.root / "one.dylib"), "-o", str(self.root / "empty.dSYM")], check=True, capture_output=True)
        result = self.verify("ios", self.root / "one.dylib", self.root / "empty.dSYM")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no DWARF", result.stderr)

    def android_ndk(self):
        sdk = os.environ.get("ANDROID_HOME", os.environ.get("ANDROID_SDK_ROOT", ""))
        host = "darwin-x86_64" if sys.platform == "darwin" else "linux-x86_64"
        pinned = re.search(r"^ANDROID_NDK_VERSION=(.*)$", (ROOT / "tools/versions.env").read_text(), re.M).group(1)
        ndk = Path(sdk) / "ndk" / os.environ.get("NDK_VERSION", pinned) / "toolchains/llvm/prebuilt" / host / "bin"
        if not (ndk / "aarch64-linux-android24-clang++").is_file():
            self.skipTest("Set ANDROID_HOME and NDK_VERSION for real Android ELF fixtures")
        return ndk

    def test_android_build_id_and_unstripped_symbols(self):
        ndk = self.android_ndk()
        compiler = ndk / "aarch64-linux-android24-clang++"
        source = self.root / "fixture.cpp"
        for name, number in [("one", 7), ("two", 8)]:
            source.write_text('extern "C" int symbol_fixture() { return %d; }\n' % number)
            subprocess.run([str(compiler), "-g", "-shared", "-Wl,--build-id=sha1", str(source), "-o", str(self.root / (name + ".so"))], check=True, capture_output=True)
        binary = self.root / "exported.so"
        subprocess.run([str(ndk / "llvm-strip"), "--strip-all", str(self.root / "one.so"), "-o", str(binary)], check=True, capture_output=True)
        options = ["--readelf", ndk / "llvm-readelf"]
        result = self.verify("android", binary, self.root / "one.so", *options)
        self.assertEqual(result.returncode, 0, result.stderr)
        manifest = json.loads(result.stdout)
        self.assertEqual([manifest["binary"]["path"], manifest["symbols"][0]["path"]], ["exported.so", "one.so"])
        result = self.verify("android", binary, self.root / "two.so", *options)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("do not match", result.stderr)
        result = self.verify("android", binary, binary, *options)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DWARF", result.stderr)

    def test_crashlytics_build_ships_stripped_android_library(self):
        ndk = self.android_ndk()
        (self.root / "tools").mkdir()
        for name in ["build.sh", "versions.env", "verify_crashlytics_symbols.py"]:
            shutil.copy2(ROOT / "tools" / name, self.root / "tools" / name)
        (self.root / "tools/build_android_aar.sh").write_text("")
        api = self.root / "addons/firebase/crashlytics/firebase_crashlytics.gd"
        api.parent.mkdir(parents=True)
        api.write_text("# crashlytics API\n")
        # Stands in for SCons: links the requested target with DWARF and a build ID.
        scons = self.root / "scons.sh"
        scons.write_text(f'''for arg; do [[ $arg != target=* ]] || target=${{arg#target=}}; done
mkdir -p build/android
echo 'extern "C" int fixture() {{ return 7; }}' > build/fixture.cpp
"{ndk}/aarch64-linux-android24-clang++" -g -shared -Wl,--build-id=sha1 build/fixture.cpp -o "build/android/libgodot_firebase.android.$target.so"
''')
        result = subprocess.run(["bash", "tools/build.sh", "--platforms", "android", "--modules", "crashlytics"],
            cwd=self.root, env={**os.environ, "SCONS": f"bash {scons}"}, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        for target in ["template_debug", "template_release"]:
            stem = f"libgodot_firebase.android.{target}.so"
            shipped = self.root / "addons/firebase/bin/android" / stem
            symbols = self.root / "build/symbols/crashlytics/android" / target / "arm64-v8a"
            sections = [subprocess.check_output([str(ndk / "llvm-readelf"), "--sections", str(path)], text=True) for path in [shipped, symbols / stem]]
            self.assertNotIn(".debug_info", sections[0])
            self.assertIn(".debug_info", sections[1])
            identity = json.loads((symbols / "identity.json").read_text())
            self.assertEqual(identity["binary"]["sha256"], hashlib.sha256(shipped.read_bytes()).hexdigest())


class NativePackageImportTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("GODOT") or shutil.which("godot"), "Godot required for package loader regression")
    def test_corrupt_native_is_rejected_by_default_smoke(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tools").mkdir()
            shutil.copy2(ROOT / "tools/package.sh", root / "tools/package.sh")
            shutil.copytree(ROOT / "addons/firebase", root / "addons/firebase", ignore=shutil.ignore_patterns("bin"))
            descriptor = configparser.ConfigParser()
            descriptor.read(root / "addons/firebase/godot_firebase.gdextension")
            for features, library in descriptor["libraries"].items():
                if features.split(".")[0] in {"macos", "linux", "windows"}:
                    native = root / library.strip('"').removeprefix("res://")
                    native.parent.mkdir(parents=True, exist_ok=True)
                    native.write_bytes(b"invalid desktop native library")
            (root / "addons/firebase/bin/modules.txt").write_text("analytics\n")
            package = subprocess.check_output(["bash", str(root / "tools/package.sh")], text=True).strip()
            with self.assertRaises(RuntimeError):
                smoke_package(package)
            smoke_package(package, api_only=True)


if __name__ == "__main__":
    if len(sys.argv) in (3, 4) and sys.argv[1] == "--smoke-package" and (len(sys.argv) == 3 or sys.argv[3] == "--api-only"):
        smoke_package(sys.argv[2], api_only=len(sys.argv) == 4)
    else:
        unittest.main()
