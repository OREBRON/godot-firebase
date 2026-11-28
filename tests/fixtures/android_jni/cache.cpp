#include "android_bridge.h"
#include <cassert>
#include <thread>

using godot_firebase::AndroidBridge;

int main(int argc, char **argv) {
    assert(argc == 2);
    JavaVM *vm = nullptr;
    JNIEnv *env = nullptr;
    JavaVMOption options[] = {{argv[1], nullptr}, {const_cast<char *>("-Xcheck:jni"), nullptr}};
    JavaVMInitArgs args{JNI_VERSION_1_6, 2, options, JNI_FALSE};
    assert(JNI_CreateJavaVM(&vm, &env, &args) == JNI_OK);
    const jclass type = env->FindClass("Activity");
    const jmethodID ctor = env->GetMethodID(type, "<init>", "()V");
    const jmethodID count = env->GetStaticMethodID(type, "count", "(LActivity;)I");
    const jobject activity = env->NewObject(type, ctor);
    assert(!env->ExceptionCheck() && activity);
    assert(AndroidBridge::start(env, activity));
    std::thread worker([vm] {
        for (int i = 0; i < 1000; ++i) {
            AndroidBridge call("Activity", "ping", "()Z", AndroidBridge::References::ACTIVITY);
            assert(call.method && call.activity);
            assert(call.env->CallStaticBooleanMethod(call.bridge, call.method));
            assert(!call.failed());
        }
        JNIEnv *worker_env = nullptr;
        assert(vm->GetEnv(reinterpret_cast<void **>(&worker_env), JNI_VERSION_1_6) == JNI_EDETACHED);
    });
    worker.join();
    assert(env->CallStaticIntMethod(type, count, activity) == 1);
    assert(!env->ExceptionCheck());
    {
        AndroidBridge missing_class("MissingClass", "ping", "()Z");
        assert(!missing_class.method && !env->ExceptionCheck());
        AndroidBridge missing_method("Activity", "missing", "()Z");
        assert(!missing_method.method && !env->ExceptionCheck());
        AndroidBridge throwing("Activity", "fail", "()Z");
        assert(throwing.method);
        throwing.env->CallStaticBooleanMethod(throwing.bridge, throwing.method);
        assert(throwing.failed() && !env->ExceptionCheck());
        AndroidBridge pinned("Activity", "ping", "()Z", AndroidBridge::References::ACTIVITY);
        assert(pinned.method && pinned.activity);
        AndroidBridge arrays("Activity", "ping", "()Z", AndroidBridge::References::STRING_ARRAYS);
        assert(arrays.method && arrays.string_array(1));
        std::thread shutdown([] { AndroidBridge::shutdown(); });
        shutdown.join();
        assert(arrays.string_array(1));
        assert(pinned.env->CallStaticBooleanMethod(pinned.bridge, pinned.method));
        assert(!pinned.failed());
    }
    {
        AndroidBridge stopped("Activity", "ping", "()Z");
        assert(!stopped.method);
    }
    assert(AndroidBridge::start(env, activity));
    {
        AndroidBridge restarted("Activity", "ping", "()Z", AndroidBridge::References::ACTIVITY);
        assert(restarted.method && restarted.activity);
    }
    assert(env->CallStaticIntMethod(type, count, activity) == 3);
    assert(!env->ExceptionCheck());
    AndroidBridge::shutdown();
    assert(vm->DestroyJavaVM() == JNI_OK);
}
