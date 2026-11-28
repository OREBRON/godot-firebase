#include "crashlytics_platform.h"

#include <limits>
#include <vector>

#include "../../core/android_bridge.h"

namespace godot_firebase {
namespace {
constexpr char bridge_class[] = "org.godotengine.godotfirebase.FirebaseCrashlyticsBridge";

// Values match the setCustomKey switch in FirebaseCrashlyticsBridge.java.
enum KeyType : jbyte { TEXT, BOOLEAN, INTEGER, DECIMAL };
struct KeyValue {
	KeyType type = TEXT;
	godot::String text;
	jlong integer = 0;
	jdouble decimal = 0;

	explicit KeyValue(const godot::Variant &value) {
		switch (value.get_type()) {
			case godot::Variant::BOOL: type = BOOLEAN; integer = static_cast<bool>(value); break;
			case godot::Variant::INT: type = INTEGER; integer = static_cast<int64_t>(value); break;
			case godot::Variant::FLOAT: type = DECIMAL; decimal = static_cast<double>(value); break;
			default: text = static_cast<godot::String>(value); break;
		}
	}
};

bool set_string(AndroidBridge &jni, jobjectArray array, jsize index, const godot::String &value) {
	const jstring text = jni.string(value);
	if (!text) return false;
	jni.env->SetObjectArrayElement(array, index, text);
	jni.env->DeleteLocalRef(text);
	return !jni.env->ExceptionCheck();
}

bool send_text(const char *method, const godot::String &text, jlong id) {
	// Callers pass method names with static storage duration.
	AndroidBridge jni(bridge_class, method, "(Ljava/lang/String;J)V");
	if (!jni.method) return false;
	const jstring value = jni.string(text);
	if (value) jni.env->CallStaticVoidMethod(jni.bridge, jni.method, value, id);
	return !jni.failed() && value;
}

bool send_key(const godot::Dictionary &data, jlong id) {
	AndroidBridge jni(bridge_class, "setCustomKey", "(Ljava/lang/String;Ljava/lang/String;BJDJ)V");
	if (!jni.method) return false;
	const jstring name = jni.string(data["key"]);
	if (!name) {
		jni.failed();
		return false;
	}
	const KeyValue value(data["value"]);
	const jstring text = value.type == TEXT ? jni.string(value.text) : nullptr;
	if (text || value.type != TEXT) {
		jni.env->CallStaticVoidMethod(jni.bridge, jni.method, name, text, value.type, value.integer, value.decimal, id);
	}
	return !jni.failed() && (text || value.type != TEXT);
}

bool send_keys(const godot::Dictionary &keys, jlong id) {
	AndroidBridge jni(bridge_class, "setCustomKeys", "([Ljava/lang/String;[Ljava/lang/String;[B[J[DJ)V", AndroidBridge::References::STRING_ARRAYS);
	if (!jni.method || keys.size() > std::numeric_limits<jsize>::max()) return false;
	const auto size = static_cast<jsize>(keys.size());
	const auto send = [&] {
		const jobjectArray names = jni.string_array(size);
		if (!names) return false;
		const jobjectArray texts = jni.string_array(size);
		if (!texts) return false;
		const jbyteArray types = jni.env->NewByteArray(size);
		if (!types) return false;
		const jlongArray integers = jni.env->NewLongArray(size);
		if (!integers) return false;
		const jdoubleArray decimals = jni.env->NewDoubleArray(size);
		if (!decimals) return false;
		const godot::Array key_names = keys.keys();
		std::vector<jbyte> key_types(size);
		std::vector<jlong> key_integers(size);
		std::vector<jdouble> key_decimals(size);
		for (jsize i = 0; i < size; ++i) {
			const godot::Variant key = key_names[i];
			const KeyValue value(keys[key]);
			if (!set_string(jni, names, i, key)) return false;
			if (value.type == TEXT && !set_string(jni, texts, i, value.text)) return false;
			key_types[i] = value.type;
			key_integers[i] = value.integer;
			key_decimals[i] = value.decimal;
		}
		if (size) {
			jni.env->SetByteArrayRegion(types, 0, size, key_types.data());
			if (jni.env->ExceptionCheck()) return false;
			jni.env->SetLongArrayRegion(integers, 0, size, key_integers.data());
			if (jni.env->ExceptionCheck()) return false;
			jni.env->SetDoubleArrayRegion(decimals, 0, size, key_decimals.data());
			if (jni.env->ExceptionCheck()) return false;
		}
		jni.env->CallStaticVoidMethod(jni.bridge, jni.method, names, texts, types, integers, decimals, id);
		return true;
	};
	const bool sent = send();
	return !jni.failed() && sent;
}

bool send_error(const godot::Dictionary &data, jlong id) {
	AndroidBridge jni(bridge_class, "recordError", "(Ljava/lang/String;Ljava/lang/String;[Ljava/lang/String;[Ljava/lang/String;[IJ)V", AndroidBridge::References::STRING_ARRAYS);
	if (!jni.method) return false;
	const godot::Array stack = data["stack"];
	if (stack.size() > std::numeric_limits<jsize>::max()) return false;
	const auto size = static_cast<jsize>(stack.size());
	const auto send = [&] {
		const jstring name = jni.string(data["name"]);
		if (!name) return false;
		const jstring message = jni.string(data["message"]);
		if (!message) return false;
		const jobjectArray functions = jni.string_array(size);
		if (!functions) return false;
		const jobjectArray files = jni.string_array(size);
		if (!files) return false;
		const jintArray lines = jni.env->NewIntArray(size);
		if (!lines) return false;

		std::vector<jint> frame_lines(size);
		for (jsize i = 0; i < size; ++i) {
			const godot::Dictionary frame = stack[i];
			if (!set_string(jni, functions, i, frame["function"]) || !set_string(jni, files, i, frame["file"])) return false;
			frame_lines[i] = static_cast<int32_t>(frame["line"]);
		}
		if (size) {
			jni.env->SetIntArrayRegion(lines, 0, size, frame_lines.data());
			if (jni.env->ExceptionCheck()) return false;
		}
		jni.env->CallStaticVoidMethod(jni.bridge, jni.method, name, message, functions, files, lines, id);
		return true;
	};
	const bool sent = send();
	return !jni.failed() && sent;
}

bool set_collection_enabled(bool enabled, jlong id) {
	AndroidBridge jni(bridge_class, "setCollectionEnabled", "(ZJ)V");
	if (!jni.method) return false;
	jni.env->CallStaticVoidMethod(jni.bridge, jni.method, static_cast<jboolean>(enabled), id);
	return !jni.failed();
}

bool send_request(const godot::String &operation, const godot::Dictionary &data, jlong id) {
	if (operation == "log_message") return send_text("logMessage", data["message"], id);
	if (operation == "set_user_id") return send_text("setUserId", data["user_id"], id);
	if (operation == "set_custom_key") return send_key(data, id);
	if (operation == "set_custom_keys") return send_keys(data["keys"], id);
	if (operation == "record_error") return send_error(data, id);
	if (operation == "set_collection_enabled") return set_collection_enabled(data["enabled"], id);
	return send_text("request", operation, id);
}
} // namespace

godot::Error initialize_crashlytics_platform() {
	AndroidBridge jni(bridge_class, "initialize", "()Z");
	if (!jni.method) return godot::ERR_UNAVAILABLE;
	const bool ready = jni.env->CallStaticBooleanMethod(jni.bridge, jni.method);
	return jni.failed() || !ready ? godot::ERR_UNAVAILABLE : godot::OK;
}

void dispatch_crashlytics(const godot::String &operation, const godot::Dictionary &data, int64_t id) {
	if (!send_request(operation, data, static_cast<jlong>(id))) {
		finish_crashlytics_request(id, Outcome::failure(kUnavailable, "Android Crashlytics bridge failed"));
	}
}
} // namespace godot_firebase

extern "C" JNIEXPORT void JNICALL Java_org_godotengine_godotfirebase_FirebaseCrashlyticsBridge_nativeComplete(
		JNIEnv *env, jclass, jlong id, jint code, jstring message, jboolean has_value, jboolean value) {
	using namespace godot_firebase;
	if (code == 0) {
		finish_crashlytics_request(id, Outcome::success(has_value ? godot::Variant(static_cast<bool>(value)) : godot::Variant()));
		return;
	}
	const godot::String text = java_string(env, message);
	finish_crashlytics_request(id, Outcome::failure(code, text.is_empty() ? godot::String("Crashlytics local call failed") : text));
}
