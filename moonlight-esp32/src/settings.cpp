#include "settings.h"

#include <LittleFS.h>

#include <set>

#include "schedule.h"

static const char* CONFIG_PATH = "/config.json";

ml::RGB Settings::moon_color() const {
  ml::RGB c;
  if (color_hex && ml::hex_to_rgb(*color_hex, c)) return c;
  return ml::kelvin_to_rgb(color_temp_k);
}

static ml::RGB rgb(const std::string& hex) {
  ml::RGB c;
  ml::hex_to_rgb(hex, c);
  return c;
}

ml::ClockStyle Settings::clock_style() const {
  ml::ClockStyle s;
  s.hour_color = rgb(clock_hour_color);
  s.minute_color = rgb(clock_minute_color);
  s.second_color = rgb(clock_second_color);
  s.marker_color = rgb(clock_marker_color);
  s.flash_color = rgb(clock_flash_color);
  s.show_seconds = clock_seconds;
  s.hour_width = clock_hour_width;
  s.minute_width = clock_minute_width;
  s.second_tail = clock_second_tail;
  s.smooth = clock_smooth;
  s.markers = clock_markers;
  s.flash = clock_flash;
  s.moon_level = clock_moon_level;
  return s;
}

std::string Settings::validate() const {
  if (led_count < 1 || led_count > 1000) return "led_count must be between 1 and 1000";
  if (!(brightness >= 0.0 && brightness <= 1.0)) return "brightness must be between 0 and 1";
  if (power_limit_amps && !(*power_limit_amps >= 0.5 && *power_limit_amps <= 200))
    return "power limit must be between 0.5 and 200 A";
  if (color_temp_k < 1000 || color_temp_k > 40000) return "color_temp_k must be between 1000 and 40000";
  ml::RGB c;
  if (color_hex && !color_hex->empty() && !ml::hex_to_rgb(*color_hex, c)) return "invalid hex color: " + *color_hex;
  int m;
  if (!ml::parse_hhmm(on_time, m)) return "time must be HH:MM, got " + on_time;
  if (!ml::parse_hhmm(off_time, m)) return "time must be HH:MM, got " + off_time;
  if (location_source != "search" && location_source != "auto" && location_source != "device")
    return "location_source must be search, auto or device";
  if (latitude && !(*latitude >= -90 && *latitude <= 90)) return "latitude out of range";
  if (longitude && !(*longitude >= -180 && *longitude <= 180)) return "longitude out of range";
  if (location_source == "device" && (!latitude || !longitude)) return "device location needs latitude and longitude";
  for (const std::string* hex : {&clock_hour_color, &clock_minute_color, &clock_second_color, &clock_marker_color,
                                 &clock_flash_color})
    if (!ml::hex_to_rgb(*hex, c)) return "invalid hex color: " + *hex;
  if (clock_hour_width < 1 || clock_hour_width > 5 || clock_minute_width < 1 || clock_minute_width > 5)
    return "clock hand width must be between 1 and 5";
  if (clock_second_tail < 0 || clock_second_tail > 10) return "second hand tail must be between 0 and 10";
  if (clock_markers != "off" && clock_markers != "quarters" && clock_markers != "hours")
    return "clock_markers must be off, quarters or hours";
  if (clock_flash != "off" && clock_flash != "pulse" && clock_flash != "ripple")
    return "clock_flash must be off, pulse or ripple";
  if (!(clock_moon_level >= 0.0 && clock_moon_level <= 1.0)) return "clock_moon_level must be between 0 and 1";
  return "";
}

template <typename T>
static void put(JsonObject obj, const char* key, const std::optional<T>& v) {
  if (v)
    obj[key] = *v;
  else
    obj[key] = nullptr;
}

void Settings::to_json(JsonObject o) const {
  o["led_count"] = led_count;
  o["gpio_pin"] = gpio_pin;
  put(o, "button_pin", button_pin);
  o["brightness"] = brightness;
  put(o, "power_limit_amps", power_limit_amps);
  o["color_temp_k"] = color_temp_k;
  put(o, "color_hex", color_hex);
  o["location_source"] = location_source;
  o["location_query"] = location_query;
  o["country"] = country;
  put(o, "location_name", location_name);
  put(o, "latitude", latitude);
  put(o, "longitude", longitude);
  put(o, "timezone", timezone);
  o["schedule_enabled"] = schedule_enabled;
  o["on_time"] = on_time;
  o["off_time"] = off_time;
  o["clock_enabled"] = clock_enabled;
  o["clock_seconds"] = clock_seconds;
  o["clock_hour_color"] = clock_hour_color;
  o["clock_minute_color"] = clock_minute_color;
  o["clock_second_color"] = clock_second_color;
  o["clock_hour_width"] = clock_hour_width;
  o["clock_minute_width"] = clock_minute_width;
  o["clock_second_tail"] = clock_second_tail;
  o["clock_smooth"] = clock_smooth;
  o["clock_markers"] = clock_markers;
  o["clock_marker_color"] = clock_marker_color;
  o["clock_flash"] = clock_flash;
  o["clock_flash_color"] = clock_flash_color;
  o["clock_moon_level"] = clock_moon_level;
}

