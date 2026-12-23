extends FirebaseTest


func _run() -> void:
	check(FirebaseValue.is_document_path("users/u1"), "two segments is a document")
	check(FirebaseValue.is_document_path("users/u1/saves/main"), "four segments is a document")
	check(not FirebaseValue.is_document_path("users"), "one segment is not a document")
	check(not FirebaseValue.is_document_path("users//main"), "empty segment is rejected")
	check(not FirebaseValue.is_document_path(""), "empty path is rejected")
	check(FirebaseValue.is_collection_path("users/u1/saves"), "three segments is a collection")
	check(not FirebaseValue.is_collection_path("users/u1"), "two segments is not a collection")

	var stamp := FirebaseValue.timestamp(1700000000.25)
	check(stamp.seconds == 1700000000 and stamp.nanos == 250000000, "timestamp splits seconds and nanos")
	check(is_equal_approx(FirebaseValue.to_unix_seconds(stamp), 1700000000.25), "timestamp converts back")
	var before_epoch := FirebaseValue.timestamp(-0.5)
	check(before_epoch.seconds == -1 and before_epoch.nanos == 500000000, "negative timestamp keeps nanos positive")
	var just_before_epoch := FirebaseValue.timestamp(-1e-17)
	check(just_before_epoch.seconds == 0 and just_before_epoch.nanos == 0, "a fraction that rounds up to 1.0 carries into the next second")
	check(FirebaseValue.validate_data({"t": just_before_epoch}, false).is_empty(), "a carried timestamp is valid")

	var valid := {
		"name": "Ada", "level": 3, "score": 1.5, "flags": [true, false], "bytes": PackedByteArray([1, 2]),
		"nested": {"at": FirebaseValue.server_timestamp()}, "coins": FirebaseValue.increment(5), "none": null,
	}
	check(FirebaseValue.validate_data(valid, false).is_empty(), "plain values, maps and sentinels are valid")
	check(not FirebaseValue.validate_data({"grid": [[1, 2]]}, false).is_empty(), "nested arrays are rejected")
	check(not FirebaseValue.validate_data({"items": [FirebaseValue.server_timestamp()]}, false).is_empty(), "sentinel inside array is rejected")
	check(not FirebaseValue.validate_data({"pos": Vector2.ONE}, false).is_empty(), "Vector2 is rejected")
	check(not FirebaseValue.validate_data({1: "x"}, false).is_empty(), "non-string key is rejected")
	check(not FirebaseValue.validate_data({"old": FirebaseValue.delete_field()}, false).is_empty(), "delete needs update or merge")
	check(FirebaseValue.validate_data({"old": FirebaseValue.delete_field()}, true).is_empty(), "delete is valid in a merge set")
	check(FirebaseValue.validate_data({"m": {"old": FirebaseValue.delete_field(), "n": {"old": FirebaseValue.delete_field()}}}, true).is_empty(), "nested delete is valid in a merge set")
	check(not FirebaseValue.validate_data({"m": {"old": FirebaseValue.delete_field()}}, false).is_empty(), "nested delete needs a merge set")
	check(not FirebaseValue.validate_data({"m": {"items": [{"old": FirebaseValue.delete_field()}]}}, true).is_empty(), "delete in a map inside an array is rejected in a merge set")
	check(FirebaseValue.validate_update_data({"m.old": FirebaseValue.delete_field()}).is_empty(), "delete is valid as an update value")
	check(not FirebaseValue.validate_update_data({"m": {"old": FirebaseValue.delete_field()}}).is_empty(), "delete nested in an update value is rejected")
	check(not FirebaseValue.validate_data({"t": {FirebaseValue.TAG: "nope"}}, false).is_empty(), "unknown tag is rejected")

	check(FirebaseValue.validate_filter_value("in", [1, 2]).is_empty(), "'in' accepts a short array")
	check(not FirebaseValue.validate_filter_value("in", []).is_empty(), "'in' rejects an empty array")
	check(not FirebaseValue.validate_filter_value("in", range(31)).is_empty(), "'in' rejects more than 30 values")
	check(not FirebaseValue.validate_filter_value("==", FirebaseValue.server_timestamp()).is_empty(), "server_timestamp() is rejected in a query")
	check(not FirebaseValue.validate_filter_value("==", FirebaseValue.increment(1)).is_empty(), "increment() is rejected in a query")
	check(not FirebaseValue.validate_filter_value("in", [FirebaseValue.delete_field()]).is_empty(), "delete_field() is rejected in a query")
	check(not FirebaseValue.validate_filter_value("==", {"at": FirebaseValue.server_timestamp()}).is_empty(), "sentinel nested in a query map is rejected")
	check(FirebaseValue.validate_filter_value("==", FirebaseValue.timestamp(0)).is_empty(), "timestamp is valid in a query")
	check(not FirebaseValue.validate_data({"items": [{"at": FirebaseValue.server_timestamp()}]}, false).is_empty(), "sentinel in a map inside an array is rejected")

	check(FirebaseValue.is_field_path("profile.level"), "dotted field path is valid")
	check(not FirebaseValue.is_field_path(""), "empty field path is rejected")
	check(not FirebaseValue.is_field_path("a..b") and not FirebaseValue.is_field_path(".a") and not FirebaseValue.is_field_path("a."), "empty field path segment is rejected")
	check(not FirebaseValue.is_field_path("a/b") and not FirebaseValue.is_field_path("a[0]") and not FirebaseValue.is_field_path("*"), "field path with ~*/[] is rejected")
	check(not FirebaseValue.is_field_path(3), "non-string field path is rejected")
	check(FirebaseValue.validate_update_data({"profile.level": 2}).is_empty(), "dotted update key is valid")
	check(not FirebaseValue.validate_update_data({"a/b": 2}).is_empty(), "update key with '/' is rejected")

	for reserved in ["__x__", "__", "___"]:
		check(not FirebaseValue.validate_data({reserved: 1}, false).is_empty(), "reserved field name is rejected: %s" % reserved)
		check(not FirebaseValue.validate_data({reserved: FirebaseValue.delete_field()}, true).is_empty(), "reserved merge-set field is rejected: %s" % reserved)
		check(not FirebaseValue.validate_data({"m": {reserved: 1}}, false).is_empty(), "nested reserved field name is rejected: %s" % reserved)
		check(not FirebaseValue.validate_data({"items": [{reserved: 1}]}, false).is_empty(), "reserved field name in an array map is rejected: %s" % reserved)
		check(not FirebaseValue.validate_update_data({reserved: 1}).is_empty(), "reserved update key is rejected: %s" % reserved)
		check(not FirebaseValue.validate_update_data({"profile.%s" % reserved: 1}).is_empty(), "reserved update path segment is rejected: %s" % reserved)
		check(not FirebaseValue.validate_update_data({"%s.level" % reserved: FirebaseValue.delete_field()}).is_empty(), "reserved segment of a deleted update path is rejected: %s" % reserved)
		check(not FirebaseValue.validate_update_data({"profile": {reserved: 1}}).is_empty(), "reserved name in an update value map is rejected: %s" % reserved)
	check(not FirebaseValue.validate_data({FirebaseValue.TAG: FirebaseValue.TIMESTAMP, "seconds": 0}, false).is_empty(), "tag key at the document root is a reserved field name")
	check(FirebaseValue.validate_data({"__x": 1, "x__": 2, "_x_": 3}, false).is_empty(), "names with one reserved edge are valid")
	# Like the SDK: set keys and value-map keys are literal names; only update keys are dotted paths.
	check(FirebaseValue.validate_data({"a.__x__": 1, "__x__.a": 2, "m": {"b.__y__": 3}}, false).is_empty(), "literal names with a reserved-looking dotted part are valid")
	check(FirebaseValue.validate_update_data({"__a.b__": 1, "m": {"c.__d__": 2}}).is_empty(), "update paths are checked segment by segment")
	check(FirebaseValue.is_reserved_field_name("__x__") and not FirebaseValue.is_reserved_field_name("a.__x__"), "a literal name is checked as a whole")
	check(FirebaseValue.is_reserved_field_name("a.__x__", true) and not FirebaseValue.is_reserved_field_name("__a.b__", true), "a path is checked segment by segment")
	check(FirebaseValue.validate_filter_value("==", {"__x__": 1}).is_empty(), "reserved names are allowed in query values")
	check(FirebaseValue.validate_filter_value("in", [{"__x__": 1}]).is_empty(), "reserved names are allowed in 'in' values")
	check(FirebaseValue.validate_filter_value("==", [{"m": {"__x__": 1}}]).is_empty(), "reserved names are allowed in nested query maps")
	check(FirebaseValue.is_field_path("__name__"), "reserved names are allowed in query field paths")

	check(not FirebaseValue.validate_data({"t": {FirebaseValue.TAG: 5}}, false).is_empty(), "numeric tag is rejected")
	check(not FirebaseValue.validate_data({"t": {FirebaseValue.TAG: ""}}, false).is_empty(), "empty tag is rejected")

	var first := {FirebaseValue.TAG: FirebaseValue.TIMESTAMP, "seconds": -62135596800, "nanos": 0}
	var last := {FirebaseValue.TAG: FirebaseValue.TIMESTAMP, "seconds": 253402300799, "nanos": 999999999}
	check(FirebaseValue.validate_data({"t": first, "u": last}, false).is_empty(), "timestamp range bounds are valid")
	check(not FirebaseValue.validate_data({"t": {FirebaseValue.TAG: FirebaseValue.TIMESTAMP, "seconds": -62135596801}}, false).is_empty(), "timestamp before year 1 is rejected")
	check(not FirebaseValue.validate_data({"t": {FirebaseValue.TAG: FirebaseValue.TIMESTAMP, "seconds": 253402300800}}, false).is_empty(), "timestamp after year 9999 is rejected")
	check(not FirebaseValue.validate_filter_value(">", {FirebaseValue.TAG: FirebaseValue.TIMESTAMP, "seconds": 253402300800}).is_empty(), "out of range timestamp is rejected in a query")
	check(not FirebaseValue.validate_data({"t": {FirebaseValue.TAG: FirebaseValue.TIMESTAMP, "seconds": 0, "nanos": 1000000000}}, false).is_empty(), "nanos out of range is rejected")

	var spot := FirebaseValue.geo_point(41.0, 29.0)
	check(spot == {FirebaseValue.TAG: FirebaseValue.GEO_POINT, "latitude": 41.0, "longitude": 29.0}, "geo_point builds the tagged dictionary")
	check(FirebaseValue.document_reference("users/u1") == {FirebaseValue.TAG: FirebaseValue.REFERENCE, "path": "users/u1"}, "document_reference builds the tagged dictionary")
	var places := {"corner": FirebaseValue.geo_point(-90, 180), "ints": {FirebaseValue.TAG: FirebaseValue.GEO_POINT, "latitude": 1, "longitude": 2}, "home": spot, "owner": FirebaseValue.document_reference("users/u1"), "list": [spot, FirebaseValue.document_reference("a/b/c/d")]}
	check(FirebaseValue.validate_data(places, false).is_empty(), "geo points and references are valid, also inside arrays")
	check(FirebaseValue.validate_filter_value("in", [spot, FirebaseValue.document_reference("users/u1")]).is_empty(), "geo points and references are valid in a query")
	for bad in [FirebaseValue.geo_point(90.5, 0), FirebaseValue.geo_point(0, -180.5), FirebaseValue.geo_point(NAN, 0), {FirebaseValue.TAG: FirebaseValue.GEO_POINT, "latitude": "1", "longitude": 0}, {FirebaseValue.TAG: FirebaseValue.GEO_POINT, "latitude": 1}]:
		check(not FirebaseValue.validate_data({"p": bad}, false).is_empty(), "invalid geo_point is rejected: %s" % str(bad))
	for bad in [FirebaseValue.document_reference("users"), FirebaseValue.document_reference("users//u1"), FirebaseValue.document_reference(""), {FirebaseValue.TAG: FirebaseValue.REFERENCE, "path": 3}]:
		check(not FirebaseValue.validate_data({"r": bad}, false).is_empty(), "invalid reference is rejected: %s" % str(bad))

	var shared := {"level": 3}
	check(FirebaseValue.validate_data({"a": shared, "b": shared}, false).is_empty(), "shared non-cyclic subtrees are valid")
	var nested: Variant = 1
	for i in range(20):
		nested = {"child": nested}
	check(FirebaseValue.validate_data({"root": nested}, false).is_empty(), "twenty field container levels are valid")
	nested = {"child": nested}
	check(not FirebaseValue.validate_data({"root": nested}, false).is_empty(), "twenty-one field container levels are rejected")
	var cycle: Dictionary = {}
	cycle["self"] = cycle
	check(not FirebaseValue.validate_data(cycle, false).is_empty(), "map cycle is rejected")
	cycle.clear()

	_list_filters()
	_array_transforms()


