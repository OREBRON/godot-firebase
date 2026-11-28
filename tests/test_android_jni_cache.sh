#!/usr/bin/env bash
# Exercise the production JNI cache on a checked host JVM. Device/Firebase APIs are not required.
# Requires the pinned Android NDK's JNI headers, Java 17 and a host C++ compiler.
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/versions.env

sdk="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
if [[ -z "$sdk" || -z "${JAVA_HOME:-}" ]]; then
	echo "Set JAVA_HOME and ANDROID_HOME (or ANDROID_SDK_ROOT)" >&2
	exit 2
fi
host=linux-x86_64
[[ "$(uname -s)" != Darwin ]] || host=darwin-x86_64
ndk_jni="$sdk/ndk/${NDK_VERSION:-$ANDROID_NDK_VERSION}/toolchains/llvm/prebuilt/$host/sysroot/usr/include/jni.h"
if [[ ! -f "$ndk_jni" ]]; then
	echo "Missing the pinned NDK JNI header: $ndk_jni" >&2
	exit 2
fi

stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
fixture=tests/fixtures/android_jni
cp "$ndk_jni" "$stage/"
"$JAVA_HOME/bin/javac" -d "$stage" "$fixture/Activity.java"
"${CXX:-c++}" -std=c++17 -D__ANDROID__ -Wall -Wextra -Werror -pthread \
	-I "$stage" -I "$fixture" -I src/core src/core/android_bridge.cpp "$fixture/cache.cpp" \
	-L "$JAVA_HOME/lib/server" -Wl,-rpath,"$JAVA_HOME/lib/server" -ljvm -o "$stage/test"
"$stage/test" "-Djava.class.path=$stage"
echo "test_android_jni_cache.sh: ok"