// --- reading JSON --------------------------------------------------------------------------

namespace {

enum Kind { INT, NUM, STR, BOOL };

struct Field {
  const char* key;
  Kind kind;
  bool nullable;
  bool editable;  // may the settings page change it? (EDITABLE in web.py)
};

const Field FIELDS[] = {
    {"led_count", INT, false, true},          {"gpio_pin", INT, false, false},
    {"button_pin", INT, true, false},         {"brightness", NUM, false, true},
    {"power_limit_amps", NUM, true, true},    {"color_temp_k", INT, false, true},
    {"color_hex", STR, true, true},           {"location_source", STR, false, true},
    {"location_query", STR, false, true},     {"country", STR, false, true},
    {"location_name", STR, true, false},      {"latitude", NUM, true, true},
    {"longitude", NUM, true, true},           {"timezone", STR, true, false},
    {"schedule_enabled", BOOL, false, true},  {"on_time", STR, false, true},
    {"off_time", STR, false, true},
    {"clock_enabled", BOOL, false, true},     {"clock_seconds", BOOL, false, true},
    {"clock_hour_color", STR, false, true},   {"clock_minute_color", STR, false, true},
    {"clock_second_color", STR, false, true}, {"clock_hour_width", INT, false, true},
    {"clock_minute_width", INT, false, true}, {"clock_second_tail", INT, false, true},
    {"clock_smooth", BOOL, false, true},      {"clock_markers", STR, false, true},
    {"clock_marker_color", STR, false, true}, {"clock_flash", STR, false, true},
    {"clock_flash_color", STR, false, true},  {"clock_moon_level", NUM, false, true},
};

const Field* find_field(const char* key) {
  for (const Field& f : FIELDS)
    if (strcmp(f.key, key) == 0) return &f;
  return nullptr;
}

bool type_ok(const Field& f, JsonVariantConst v) {
  if (v.isNull()) return f.nullable;
  if (v.is<bool>()) return f.kind == BOOL;
  switch (f.kind) {
    case INT: return v.is<long long>();
    case NUM: return v.is<double>();
    case STR: return v.is<const char*>();
    case BOOL: return false;
  }
  return false;
}

std::string trimmed(const char* s) {
  std::string v = s ? s : "";
  size_t a = v.find_first_not_of(" \t\r\n"), b = v.find_last_not_of(" \t\r\n");
  return a == std::string::npos ? "" : v.substr(a, b - a + 1);
}

// Assign one (type-checked) value.
void assign(Settings& s, const char* key, JsonVariantConst v) {
  auto opt_str = [&](std::optional<std::string>& dst) {
    if (v.isNull()) dst.reset(); else dst = trimmed(v.as<const char*>());
  };
  auto opt_num = [&](std::optional<double>& dst) {
    if (v.isNull()) dst.reset(); else dst = v.as<double>();
  };
  std::string k = key;
  if (k == "led_count") s.led_count = v.as<int>();
  else if (k == "gpio_pin") s.gpio_pin = v.as<int>();
  else if (k == "button_pin") { if (v.isNull()) s.button_pin.reset(); else s.button_pin = v.as<int>(); }
  else if (k == "brightness") s.brightness = v.as<double>();
  else if (k == "power_limit_amps") opt_num(s.power_limit_amps);
  else if (k == "color_temp_k") s.color_temp_k = v.as<int>();
  else if (k == "color_hex") { opt_str(s.color_hex); if (s.color_hex && s.color_hex->empty()) s.color_hex.reset(); }
  else if (k == "location_source") s.location_source = trimmed(v.as<const char*>());
  else if (k == "location_query") s.location_query = trimmed(v.as<const char*>());
  else if (k == "country") s.country = trimmed(v.as<const char*>());
  else if (k == "location_name") opt_str(s.location_name);
  else if (k == "latitude") opt_num(s.latitude);
  else if (k == "longitude") opt_num(s.longitude);
  else if (k == "timezone") opt_str(s.timezone);
  else if (k == "schedule_enabled") s.schedule_enabled = v.as<bool>();
  else if (k == "on_time") s.on_time = trimmed(v.as<const char*>());
  else if (k == "off_time") s.off_time = trimmed(v.as<const char*>());
  else if (k == "clock_enabled") s.clock_enabled = v.as<bool>();
  else if (k == "clock_seconds") s.clock_seconds = v.as<bool>();
  else if (k == "clock_hour_color") s.clock_hour_color = trimmed(v.as<const char*>());
  else if (k == "clock_minute_color") s.clock_minute_color = trimmed(v.as<const char*>());
  else if (k == "clock_second_color") s.clock_second_color = trimmed(v.as<const char*>());
  else if (k == "clock_hour_width") s.clock_hour_width = v.as<int>();
  else if (k == "clock_minute_width") s.clock_minute_width = v.as<int>();
  else if (k == "clock_second_tail") s.clock_second_tail = v.as<int>();
  else if (k == "clock_smooth") s.clock_smooth = v.as<bool>();
  else if (k == "clock_markers") s.clock_markers = trimmed(v.as<const char*>());
  else if (k == "clock_marker_color") s.clock_marker_color = trimmed(v.as<const char*>());
  else if (k == "clock_flash") s.clock_flash = trimmed(v.as<const char*>());
  else if (k == "clock_flash_color") s.clock_flash_color = trimmed(v.as<const char*>());
  else if (k == "clock_moon_level") s.clock_moon_level = v.as<double>();
}


bool location_differs(const Settings& a, const Settings& b) {
  return a.location_source != b.location_source || a.location_query != b.location_query ||
         a.country != b.country || a.latitude != b.latitude || a.longitude != b.longitude;
}

// Did the user ask for the same location? (Coordinates count only when the device supplied them.)
bool same_location_request(const Settings& a, const Settings& b) {
  if (a.location_source != b.location_source || a.location_query != b.location_query || a.country != b.country)
    return false;
  if (a.location_source == "device") return a.latitude == b.latitude && a.longitude == b.longitude;
  return true;
}

// Re-resolve a changed location: clear the resolved fields the change didn't supply itself.
void clear_resolved(Settings& s, const std::set<std::string>& given) {
  if (!given.count("latitude")) s.latitude.reset();
  if (!given.count("longitude")) s.longitude.reset();
  if (!given.count("location_name")) s.location_name.reset();
  if (!given.count("timezone")) s.timezone.reset();
}

}  // namespace

