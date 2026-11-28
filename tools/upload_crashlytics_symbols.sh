#!/usr/bin/env bash
# Explicit opt-in upload: never called automatically by the reusable SDK build.
set -euo pipefail
usage() {
    echo 'Usage: upload_crashlytics_symbols.sh android|ios --binary PATH --symbols PATH --config GAME_JSON_OR_PLIST --upload-tool PATH [--readelf PATH] [--dwarfdump PATH] [--gradle-project PATH --variant Debug] [--mapping PATH]' >&2
    echo 'Android --symbols selects one unstripped ELF. Run once per library and ABI.' >&2
    exit 2
}
[[ $# -gt 0 ]] || usage
platform="$1"; shift
binary=""; symbols=""; config=""; upload_tool=""; gradle_project=""; variant=""; mapping=""
readelf="llvm-readelf"; dwarfdump="dwarfdump"
while [[ $# -gt 0 ]]; do
    [[ $# -ge 2 ]] || usage
    case "$1" in
        --binary) binary="$2";;
        --symbols) symbols="$2";;
        --config) config="$2";;
        --upload-tool) upload_tool="$2";;
        --gradle-project) gradle_project="$2";;
        --variant) variant="$2";;
        --mapping) mapping="$2";;
        --readelf) readelf="$2";;
        --dwarfdump) dwarfdump="$2";;
        *) usage;;
    esac
    shift 2
done
[[ -n "$binary" && -n "$symbols" && -f "$config" && -x "$upload_tool" ]] || usage
verifier="$(dirname "$0")/verify_crashlytics_symbols.py"
verify_args=("$platform" --binary "$binary" --readelf "$readelf" --dwarfdump "$dwarfdump")
[[ -z "$mapping" ]] || verify_args+=(--mapping "$mapping")
case "$platform" in
    ios)
        python3 "$verifier" "${verify_args[@]}" --symbols "$symbols"
        exec "$upload_tool" -gsp "$config" -p ios "$symbols"
        ;;
    android)
        [[ -d "$gradle_project" && "$variant" =~ ^[A-Z][A-Za-z0-9]*$ ]] || usage
        # The generated game build owns its Firebase app ID. Reject another game's JSON.
        cmp -s "$config" "$gradle_project/google-services.json" || { echo 'Game config differs from Gradle project google-services.json' >&2; exit 1; }
        tasks=("uploadCrashlyticsSymbolFile$variant")
        if [[ -n "$mapping" ]]; then
            first_letter="$(printf '%s' "${variant:0:1}" | tr '[:upper:]' '[:lower:]')"
            variant_directory="$first_letter${variant:1}"
            cmp -s "$mapping" "$gradle_project/build/outputs/mapping/$variant_directory/mapping.txt" || { echo 'R8 mapping differs from this Gradle export' >&2; exit 1; }
            tasks+=("uploadCrashlyticsMappingFile$variant")
        fi
        [[ -f "$symbols" ]] || { echo 'Android --symbols must be a file' >&2; exit 1; }
        # Gradle scans the whole directory. Verify the private copy Gradle will read.
        temp_root="$(cd -- "${TMPDIR:-/tmp}" && pwd -P)"
        stage="$(mktemp -d "$temp_root/godot-firebase-symbols.XXXXXXXX")"
        trap 'rm -rf -- "$stage"' EXIT
        trap 'exit 129' HUP
        trap 'exit 130' INT
        trap 'exit 143' TERM
        symbol_dir="$stage/input"
        mkdir -- "$symbol_dir"
        staged_symbols="$symbol_dir/${symbols##*/}"
        cp -- "$symbols" "$staged_symbols"
        python3 "$verifier" "${verify_args[@]}" --symbols "$staged_symbols"

        # Crashlytics 3.0.8 retains prior files in its default symbol output.
        # Upload consumes this task's output provider, so scope that too.
        cat > "$stage/symbols.gradle" <<'GRADLE'
gradle.projectsEvaluated {
    def game = gradle.rootProject
    def stage = game.file(game.property('firebaseCrashlyticsUnstrippedNativeLibsDir')).parentFile
    game.tasks.configureEach { task ->
        if (task.name.startsWith('generateCrashlyticsSymbolFile')) {
            task.symbolFileOutputDir.set(new File(stage, 'output'))
        }
    }
}
GRADLE
        "$upload_tool" --no-daemon --no-build-cache --init-script "$stage/symbols.gradle" -p "$gradle_project" -PfirebaseCrashlyticsUploadEnabled=true "-PfirebaseCrashlyticsUnstrippedNativeLibsDir=$symbol_dir" "${tasks[@]}"
        ;;
    *) usage;;
esac
