extends FirebaseTest

func _run() -> void:
	_core_conversion()
	_project_settings()
	_firestore_guards()
	await _worker_delivery()


func _core_conversion() -> void:
	var shared := {"string": &"🧪 中文", "integer": 9223372036854775807}
	var input := {&"shared": [shared, shared], "packed": PackedFloat64Array([0.25]), "flag": true, "null": null}
	var result := FirebaseNativeTestProbe.round_trip(input)
	var expected := {"shared": [{"string": "🧪 中文", "integer": 9223372036854775807}, {"string": "🧪 中文", "integer": 9223372036854775807}], "packed": [0.25], "flag": true, "null": null}
	check(result.error.is_empty() and result.value == expected, "real core converter round-trip preserves type and value")
	check(typeof(result.value.shared[0].integer) == TYPE_INT and typeof(result.value.packed[0]) == TYPE_FLOAT, "numeric Firebase types stay distinct")
	var cycle: Array = []
	cycle.append(cycle)
	_reject_core(cycle, "cycle")
	cycle.clear()
	var deep: Variant = true
	for i in 100:
		deep = [deep]
	check(FirebaseNativeTestProbe.round_trip(deep).error.is_empty(), "100 container levels are valid")
	_reject_core([deep], "100 container levels")
	_reject_core({"invalid": INF}, "finite")
	_reject_core({7: "value"}, "keys must be strings")
	_reject_core(Vector2.ONE, "unsupported type")

	var inbound: Dictionary = FirebaseNativeTestProbe.decode_sdk_data()
	check(inbound.blob == PackedByteArray([0, 127, 255]), "real Firebase blob becomes PackedByteArray")
	check(inbound.size() == 3 and inbound.normal == "kept", "invalid SDK dictionary key cannot replace a valid key")
	deep = inbound.deep
	for i in 63:
		check(deep is Array and deep.size() == 1, "inbound levels within cap remain arrays")
		if not deep is Array or deep.size() != 1:
			return
		deep = deep[0]
	check(deep == null, "inbound conversion caps SDK containers at 64 levels")


func _reject_core(value: Variant, reason: String) -> void:
	var result := FirebaseNativeTestProbe.round_trip(value)
	check(reason in result.error and result.sdk_is_null and result.value == null, "real core rejects %s and clears output" % reason)


func _project_settings() -> void:
	var setting := "firebase/functions/region"
	check(FirebaseNativeTestProbe.project_setting(setting, "us-central1") == "us-central1", "unset setting uses the default")
	ProjectSettings.set_setting(setting, "europe-west1")
	check(FirebaseNativeTestProbe.project_setting(setting, "us-central1") == "europe-west1", "base setting applies")
	ProjectSettings.set_setting(setting + ".debug", "asia-east1")
	check(FirebaseNativeTestProbe.project_setting(setting, "us-central1") == "asia-east1", "feature override applies")
	ProjectSettings.clear(setting + ".debug")
	ProjectSettings.clear(setting)


func _worker_delivery() -> void:
	var source := FirebaseNativeTestProbe.new()
	var delivered: Array[int] = []
	source.worker_event.connect(func(payload: int) -> void:
		check(OS.get_thread_caller_id() == OS.get_main_thread_id(), "native event delivered on the main thread")
		delivered.append(payload)
	)
	source.set_generation(1)
	source.queue_worker_event(1, 10)
	source.set_generation(2)
	source.queue_worker_event(2, 20)
	check(delivered.is_empty(), "worker events are queued until the engine pumps deferred calls")

	var released := FirebaseNativeTestProbe.new()
	released.worker_event.connect(func(_payload: int) -> void: delivered.append(30))
	released.queue_worker_event(0, 30)
	released = null
	await process_frame
	await process_frame
	check(delivered == [20], "stale generations and released receivers drop their queued events")


func _firestore_guards() -> void:
	var probe := FirebaseNativeTestProbe
	check(probe.validate_query([["__name__", "in", ["doc-1", "doc-2"]]], [["__name__", "asc"]], 5, {"start_at": ["doc-1"]}).is_empty(), "accepts a valid query")
	check("not-in cannot" in probe.validate_query([["name", "not-in", ["x"]], ["name", "!=", "y"]], [], 0, {}), "rejects conflicting filters")
	check("document ID" in probe.validate_query([["__name__", "==", "a/b"]], [], 0, {}), "rejects invalid document IDs")
	check("leading order_by" in probe.validate_query([], [], 0, {"start_at": [1]}), "rejects cursor without explicit order")
	check("at most one start" in probe.validate_query([], [["x", "asc"]], 0, {"start_at": [1], "start_after": [2]}), "rejects conflicting cursor bounds")
	check("2147483647" in probe.validate_query([], [], 2147483648, {}), "rejects a limit outside SDK int range")
	check("order must be" in probe.validate_query([], [["bad..field", "asc"]], 1, {}), "rejects an invalid order field path")

	var subtree := {"value": 2}
	check(probe.validate_structure({"left": subtree, "right": subtree}, 0, true).is_empty(), "accepts shared Firestore subtrees")
	var cycle: Dictionary = {}
	cycle["self"] = cycle
	check("cycle" in probe.validate_structure(cycle, 0, true), "rejects a cyclic Firestore map")
	cycle.clear()
	var nested: Variant = {"leaf": 1}
	for i in 20:
		nested = {"nested": nested}
	check(probe.validate_structure(nested, 0, true).is_empty(), "accepts 20 Firestore map field levels")
	check("20 map/array" in probe.validate_structure({"outer": nested}, 0, true), "rejects 21 Firestore map field levels")
