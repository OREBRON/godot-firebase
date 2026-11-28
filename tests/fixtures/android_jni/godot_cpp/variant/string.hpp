#pragma once

// Covers only the link-time String dependency. The cache test never uses these conversions.
namespace godot {
struct Char16String {
  const char16_t *get_data() const { return u""; }
  int length() const { return 0; }
};
struct String {
  Char16String utf16() const { return {}; }
  static String utf16(const char16_t *, int) { return {}; }
};
}