func _list_filters() -> void:
	for op in ["not-in", "array-contains-any"]:
		check(FirebaseValue.validate_filter_value(op, [1, "a", null]).is_empty(), "%s accepts a list of values" % op)
		check(not FirebaseValue.validate_filter_value(op, []).is_empty(), "%s rejects an empty list" % op)
		check(not FirebaseValue.validate_filter_value(op, 1).is_empty(), "%s rejects a single value" % op)
		check(not FirebaseValue.validate_filter_value(op, [[1]]).is_empty(), "%s rejects arrays in the list" % op)
		check(not FirebaseValue.validate_filter_value(op, [FirebaseValue.server_timestamp()]).is_empty(), "%s rejects write-only values" % op)
	check(FirebaseValue.validate_filter_value("array-contains-any", range(30)).is_empty(), "array-contains-any accepts 30 values")
	check(not FirebaseValue.validate_filter_value("array-contains-any", range(31)).is_empty(), "array-contains-any rejects more than 30 values")
	check(FirebaseValue.validate_filter_value("not-in", range(10)).is_empty(), "not-in accepts 10 values")
	check(not FirebaseValue.validate_filter_value("not-in", range(11)).is_empty(), "not-in rejects more than 10 values")


func _array_transforms() -> void:
	check(FirebaseValue.array_union(["a"]) == {FirebaseValue.TAG: FirebaseValue.ARRAY_UNION, "elements": ["a"]}, "array_union builds the tagged dictionary")
	check(FirebaseValue.array_remove([1]) == {FirebaseValue.TAG: FirebaseValue.ARRAY_REMOVE, "elements": [1]}, "array_remove builds the tagged dictionary")
	var elements := [1, "a", null, {"k": [2]}, FirebaseValue.timestamp(0), FirebaseValue.geo_point(1, 2), PackedByteArray([1])]
	for transform in [FirebaseValue.array_union(elements), FirebaseValue.array_remove(elements), FirebaseValue.array_union([])]:
		var tag := FirebaseValue.tag_of(transform)
		check(FirebaseValue.validate_data({"tags": transform}, false).is_empty(), "%s is valid in a set" % tag)
		check(FirebaseValue.validate_data({"m": {"tags": transform}}, true).is_empty(), "%s is valid in a nested merge-set map" % tag)
		check(FirebaseValue.validate_update_data({"m.tags": transform}).is_empty(), "%s is valid in an update" % tag)
		check(not FirebaseValue.validate_data({"tags": [transform]}, false).is_empty(), "%s is rejected inside an array" % tag)
		check(not FirebaseValue.validate_filter_value("==", transform).is_empty(), "%s is rejected in a query" % tag)
	for bad in [
		[[1]],
		[PackedInt32Array([1])],
		[FirebaseValue.server_timestamp()],
		[FirebaseValue.increment(1)],
		[FirebaseValue.delete_field()],
		[FirebaseValue.array_union([1])],
		[{"__x__": 1}],
		[Vector2.ONE],
	]:
		check(not FirebaseValue.validate_data({"tags": FirebaseValue.array_union(bad)}, false).is_empty(), "invalid array_union element is rejected: %s" % str(bad))
	check(not FirebaseValue.validate_data({"tags": {FirebaseValue.TAG: FirebaseValue.ARRAY_REMOVE, "elements": "a"}}, false).is_empty(), "array_remove needs an Array")
	check(not FirebaseValue.validate_data({"tags": {FirebaseValue.TAG: FirebaseValue.ARRAY_UNION}}, false).is_empty(), "array_union needs elements")
	var nested: Variant = 1
	for i in range(19):
		nested = {"child": nested}
	check(FirebaseValue.validate_data({"tags": FirebaseValue.array_union([nested])}, false).is_empty(), "array_union elements may fill the remaining field levels")
	check(not FirebaseValue.validate_data({"tags": FirebaseValue.array_union([{"child": nested}])}, false).is_empty(), "array_union elements count toward the 20 field levels")
	var looping := FirebaseValue.array_union([])
	looping.elements.append({"loop": looping})
	check(not FirebaseValue.validate_data({"tags": looping}, false).is_empty(), "a cycle through array_union elements is rejected")
	looping.elements.clear()
