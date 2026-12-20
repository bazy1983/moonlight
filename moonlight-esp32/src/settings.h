// Persistent user settings, stored as JSON in LittleFS (port of moonlight/config.py).
#pragma once

#include <ArduinoJson.h>

#include <optional>
#include <string>

#include "clock.h"
#include "color.h"
#include "util.h"

struct Settings {
  int led_count = MOONLIGHT_LED_COUNT;
  int gpio_pin = MOONLIGHT_LED_PIN;
  std::optional<int> button_pin = MOONLIGHT_BUTTON_PIN;  // reset button to GND; none = no button
  double brightness = 0.6;                                // global brightness, 0..1
  std::optional<double> power_limit_amps;                 // dim automatically to stay under this
  int color_temp_k = 4000;                                // used when color_hex is not set
  std::optional<std::string> color_hex;
  std::string location_source = "search";  // "search" (zip/city), "auto" (internet connection), "device"
  std::string location_query;              // what the user typed: zip code or city
  std::string country;                     // optional ISO code ("us") to disambiguate zip codes
  std::optional<std::string> location_name;  // resolved place, shown for confirmation
  std::optional<double> latitude;
  std::optional<double> longitude;
  std::optional<std::string> timezone;
  bool schedule_enabled = false;  // off = moon display is lit around the clock
  std::string on_time = "18:00";  // HH:MM local time; may wrap past midnight
  std::string off_time = "06:00";  // equal to on_time = on all day
  // Clock drawn over the moon (see clock.h)
  bool clock_enabled = false;
  bool clock_seconds = true;
  std::string clock_hour_color = "#FF8C1A";
  std::string clock_minute_color = "#3D7BFF";
  std::string clock_second_color = "#FF2A2A";
  int clock_hour_width = 2;   // LEDs, 1..5
  int clock_minute_width = 1;
  int clock_second_tail = 3;  // fading LEDs behind the second hand, 0..10
  bool clock_smooth = true;
  std::string clock_markers = "quarters";  // off, quarters, hours
  std::string clock_marker_color = "#5A5A5A";
  std::string clock_flash = "ripple";  // off, pulse, ripple (top of the hour)
  std::string clock_flash_color = "#FFFFFF";
  double clock_moon_level = 0.5;  // moon brightness behind the hands, 0..1

  ml::RGB moon_color() const;
  ml::ClockStyle clock_style() const;
  std::string validate() const;  // empty = valid, else the error message
  void to_json(JsonObject obj) const;
};

class SettingsStore {
 public:
  void load();
  Settings get();

  // Apply changes from the settings page (types checked as in web.py), validate and persist.
  // Returns an error message (settings unchanged) or "" on success.
  std::string update_from_web(JsonObjectConst body, Settings& out, bool& location_changed);

  // Setup flow: save the location the user entered in the portal.
  std::string update_location(const std::string& source, const std::string& query, const std::string& country);

  // Store geocoding results, unless the user changed the location in the meantime.
  void apply_geocode(const Settings& resolved);

 private:
  bool save(const Settings& s);
  RMutex mutex_;
  Settings s_;
};
