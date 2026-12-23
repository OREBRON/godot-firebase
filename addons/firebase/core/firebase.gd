extends Node
## Autoload "Firebase". Starts the modules whose folders are present, for
## example `Firebase.auth` from auth/. A module whose folder was removed stays null.
## Module `x` has x/firebase_x.gd (API), x/firebase_x_mock.gd and the native
## class FirebaseXNative.
##
## Backend of each module:
## - its native class on iOS and Android, when built with that module;
## - its mock in the editor and on desktop (desktop libraries are empty stubs);
##   an exported game warns about each mock at startup;
## - none on mobile when native fails. Requests then fail with
##   FirebaseResult.ERR_UNAVAILABLE instead of silently losing data.

const ROOT := "res://addons/firebase/"
const MODULES: Array[String] = ["auth", "firestore", "storage", "database", "functions", "analytics", "remote_config", "crashlytics"]
## Modules whose SDK can use the local Firebase Emulator Suite. Each reads the
## project setting firebase/<module>/emulator_host: "host:port", "" (default) is off.
const EMULATOR_MODULES: Array[String] = ["auth", "firestore", "storage", "database", "functions"]

## Each is the module API (FirebaseAuth, FirebaseFirestore, ...) or null
## when the module folder is missing.
var auth: RefCounted
var firestore: RefCounted
var storage: RefCounted
var database: RefCounted
var functions: RefCounted
var analytics: RefCounted
var remote_config: RefCounted
var crashlytics: RefCounted
## Module name -> backend object (null when unavailable).
var backends: Dictionary[String, Object] = {}
## True in exported games, where a mock would silently replace Firebase.
var _exported := OS.has_feature("template")
## True in release exports, which ignore the emulator settings.
var _release := not OS.is_debug_build()


func _enter_tree() -> void:
	if backends.is_empty():
		setup(_create_backends())


## Wires module APIs to `module_backends` (name -> backend or null).
## Tests pass mocks, for example {"auth": FirebaseAuthMock.new()}. A backend
## for a module whose folder is missing is dropped with an error.
func setup(module_backends: Dictionary) -> void:
	backends.assign(module_backends)
	for module in MODULES:
		var api: RefCounted = null
		var path := _api_path(module)
		if backends.has(module) and not ResourceLoader.exists(path):
			push_error("Firebase: %s backend given but %s is missing; %s unavailable" % [module, path, module])
			backends.erase(module)
		if backends.has(module):
			api = load(path).new(FirebaseRequests.new(backends[module]))
		set(module, api)


func is_available(module: String) -> bool:
	return backends.get(module) != null


func is_mock(module: String) -> bool:
	return backends.get(module) is FirebaseMockModule


func _create_backends() -> Dictionary:
	var native_app := _start_native_app()
	var created := {}
	for module in MODULES:
		if ResourceLoader.exists(_api_path(module)):
			created[module] = _create_backend(module, native_app)
	return created


static func native_class_name(module: String) -> StringName:
	return StringName("Firebase%sNative" % module.capitalize().replace(" ", ""))


func _create_backend(module: String, native_app: bool) -> Object:
	var arguments: Array = []
	if module == "database":
		var persistence: Variant = _project_setting("firebase/database/persistence_enabled", false)
		if not persistence is bool:
			push_error("Firebase: firebase/database/persistence_enabled must be a bool; Database unavailable")
			return null
		arguments.append(persistence)
	if module in EMULATOR_MODULES:
		var emulator: Variant = _emulator_host(module)
		if emulator == null:
			return null
		arguments.append(emulator)
	var native_class := native_class_name(module)
	if native_app and ClassDB.class_exists(native_class):
		var native: Object = ClassDB.instantiate(native_class)
		var error: int = native.callv("initialize", arguments)
		if error == OK:
			return native
		push_warning("Firebase: %s initialize failed (%s)" % [module, error_string(error)])
	if OS.has_feature("mobile"):
		push_error("Firebase: %s unavailable; its requests will fail" % module)
		return null
	if _exported:
		push_warning("Firebase: %s uses the in-memory mock; data never reaches Firebase and is lost on exit" % module)
	var mock: Object = load(_api_path(module).replace(".gd", "_mock.gd")).new()
	mock.callv("initialize", arguments)
	return mock


## The setting with its feature overrides such as "<setting>.android" applied;
## `fallback` when unset. Native project_setting() repeats this rule.
static func _project_setting(setting: String, fallback: Variant) -> Variant:
	# get_setting_with_override() has no default and warns about an unset setting.
	if not ProjectSettings.has_setting(setting):
		return fallback
	return ProjectSettings.get_setting_with_override(setting)


## The emulator "host:port" of `module`; "" when unset or in a release export;
## null when the setting is invalid, which leaves the module unavailable.
func _emulator_host(module: String) -> Variant:
	var setting := "firebase/%s/emulator_host" % module
	var value: Variant = _project_setting(setting, "")
	if value is String and value.is_empty():
		return ""
	if _release:
		# A forgotten development setting must not send players to a developer machine.
		push_warning("Firebase: release builds ignore %s; %s uses the Firebase project" % [setting, module])
		return ""
	if not _is_valid_emulator_host(value):
		push_error("Firebase: %s must be \"host:port\" without a scheme, for example \"10.0.2.2:9099\"; %s unavailable" % [setting, module])
		return null
	return value


## FirebaseModuleNative::parse_emulator_host() repeats this rule.
static func _is_valid_emulator_host(value: Variant) -> bool:
	if not value is String:
		return false
	var colon: int = value.rfind(":")
	var port: String = value.substr(colon + 1)
	if colon <= 0 or value.left(colon).contains("/") or port.length() > 5:
		return false
	var number := port.to_int()
	# Plain decimal 1..65535: no sign, leading zero or other characters.
	return port == str(number) and number >= 1 and number <= 65535


func _start_native_app() -> bool:
	if not ClassDB.class_exists(&"FirebaseAppNative"):
		return false
	var error: int
	if OS.has_feature("android"):
		var runtime := Engine.get_singleton("AndroidRuntime")
		if runtime == null:
			push_error("Firebase: AndroidRuntime is unavailable")
			return false
		var wrapper := Engine.get_singleton("JavaClassWrapper")
		if wrapper == null:
			push_error("Firebase: JavaClassWrapper is unavailable")
			return false
		var bridge: Object = wrapper.wrap("org.godotengine.godotfirebase.FirebaseBridge")
		if bridge == null:
			push_error("Firebase: Android bridge is unavailable")
			return false
		var activity: Object = runtime.getActivity()
		var config := FirebaseAndroidConfig.packed_options(activity.getPackageName())
		if config.error != OK:
			push_error("Firebase: %s" % config.message)
			return false
		var options: Dictionary = config.options
		error = bridge.initialize(activity, options.app_id, options.api_key, options.project_id,
				options.storage_bucket, options.database_url, options.messaging_sender_id)
	else:
		error = ClassDB.class_call_static(&"FirebaseAppNative", &"initialize")
	if error != OK and error != ERR_ALREADY_IN_USE:
		push_warning("Firebase: app initialize failed (%s)" % error_string(error))
		return false
	return true


func _api_path(module: String) -> String:
	return ROOT + "%s/firebase_%s.gd" % [module, module]
