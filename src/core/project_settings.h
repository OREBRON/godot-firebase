#pragma once

#include <godot_cpp/classes/project_settings.hpp>

namespace godot_firebase {

// Project setting with its feature overrides such as "<name>.android" applied; `p_default` when unset.
// Same rule as Firebase._project_setting() in addons/firebase/core/firebase.gd.
inline godot::String project_setting(const godot::String &p_name, const godot::String &p_default) {
	auto *settings = godot::ProjectSettings::get_singleton();
	// get_setting_with_override() has no default and warns about an unset setting.
	if (!settings->has_setting(p_name)) {
		return p_default;
	}
	return settings->get_setting_with_override(p_name);
}

} // namespace godot_firebase
