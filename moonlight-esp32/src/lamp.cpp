#include "lamp.h"

#include <cmath>

#include <sys/time.h>

#include "power.h"
#include "schedule.h"
#include "timeutil.h"

void Lamp::on_moon_update(const MoonPhase& phase) {
  Guard g(mutex_);
  phase_ = phase;
  refresh();
}

std::string Lamp::update_settings(JsonObjectConst body, Settings& out) {
  Guard g(mutex_);
  Settings old = store_.get();
  bool location_changed = false;
  std::string err = store_.update_from_web(body, out, location_changed);
  if (!err.empty()) return err;
  if (out.led_count != old.led_count || out.gpio_pin != old.gpio_pin) animator_.set_strip(out.led_count, out.gpio_pin);
  if (location_changed && on_location_changed) on_location_changed();
  refresh();
  return "";
}

void Lamp::play_effect(const ml::Effect* effect, ml::RGB color, double speed, int minutes) {
  Guard g(mutex_);
  preview_until_ = 0;
  effect_ = effect;
  effect_color_ = color;
  effect_speed_ = speed;
  effect_minutes_ = minutes;
  effect_until_ = minutes ? mono() + minutes * 60.0 : 0;
  effect_until_wall_ = minutes && tu::clock_ok() ? time(nullptr) + minutes * 60 : 0;
  effect_scene_ = std::make_shared<ml::EffectScene>(effect, color, speed);
  effect_shown_ = false;
  refresh();
}

void Lamp::stop_effect() {
  Guard g(mutex_);
  if (!effect_) return;
  effect_ = nullptr;
  effect_scene_.reset();
  effect_shown_ = false;
  refresh();
}

void Lamp::preview(double seconds) {
  Guard g(mutex_);
  effect_shown_ = false;
  animator_.set_scene(std::make_shared<ml::CycleScene>(store_.get().moon_color(), seconds / 2));
  preview_until_ = mono() + seconds;
}

void Lamp::test_flash() {
  flash_test_at_ = mono();
  refresh();  // restarts the scene, waking the animator
}

static ml::LocalTime local_time() {
  struct timeval tv;
  gettimeofday(&tv, nullptr);
  struct tm lt;
  localtime_r(&tv.tv_sec, &lt);
  return {lt.tm_hour, lt.tm_min, lt.tm_sec + tv.tv_usec / 1e6};
}

void Lamp::set_override(ml::ScenePtr scene) {
  Guard g(mutex_);
  preview_until_ = 0;
  override_ = std::move(scene);
  refresh();
}

void Lamp::update_connectivity(const ConnStatus& status) {
  Guard g(mutex_);
  online_ = status.online;
  last_online_ = status.last_online;
  bool alert = status.level == Level::ALERT || status.level == Level::SETUP;
  if (alert != offline_alert_) {
    offline_alert_ = alert;
    refresh();
  }
}

void Lamp::reset_wifi() {
  if (on_reset_wifi) on_reset_wifi();
}

void Lamp::poll() {
  Guard g(mutex_);
  if (preview_until_ > 0 && mono() >= preview_until_) {
    preview_until_ = 0;
    refresh();
  }
  if (effect_ && effect_until_ > 0 && mono() >= effect_until_) stop_effect();
}

void Lamp::refresh() {
  Guard g(mutex_);
  Settings s = store_.get();
  tu::apply_timezone(s.timezone);
  animator_.set_brightness(s.brightness);
  animator_.set_power_limit(s.power_limit_amps.value_or(0));
  if (override_) {
    effect_shown_ = false;
    animator_.set_scene(override_);
    return;
  }
  if (preview_until_ > 0) return;  // the preview finishes on its own
  if (effect_) {
    if (!effect_shown_) animator_.set_scene(effect_scene_);
    effect_shown_ = true;
    return;
  }
  effect_shown_ = false;
  ml::ScenePtr scene;
  if (offline_alert_)
    scene = std::make_shared<ml::BreathingScene>();
  else if (phase_)
    scene = std::make_shared<ml::MoonScene>(phase_->illumination, phase_->waxing, s.moon_color());
  else
    scene = std::make_shared<ml::MoonScene>(0.0, true, s.moon_color());  // dark until the first phase arrives
  if (s.clock_enabled && !offline_alert_ && tu::clock_ok()) {
    scene = std::make_shared<ml::ClockScene>(scene, s.clock_style(), local_time, [this] {
      double t = flash_test_at_ < 0 ? -1 : mono() - flash_test_at_;
      return t < ml::FLASH_SECONDS ? t : -1;
    });
  }
  // Without NTP the time is wrong: stay on rather than guess.
  if (tu::clock_ok() && s.schedule_enabled) {
    int start = 0, stop = 0;
    ml::parse_hhmm(s.on_time, start);
    ml::parse_hhmm(s.off_time, stop);
    scene = std::make_shared<ml::ScheduledScene>(scene, start, stop, [] { return tu::minutes_now(); });
  }
  animator_.set_scene(scene);
}

void Lamp::status_json(JsonObject o) {
  Guard g(mutex_);
  Settings s = store_.get();
  int start = 0, stop = 0;
  ml::parse_hhmm(s.on_time, start);
  ml::parse_hhmm(s.off_time, stop);
  o["mode"] = mode;
  if (phase_) {
    JsonObject p = o["phase"].to<JsonObject>();
    p["date"] = phase_->date;
    p["name"] = phase_->phase_name;
    p["illumination"] = phase_->illumination;
    p["waxing"] = phase_->waxing;
    p["source"] = phase_->source;
  } else {
    o["phase"] = nullptr;
  }
  if (s.location_name) o["location_name"] = *s.location_name; else o["location_name"] = nullptr;
  if (s.timezone) o["timezone"] = *s.timezone; else o["timezone"] = nullptr;
  ml::RGB color = s.moon_color();
  o["color"] = ml::rgb_to_hex(color);
  o["schedule_minutes"] = ml::schedule_duration(start, stop);
  o["lit_now"] = !s.schedule_enabled || ml::schedule_is_on(tu::minutes_now(), start, stop);
  o["previewing"] = preview_until_ > 0;
  if (effect_) {
    JsonObject e = o["effect"].to<JsonObject>();
    e["id"] = effect_->id;
    e["color"] = ml::rgb_to_hex(effect_color_);
    e["speed"] = effect_speed_;
    e["minutes"] = effect_minutes_;
    if (effect_until_wall_) e["until"] = static_cast<double>(effect_until_wall_); else e["until"] = nullptr;
  } else {
    o["effect"] = nullptr;
  }
  if (online_ < 0) o["online"] = nullptr; else o["online"] = online_ == 1;
  if (last_online_.empty()) o["last_online"] = nullptr; else o["last_online"] = last_online_;
  o["offline_alert"] = offline_alert_;
  o["full_moon_amps"] = std::round(ml::full_moon_amps(s.led_count, color, s.brightness) * 100) / 100;
  if (s.power_limit_amps) o["power_limit_amps"] = *s.power_limit_amps; else o["power_limit_amps"] = nullptr;
  o["power_limited"] = animator_.limited();
}

void Lamp::frame_json(JsonArray out) {
  for (const ml::RGB& px : animator_.last_raw_frame()) out.add(ml::rgb_to_hex(px));
}
