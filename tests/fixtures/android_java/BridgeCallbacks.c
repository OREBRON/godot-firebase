#include <jni.h>

JNIEXPORT void JNICALL Java_org_godotengine_godotfirebase_FirebaseAuthBridge_nativeComplete(
        JNIEnv *env, jclass bridge, jlong id, jstring provider, jstring credential, jint code, jstring message) {
    (void)bridge;
    jclass fixture = (*env)->FindClass(env, "BridgeBehavior");
    if (!fixture) return;
    jmethodID callback = (*env)->GetStaticMethodID(env, fixture, "auth",
            "(JLjava/lang/String;Ljava/lang/String;ILjava/lang/String;)V");
    if (!callback) return;
    (*env)->CallStaticVoidMethod(env, fixture, callback, id, provider, credential, code, message);
}

JNIEXPORT void JNICALL Java_org_godotengine_godotfirebase_FirebaseCrashlyticsBridge_nativeComplete(
        JNIEnv *env, jclass bridge, jlong id, jint code, jstring message, jboolean has_value, jboolean value) {
    (void)bridge;
    jclass fixture = (*env)->FindClass(env, "BridgeBehavior");
    if (!fixture) return;
    jmethodID callback = (*env)->GetStaticMethodID(env, fixture, "crashlytics", "(JILjava/lang/String;ZZ)V");
    if (!callback) return;
    (*env)->CallStaticVoidMethod(env, fixture, callback, id, code, message, has_value, value);
}
