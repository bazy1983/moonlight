// Decides what the strip shows in RUN mode and applies settings changes (port of lamp.py).
#pragma once

#include <ArduinoJson.h>

#include <functional>
#include <optional>
#include <string>

#include "animator.h"
#include "moon.h"
#include "settings.h"
#include "watchdog.h"

class Lamp {
 public:
  static constexpr double PREVIEW_SECONDS = 20.0;

  Lamp(SettingsStore& store, Animator& animator) : store_(store), animator_(animator) {}

  std::function<void()> on_location_changed;  // -> MoonService::invalidate
  std::function<void()> on_reset_wifi;        // -> Device::request_reset
  const char* mode = nullptr;                 // set by Device

  // --- inputs ---
  void on_moon_update(const MoonPhase& phase);
  std::string update_settings(JsonObjectConst body, Settings& out);  // error or ""
  void preview(double seconds = PREVIEW_SECONDS);
  void test_flash();  // play the clock's top-of-the-hour flash now ("Try it")  // play a whole lunar month, then back to normal
  void set_override(ml::ScenePtr scene);           // setup pulse / connecting progress instead of the moon
  void update_connectivity(const ConnStatus& status);
  void reset_wifi();
  void poll();  // worker task: ends the preview on time

  // --- output ---
  void refresh();
  Settings settings() { return store_.get(); }
  void status_json(JsonObject out);
  void frame_json(JsonArray out);

 private:
  SettingsStore& store_;
  Animator& animator_;
  std::optional<MoonPhase> phase_;
  bool offline_alert_ = false;
  ml::ScenePtr override_;
  int online_ = -1;
  std::string last_online_;
  double preview_until_ = 0;  // 0 = not previewing
  volatile double flash_test_at_ = -1;  // mono() when "Try it" was pressed
  RMutex mutex_;
};
