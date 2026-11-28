#ifdef __ANDROID__
#include "android_bridge.h"

#include <map>
#include <mutex>
#include <string_view>
#include <utility>

namespace godot_firebase {
namespace {
struct BridgeClass {
	jclass type;
	std::map<std::pair<std::string_view, std::string_view>, jmethodID> methods;
};

std::mutex cache_mutex;
JavaVM *cache_vm = nullptr;
jobject cache_activity = nullptr;
jclass cache_string = nullptr;
std::map<std::string_view, BridgeClass> classes;

JNIEnv *attach(JavaVM *vm, bool &attached) {
	JNIEnv *env = nullptr;
	const jint status = vm->GetEnv(reinterpret_cast<void **>(&env), JNI_VERSION_1_6);
	if (status == JNI_EDETACHED) {
		attached = vm->AttachCurrentThread(&env, nullptr) == JNI_OK;
		return attached ? env : nullptr;
	}
	return status == JNI_OK ? env : nullptr;
}

// Native Godot threads have no Java caller from which FindClass could infer
// the game's loader. Use the Activity's loader on the first lookup per class.
jclass load_class(JNIEnv *env, jobject activity, const char *class_name) {
	const jclass activity_class = env->GetObjectClass(activity);
	if (!activity_class) return nullptr;
	const jmethodID get_loader = env->GetMethodID(activity_class, "getClassLoader", "()Ljava/lang/ClassLoader;");
	if (!get_loader) return nullptr;
	const jobject loader = env->CallObjectMethod(activity, get_loader);
	if (env->ExceptionCheck() || !loader) return nullptr;
	const jclass loader_class = env->GetObjectClass(loader);
	if (!loader_class) return nullptr;
	const jmethodID load = env->GetMethodID(loader_class, "loadClass", "(Ljava/lang/String;)Ljava/lang/Class;");
	if (!load) return nullptr;
	const jstring name = env->NewStringUTF(class_name);
	return name ? static_cast<jclass>(env->CallObjectMethod(loader, load, name)) : nullptr;
}
} // namespace

bool AndroidBridge::start(JNIEnv *p_env, jobject p_activity) {
	std::lock_guard<std::mutex> lock(cache_mutex);
	JavaVM *java_vm = nullptr;
	if (cache_vm || p_env->GetJavaVM(&java_vm) != JNI_OK) return false;
	cache_activity = p_env->NewGlobalRef(p_activity);
	if (!cache_activity) {
		if (p_env->ExceptionCheck()) p_env->ExceptionClear();
		return false;
	}
	const jclass string_type = p_env->FindClass("java/lang/String");
	if (string_type) {
		cache_string = static_cast<jclass>(p_env->NewGlobalRef(string_type));
		p_env->DeleteLocalRef(string_type);
	}
	if (!cache_string) {
		p_env->DeleteGlobalRef(cache_activity);
		cache_activity = nullptr;
		if (p_env->ExceptionCheck()) p_env->ExceptionClear();
		return false;
	}
	cache_vm = java_vm;
	return true;
}

void AndroidBridge::shutdown() {
	std::lock_guard<std::mutex> lock(cache_mutex);
	if (!cache_vm) return;
	bool attached_here = false;
	if (JNIEnv *shutdown_env = attach(cache_vm, attached_here)) {
		for (const auto &entry : classes) shutdown_env->DeleteGlobalRef(entry.second.type);
		shutdown_env->DeleteGlobalRef(cache_activity);
		shutdown_env->DeleteGlobalRef(cache_string);
	}
	if (attached_here) cache_vm->DetachCurrentThread();
	classes.clear();
	cache_activity = nullptr;
	cache_string = nullptr;
	cache_vm = nullptr;
}

AndroidBridge::AndroidBridge(const char *p_class_name, const char *p_method, const char *p_signature, References p_references) {
	std::lock_guard<std::mutex> lock(cache_mutex);
	vm = cache_vm;
	if (!vm) return;
	env = attach(vm, attached);
	if (!env) return;
	local_frame = env->PushLocalFrame(16) == JNI_OK;
	if (!local_frame) {
		failed();
		return;
	}

	auto entry = classes.find(p_class_name);
	if (entry == classes.end()) {
		const jclass loaded = load_class(env, cache_activity, p_class_name);
		if (failed() || !loaded) return;
		const auto global = static_cast<jclass>(env->NewGlobalRef(loaded));
		if (failed() || !global) return;
		entry = classes.emplace(p_class_name, BridgeClass{global, {}}).first;
	}
	BridgeClass &cached = entry->second;
	const auto key = std::make_pair(std::string_view(p_method), std::string_view(p_signature));
	auto known_method = cached.methods.find(key);
	if (known_method == cached.methods.end()) {
		const jmethodID resolved = env->GetStaticMethodID(cached.type, p_method, p_signature);
		if (failed() || !resolved) return;
		known_method = cached.methods.emplace(key, resolved).first;
	}

	// Keep the class (and Activity for Auth) live for this call even if the
	// App shuts down and releases the cache while Java is running.
	bridge = static_cast<jclass>(env->NewLocalRef(cached.type));
	if (failed() || !bridge) return;
	if (p_references == References::ACTIVITY) {
		activity = env->NewLocalRef(cache_activity);
		if (failed() || !activity) return;
	}
	if (p_references == References::STRING_ARRAYS) {
		string_type = static_cast<jclass>(env->NewLocalRef(cache_string));
		if (failed() || !string_type) return;
	}
	method = known_method->second;
}

AndroidBridge::~AndroidBridge() {
	if (local_frame) env->PopLocalFrame(nullptr);
	if (attached) vm->DetachCurrentThread();
}
bool AndroidBridge::failed() {
	if (!env || !env->ExceptionCheck()) {
		return false;
	}
	env->ExceptionClear();
	return true;
}

jstring AndroidBridge::string(const godot::String &p_value) {
	const godot::Char16String utf16 = p_value.utf16();
	return env->NewString(reinterpret_cast<const jchar *>(utf16.get_data()), utf16.length());
}

jobjectArray AndroidBridge::string_array(jsize size) {
	return string_type ? env->NewObjectArray(size, string_type, nullptr) : nullptr;
}

godot::String java_string(JNIEnv *p_env, jstring p_value) {
	if (!p_value) {
		return godot::String();
	}
	const jchar *chars = p_env->GetStringChars(p_value, nullptr);
	if (!chars) {
		return godot::String();
	}
	const godot::String text = godot::String::utf16(reinterpret_cast<const char16_t *>(chars), p_env->GetStringLength(p_value));
	p_env->ReleaseStringChars(p_value, chars);
	return text;
}
} // namespace godot_firebase
#endif
