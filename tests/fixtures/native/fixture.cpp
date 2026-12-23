#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <thread>

#include <godot_cpp/core/class_db.hpp>
#include <godot_cpp/godot.hpp>
#include <godot_cpp/variant/dictionary.hpp>

#include "core/firebase_module_native.h"
#include "core/project_settings.h"
#include "core/variant_convert.h"
#include "firestore/firestore_validation.h"

// Variant's archive object depends on two diagnostic functions. Supply only
// these logging sinks so the test does not pull in the non-PIC desktop logger.
namespace firebase {
void LogError(const char *format, ...) {
	va_list args;
	va_start(args, format);
	std::vfprintf(stderr, format, args);
	va_end(args);
	std::fputc('\n', stderr);
}

void LogAssert(const char *format, ...) {
	va_list args;
	va_start(args, format);
	std::vfprintf(stderr, format, args);
	va_end(args);
	std::fputc('\n', stderr);
	std::abort();
}
} // namespace firebase

using namespace godot;
using namespace godot_firebase;

namespace {
class FirebaseNativeTestProbe : public FirebaseModuleNative {
	GDCLASS(FirebaseNativeTestProbe, FirebaseModuleNative)

	static Dictionary round_trip(const Variant &input) {
		firebase::Variant encoded("previous value");
		const String reason = to_firebase_variant(input, encoded);
		Dictionary result;
		result["error"] = reason;
		result["sdk_is_null"] = encoded.is_null();
		result["value"] = to_godot_variant(encoded);
		return result;
	}

	static Variant decode_sdk_data() {
		const uint8_t bytes[] = { 0, 127, 255 };
		firebase::Variant data = firebase::Variant::EmptyMap();
		data.map()[firebase::Variant("blob")] = firebase::Variant::FromMutableBlob(bytes, sizeof(bytes));
		data.map()[firebase::Variant("normal")] = firebase::Variant("kept");
		data.map()[firebase::Variant("\xef\xbb\xbf" "normal")] = firebase::Variant("dropped");
		firebase::Variant nested(true);
		for (int i = 0; i < kMaxIncomingDepth + 1; ++i) {
			auto outer = firebase::Variant::EmptyVector();
			outer.vector().push_back(std::move(nested));
			nested = std::move(outer);
		}
		data.map()[firebase::Variant("deep")] = std::move(nested);
		return to_godot_variant(data);
	}

	void queue_worker_event(int64_t generation, int payload) {
		const uint64_t id = get_instance_id();
		std::thread worker([id, generation, payload] {
			emit_deferred_checked_to(id, "worker_event", Array::make(payload), generation);
		});
		worker.join();
	}

	void set_generation(int64_t generation) { active_generation = generation; }

	int64_t active_generation = 0;

protected:
	static void _bind_methods() {
		ClassDB::bind_static_method("FirebaseNativeTestProbe", D_METHOD("round_trip", "input"), &FirebaseNativeTestProbe::round_trip);
		ClassDB::bind_static_method("FirebaseNativeTestProbe", D_METHOD("decode_sdk_data"), &FirebaseNativeTestProbe::decode_sdk_data);
		ClassDB::bind_static_method("FirebaseNativeTestProbe", D_METHOD("validate_query", "filters", "order", "limit", "cursor"), &firestore_validation::validate_query);
		ClassDB::bind_static_method("FirebaseNativeTestProbe", D_METHOD("validate_structure", "value", "depth", "document_root"), &firestore_validation::validate_structure);
		ClassDB::bind_static_method("FirebaseNativeTestProbe", D_METHOD("project_setting", "name", "default"), &project_setting);
		ClassDB::bind_method(D_METHOD("queue_worker_event", "generation", "payload"), &FirebaseNativeTestProbe::queue_worker_event);
		ClassDB::bind_method(D_METHOD("set_generation", "generation"), &FirebaseNativeTestProbe::set_generation);
		ADD_SIGNAL(MethodInfo("worker_event", PropertyInfo(Variant::INT, "payload")));
	}

	bool accepts_deferred_event(const StringName &signal, int64_t generation) const override {
		return signal == StringName("worker_event") && generation == active_generation;
	}
};

void initialize_fixture(ModuleInitializationLevel level) {
	if (level != MODULE_INITIALIZATION_LEVEL_SCENE) return;
	GDREGISTER_ABSTRACT_CLASS(FirebaseModuleNative);
	GDREGISTER_CLASS(FirebaseNativeTestProbe);
}

} // namespace

extern "C" GDExtensionBool GDE_EXPORT firebase_test_library_init(
		GDExtensionInterfaceGetProcAddress p_get_proc_address, GDExtensionClassLibraryPtr p_library,
		GDExtensionInitialization *r_initialization) {
	GDExtensionBinding::InitObject init(p_get_proc_address, p_library, r_initialization);
	init.register_initializer(initialize_fixture);
	init.set_minimum_library_initialization_level(MODULE_INITIALIZATION_LEVEL_SCENE);
	return init.init();
}
