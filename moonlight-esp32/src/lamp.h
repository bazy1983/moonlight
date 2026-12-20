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
  void preview(double seconds = PREVIEW_SECONDS);  // play a whole lunar month, then back to normal
  void test_flash();  // play the clock's top-of-the-hour flash now ("Try it")
  // Play an effect from the library instead of the moon, for `minutes` (0 = until stopped). It shows even
  // outside the schedule's hours or during the offline alert: someone asked for it.
  void play_effect(const ml::Effect* effect, ml::RGB color, double speed, int minutes);
  void stop_effect();
  void set_override(ml::ScenePtr scene);           // setup pulse / connecting progress instead of the moon
  void update_connectivity(const ConnStatus& status);
  void reset_wifi();
  void poll();  // worker task: ends the preview and effects on time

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
  // The effect playing from the page, if any
  const ml::Effect* effect_ = nullptr;
  ml::RGB effect_color_;
  double effect_speed_ = 1;
  int effect_minutes_ = 0;
  double effect_until_ = 0;     // mono() when it stops; 0 = until stopped
  time_t effect_until_wall_ = 0;  // the same, as a Unix time for the page (0 if the clock isn't set)
  ml::ScenePtr effect_scene_;
  bool effect_shown_ = false;   // so settings changes don't restart it
  RMutex mutex_;
};
