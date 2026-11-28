# Third-party notices

These notices accompany the native libraries and resources shipped with Godot Firebase. The package includes the same notices for every product selection.

## Godot bindings and Firebase SDKs

| Component | Pinned source | Included text |
| --- | --- | --- |
| godot-cpp | [LICENSE.md at 507ed9d](https://github.com/godotengine/godot-cpp/blob/507ed9d840c01a3c5b2a39af8bb4000bfac30bf5/LICENSE.md) | [MIT licence](third_party_notices/godot-cpp/LICENSE.md) |
| Firebase C++ SDK 14.1.0 | [SDK archive](https://dl.google.com/firebase/sdk/cpp/firebase_cpp_sdk_14.1.0.zip), `firebase_cpp_sdk/NOTICES` | [Distribution notices](third_party_notices/firebase-cpp-sdk/NOTICE) |
| Firebase Apple SDK 13.1.1 | [SDK archive](https://github.com/firebase/firebase-ios-sdk/releases/download/13.1.1/Firebase.zip), `Firebase/NOTICES` | [Distribution notices](third_party_notices/firebase-ios-sdk/NOTICE) |

The distribution notices include their SDKs' bundled dependencies. Archive URLs and checksums follow the pins in `tools/versions.env`.

## Google Sign-In for iOS

The iOS Auth build links Google Sign-In and its dependencies from `tools/google_signin_ios/Podfile.lock`. The components below have byte-identical Apache 2.0 licence files, except GoogleUtilities, whose licence contains an additional attribution.

| Component | Pinned source | Included text |
| --- | --- | --- |
| AppAuth 3.0.0 | [Upstream licence](https://github.com/openid/AppAuth-iOS/blob/a972daac82d449d58ab119e91c68153e29ddac33/LICENSE) | [Apache 2.0](third_party_notices/apache-2.0/LICENSE) |
| AppCheckCore 11.0.0 | [Upstream licence](https://github.com/google/app-check/blob/69291442d60889d3cafefdb69983d1568d30800b/LICENSE) | [Apache 2.0](third_party_notices/apache-2.0/LICENSE) |
| GoogleSignIn 10.1.0 | [Upstream licence](https://github.com/google/GoogleSignIn-iOS/blob/bfaebbc04a4d13ed7a89b0fc1fb8ad66b362cc1c/LICENSE) | [Apache 2.0](third_party_notices/apache-2.0/LICENSE) |
| GTMAppAuth 6.0.0 | [Upstream licence](https://github.com/google/GTMAppAuth/blob/57094cd46bc8700d3a887e2a429f42b6e8ea3f0b/LICENSE) | [Apache 2.0](third_party_notices/apache-2.0/LICENSE) |
| GTMSessionFetcher 5.3.1 | [Upstream licence](https://github.com/google/gtm-session-fetcher/blob/v5.3.1/LICENSE) | [Apache 2.0](third_party_notices/apache-2.0/LICENSE) |
| GoogleUtilities 8.1.5 | [Upstream licence](https://github.com/google/GoogleUtilities/blob/8.1.5/LICENSE) | [Licence and attribution](third_party_notices/google-utilities/LICENSE) |
| PromisesObjC 2.4.1 | [Upstream licence](https://github.com/google/promises/blob/2.4.1/LICENSE) | [Apache 2.0](third_party_notices/apache-2.0/LICENSE) |

## Android native toolchain

The pinned NDK 28.1.13356709 linker includes the compiler-rt builtins and libunwind archives in its link command. The source revision is recorded in the NDK's `toolchains/llvm/prebuilt/<host>/clang_source_info.md`.

| Component | Upstream licence at the NDK LLVM base revision | Included text |
| --- | --- | --- |
| compiler-rt | [Upstream licence](https://github.com/llvm/llvm-project/blob/3b5e7c83a6e226d5bd7ed2e9b67449b64812074c/compiler-rt/LICENSE.TXT) | [Licence and exceptions](third_party_notices/compiler-rt/LICENSE) |
| libunwind | [Upstream licence](https://github.com/llvm/llvm-project/blob/3b5e7c83a6e226d5bd7ed2e9b67449b64812074c/libunwind/LICENSE.TXT) | [Licence and exceptions](third_party_notices/libunwind/LICENSE) |

The game's Android export resolves its Maven dependencies and supplies the Godot export template, including its native runtime dependencies. Their notices belong to those distributions.
