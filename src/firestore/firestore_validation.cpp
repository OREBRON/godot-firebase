#include "firestore_validation.h"

#include <limits>
#include <vector>

#include <godot_cpp/variant/packed_string_array.hpp>
#include <godot_cpp/variant/utility_functions.hpp>

using godot::Array;
using godot::Dictionary;
using godot::String;
using godot::Variant;

namespace godot_firebase::firestore_validation {

bool is_string(const Variant &p_value) {
	return p_value.get_type() == Variant::STRING || p_value.get_type() == Variant::STRING_NAME;
}

bool is_list_op(const String &p_op) {
	return p_op == "in" || p_op == "not-in" || p_op == "array-contains-any";
}

bool is_array_transform(const Dictionary &p_value) {
	const Variant tag = p_value.get(kTag, Variant());
	return is_string(tag) && (String(tag) == kArrayUnion || String(tag) == kArrayRemove);
}

namespace {

int segment_count(const String &p_path) {
	if (p_path.is_empty()) {
		return 0;
	}
	const godot::PackedStringArray segments = p_path.split("/");
	return segments.has("") ? 0 : static_cast<int>(segments.size());
}

// `p_path_keys` is true when the top-level keys are dotted update paths.
// Firestore's published map/array field depth limit. The document root is 0;
// tagged timestamp/transform dictionaries represent scalar FieldValues.
String validate_structure(const Variant &p_value, std::vector<Variant> &p_ancestors, int p_depth, bool p_document_root = false) {
	const Variant::Type type = p_value.get_type();
	if (type != Variant::DICTIONARY && type != Variant::ARRAY) {
		return type >= Variant::PACKED_INT32_ARRAY && type <= Variant::PACKED_STRING_ARRAY && p_depth > 20 ? String("data exceeds 20 map/array field levels") : String();
	}
	if (type == Variant::DICTIONARY && Dictionary(p_value).has(kTag) && !p_document_root) {
		// Array transform elements sit at the level of the field they change.
		const Variant elements = Dictionary(p_value).get("elements", Variant());
		return is_array_transform(p_value) && elements.get_type() == Variant::ARRAY ? validate_structure(elements, p_ancestors, p_depth) : String();
	}
	if (p_depth > 20) {
		return "data exceeds 20 map/array field levels";
	}
	for (const Variant &ancestor : p_ancestors) {
		if (godot::UtilityFunctions::is_same(p_value, ancestor)) {
			return "data contains a container cycle";
		}
	}
	p_ancestors.push_back(p_value);
	String reason;
	if (type == Variant::DICTIONARY) {
		const Dictionary map = p_value;
		const Array keys = map.keys();
		for (int64_t i = 0; i < keys.size(); ++i) {
			reason = validate_structure(map[keys[i]], p_ancestors, p_depth + 1);
			if (!reason.is_empty()) {
				break;
			}
		}
	} else {
		const Array items = p_value;
		for (int64_t i = 0; i < items.size(); ++i) {
			reason = validate_structure(items[i], p_ancestors, p_depth + 1);
			if (!reason.is_empty()) {
				break;
			}
		}
	}
	p_ancestors.pop_back();
	return reason;
}

bool is_reserved_segment(const String &p_segment) {
	return p_segment.begins_with("__") && p_segment.ends_with("__");
}

} // namespace

// Same rule as FirebaseValue.is_reserved_field_name(): the SDK aborts when a
// written field name begins and ends with "__". A `p_path` (update key) is
// dotted, so each segment is a field name; other map keys are literal names.
bool is_reserved_field_name(const String &p_name, bool p_path) {
	if (!p_path) {
		return is_reserved_segment(p_name);
	}
	const godot::PackedStringArray segments = p_name.split(".");
	for (int64_t i = 0; i < segments.size(); i++) {
		if (is_reserved_segment(segments[i])) {
			return true;
		}
	}
	return false;
}

bool is_document_path(const String &p_path) {
	const int count = segment_count(p_path);
	return count > 0 && count % 2 == 0;
}

bool is_collection_path(const String &p_path) {
	return segment_count(p_path) % 2 == 1;
}

bool is_field_path(const Variant &p_path) {
	if (!is_string(p_path)) {
		return false;
	}
	const String path = p_path;
	if (path.is_empty() || path.split(".").has("")) {
		return false;
	}
	for (const char *forbidden : { "~", "*", "/", "[", "]" }) {
		if (path.contains(forbidden)) {
			return false;
		}
	}
	return true;
}

String validate_structure(const Variant &p_value, int p_depth, bool p_document_root) {
	std::vector<Variant> ancestors;
	return validate_structure(p_value, ancestors, p_depth, p_document_root);
}

namespace {

bool is_document_id(const Variant &p_id) {
	return is_string(p_id) && !String(p_id).is_empty() && !String(p_id).contains("/");
}

// Same rules as FirebaseFirestore._validate_filters(); query_core ConflictingOps() permits
// several inequality, "in" and "array-contains-any" filters. The array-contains rules are the server's.
String validate_filters(const Array &p_filters) {
	int not_equal = 0;
	int not_in = 0;
	int array_contains = 0;
	bool array_contains_any = false;
	bool disjunctive = false;
	for (int64_t i = 0; i < p_filters.size(); ++i) {
		if (p_filters[i].get_type() != Variant::ARRAY) {
			return "filter must be [field path, op, value]";
		}
		const Array filter = p_filters[i];
		if (filter.size() != 3 || !is_field_path(filter[0]) || !is_string(filter[1])) {
			return "filter must be [field path, op, value]";
		}
		const String op = filter[1];
		if (op != "==" && op != "!=" && op != "<" && op != "<=" && op != ">" && op != ">=" && op != "array-contains" && !is_list_op(op)) {
			return "unknown filter operator " + op;
		}
		not_equal += op == "!=" ? 1 : 0;
		not_in += op == "not-in" ? 1 : 0;
		array_contains += op == "array-contains" ? 1 : 0;
		array_contains_any = array_contains_any || op == "array-contains-any";
		disjunctive = disjunctive || op == "in" || array_contains_any;
		Array values;
		if (is_list_op(op)) {
			const int64_t max_values = op == "not-in" ? 10 : 30;
			if (filter[2].get_type() != Variant::ARRAY || Array(filter[2]).is_empty() || Array(filter[2]).size() > max_values) {
				return op + String(" needs an array with 1-") + String::num_int64(max_values) + String(" values");
			}
			values = filter[2];
		} else {
			values.push_back(filter[2]);
		}
		const bool document_id = String(filter[0]) == "__name__";
		if (document_id && op.begins_with("array-contains")) {
			return "document IDs cannot use " + op;
		}
		for (int64_t j = 0; j < values.size(); ++j) {
			if (document_id && !is_document_id(values[j])) {
				return "document ID must be a non-empty string without '/'";
			}
		}
	}
	if (not_equal > 1 || not_in > 1) {
		return "a query supports only one != and one not-in filter";
	}
	if (not_in > 0 && (not_equal > 0 || disjunctive)) {
		return "not-in cannot be combined with !=, in or array-contains-any";
	}
	if (array_contains > 1 || (array_contains > 0 && array_contains_any)) {
		return "a query supports only one array-contains filter, not combined with array-contains-any";
	}
	return String();
}

// Same rules as FirebaseFirestore._validate_cursor(); value conversion is checked by build_query().
String validate_cursor(const Dictionary &p_cursor, const Array &p_order_by) {
	if ((p_cursor.has("start_at") && p_cursor.has("start_after")) || (p_cursor.has("end_at") && p_cursor.has("end_before"))) {
		return "a cursor has at most one start and one end";
	}
	const Array keys = p_cursor.keys();
	for (int64_t i = 0; i < keys.size(); ++i) {
		const Variant key = keys[i];
		const bool known = is_string(key) && (String(key) == kCursorKeys[0] || String(key) == kCursorKeys[1] || String(key) == kCursorKeys[2] || String(key) == kCursorKeys[3]);
		if (!known) {
			return "unknown cursor key";
		}
		// The SDKs abort on more values than explicit orders, or a bad document ID for __name__.
		const Variant values = p_cursor[key];
		if (values.get_type() != Variant::ARRAY || Array(values).is_empty() || Array(values).size() > p_order_by.size()) {
			return String(key) + " needs a value for each leading order_by field";
		}
		for (int64_t j = 0; j < Array(values).size(); ++j) {
			if (String(Array(p_order_by[j])[0]) == "__name__" && !is_document_id(Array(values)[j])) {
				return "document ID must be a non-empty string without '/'";
			}
		}
	}
	return String();
}

} // namespace

// Validate query shapes/combinations before any SDK builder can throw/abort.
String validate_query(const Array &p_filters, const Array &p_order_by, int64_t p_limit, const Dictionary &p_cursor) {
	const String reason = validate_filters(p_filters);
	if (!reason.is_empty()) {
		return reason;
	}
	for (int64_t i = 0; i < p_order_by.size(); ++i) {
		if (p_order_by[i].get_type() != Variant::ARRAY) {
			return "order must be [field path, asc | desc]";
		}
		const Array order = p_order_by[i];
		if (order.size() != 2 || !is_field_path(order[0]) || !is_string(order[1]) || (String(order[1]) != "asc" && String(order[1]) != "desc")) {
			return "order must be [field path, asc | desc]";
		}
	}
	if (p_limit > std::numeric_limits<int32_t>::max()) {
		return "limit must be at most 2147483647";
	}
	return validate_cursor(p_cursor, p_order_by);
}

} // namespace godot_firebase::firestore_validation
