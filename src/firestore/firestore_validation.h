#pragma once

#include <godot_cpp/variant/array.hpp>
#include <godot_cpp/variant/dictionary.hpp>
#include <godot_cpp/variant/string.hpp>

namespace godot_firebase::firestore_validation {

inline constexpr const char *kCursorKeys[] = { "start_at", "start_after", "end_at", "end_before" };
inline constexpr const char *kTag = "__firebase__";
inline constexpr const char *kArrayUnion = "array_union";
inline constexpr const char *kArrayRemove = "array_remove";

bool is_string(const godot::Variant &p_value);
bool is_list_op(const godot::String &p_op);
bool is_array_transform(const godot::Dictionary &p_value);
bool is_reserved_field_name(const godot::String &p_name, bool p_path);
bool is_document_path(const godot::String &p_path);
bool is_collection_path(const godot::String &p_path);
bool is_field_path(const godot::Variant &p_path);

godot::String validate_structure(const godot::Variant &p_value, int p_depth, bool p_document_root = false);
godot::String validate_query(const godot::Array &p_filters, const godot::Array &p_order_by, int64_t p_limit,
		const godot::Dictionary &p_cursor);

} // namespace godot_firebase::firestore_validation