// --- store ---------------------------------------------------------------------------------

void SettingsStore::load() {
  Guard g(mutex_);
  String raw;
  if (!read_file(CONFIG_PATH, raw)) {
    LOG("no settings saved yet, using defaults");
    return;
  }
  JsonDocument doc;
  if (deserializeJson(doc, raw) || !doc.is<JsonObject>()) {
    LOG("settings file is damaged, using defaults");
    return;
  }
  Settings s;
  for (JsonPairConst kv : doc.as<JsonObjectConst>()) {
    const Field* f = find_field(kv.key().c_str());
    if (f && type_ok(*f, kv.value())) assign(s, f->key, kv.value());
  }
  std::string err = s.validate();
  if (!err.empty()) {
    LOG("saved settings invalid (%s), using defaults", err.c_str());
    return;
  }
  s_ = s;
}

Settings SettingsStore::get() {
  Guard g(mutex_);
  return s_;
}

bool SettingsStore::save(const Settings& s) {
  JsonDocument doc;
  s.to_json(doc.to<JsonObject>());
  String out;
  serializeJsonPretty(doc, out);
  if (!write_file_atomic(CONFIG_PATH, out)) {
    LOG("could not save settings");
    return false;
  }
  return true;
}

std::string SettingsStore::update_from_web(JsonObjectConst body, Settings& out, bool& location_changed) {
  if (body.isNull() || body.size() == 0) return "expected a JSON object of settings";
  Guard g(mutex_);
  Settings next = s_;
  std::set<std::string> given;
  for (JsonPairConst kv : body) {
    const char* key = kv.key().c_str();
    const Field* f = find_field(key);
    if (!f || !f->editable) return std::string("unknown or read-only setting: ") + key;
    if (!type_ok(*f, kv.value())) return std::string("wrong type for ") + key;
    if (f->kind == STR && !kv.value().isNull() && trimmed(kv.value().as<const char*>()).size() > 100)
      return std::string(key) + " is too long";
    assign(next, key, kv.value());
    given.insert(key);
  }
  location_changed = location_differs(next, s_);
  if (location_changed) clear_resolved(next, given);
  std::string err = next.validate();
  if (!err.empty()) return err;
  save(next);
  s_ = next;
  out = next;
  return "";
}

std::string SettingsStore::update_location(const std::string& source, const std::string& query,
                                           const std::string& country) {
  Guard g(mutex_);
  Settings next = s_;
  next.location_source = source;
  next.location_query = query;
  next.country = country;
  if (location_differs(next, s_)) clear_resolved(next, {});
  std::string err = next.validate();
  if (!err.empty()) return err;
  save(next);
  s_ = next;
  return "";
}

void SettingsStore::apply_geocode(const Settings& resolved) {
  Guard g(mutex_);
  if (!same_location_request(resolved, s_)) return;
  Settings next = s_;
  next.latitude = resolved.latitude;
  next.longitude = resolved.longitude;
  next.location_name = resolved.location_name;
  next.timezone = resolved.timezone;
  save(next);
  s_ = next;
}
