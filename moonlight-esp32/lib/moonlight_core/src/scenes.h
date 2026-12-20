// Time-based scenes (port of moonlight/scenes.py). Each scene turns (led_count, seconds) into a frame.
#pragma once

#include <atomic>
#include <functional>
#include <memory>

#include "clock.h"
#include "effects.h"
#include "render.h"

namespace ml {

class Scene {
 public:
  virtual ~Scene() = default;
  // false = the frame only changes when the scene is replaced, so the animator can idle.
  virtual bool animated() const { return true; }
  virtual Frame frame(int n, double t) = 0;
};

using ScenePtr = std::shared_ptr<Scene>;

class MoonScene : public Scene {
 public:
  MoonScene(double illumination, bool waxing, RGB color)
      : illumination_(illumination), waxing_(waxing), color_(color) {}
  bool animated() const override { return false; }
  Frame frame(int n, double) override { return moon_frame(n, illumination_, waxing_, color_); }

 private:
  double illumination_;
  bool waxing_;
  RGB color_;
};

// Smooth fade up and down; default is the offline alert (red, 1 s up + 1 s down).
class BreathingScene : public Scene {
 public:
  explicit BreathingScene(RGB color = RED, double period = 2.0) : color_(color), period_(period) {}
  Frame frame(int n, double t) override { return solid_frame(n, color_, breathing_level(t, period_)); }

 private:
  RGB color_;
  double period_;
};

// Setup mode (captive portal running): slow blue pulse.
inline ScenePtr setup_scene() { return std::make_shared<BreathingScene>(BLUE, 4.0); }

// Green progress bar for the connecting stages. The bar glides toward the target.
class ProgressScene : public Scene {
 public:
  explicit ProgressScene(RGB color = GREEN, double speed = 0.5) : color_(color), speed_(speed) {}
  void set_progress(double value) { target_ = value < 0 ? 0 : value > 1 ? 1 : value; }
  Frame frame(int n, double t) override;

 private:
  RGB color_;
  double speed_;  // fraction of the strip per second
  std::atomic<double> target_{0.0};
  double shown_ = 0.0;
  double last_t_ = -1.0;
};

// Shows `inner` only during the daily window, fading in/out at the edges.
// `now_minutes` returns the local time of day in minutes.
class ScheduledScene : public Scene {
 public:
  ScheduledScene(ScenePtr inner, int start, int stop, std::function<int()> now_minutes, double fade_seconds = 3.0)
      : inner_(std::move(inner)), start_(start), stop_(stop), now_(std::move(now_minutes)), fade_(fade_seconds) {}
  bool animated() const override;
  Frame frame(int n, double t) override;

 private:
  ScenePtr inner_;
  int start_, stop_;
  std::function<int()> now_;
  double fade_;
  double level_ = -1.0;  // < 0 = first frame, jump straight to the right state
  double target_ = -1.0;
  double last_t_ = 0.0;
};

struct LocalTime {
  int hour, minute;
  double second;  // with fraction
};

// Clock hands over a dimmed moon (see clock.h). `test_flash` returns seconds since "Try it" was
// pressed on the settings page, or < 0.
class ClockScene : public Scene {
 public:
  ClockScene(ScenePtr inner, ClockStyle style, std::function<LocalTime()> now, std::function<double()> test_flash)
      : inner_(std::move(inner)), style_(std::move(style)), now_(std::move(now)), test_flash_(std::move(test_flash)) {}
  // The second hand (or a flash) needs smooth frames; otherwise the animator's idle rate is enough.
  bool animated() const override { return style_.show_seconds || flashing_ || inner_->animated(); }
  Frame frame(int n, double t) override {
    LocalTime now = now_();
    double flash = test_flash_();
    if (flash < 0) flash = flash_elapsed(now.minute, now.second);
    flashing_ = flash >= 0 && style_.flash != "off";
    return clock_frame(inner_->frame(n, t), style_, now.hour, now.minute, now.second, flash);
  }

 private:
  ScenePtr inner_;
  ClockStyle style_;
  std::function<LocalTime()> now_;
  std::function<double()> test_flash_;
  bool flashing_ = false;
};

// One effect from the library (see effects.h), played from the settings page.
class EffectScene : public Scene {
 public:
  EffectScene(const Effect* effect, RGB color, double speed) : effect_(effect), color_(color), speed_(speed) {}
  bool animated() const override { return true; }
  Frame frame(int n, double t) override { return effect_frame(effect_->id, n, t, color_, speed_); }

 private:
  const Effect* effect_;
  RGB color_;
  double speed_;
};

// Preview a whole lunar month in `duration` seconds.
class CycleScene : public Scene {
 public:
  CycleScene(RGB color, double duration = 10.0) : color_(color), duration_(duration) {}
  Frame frame(int n, double t) override;

 private:
  RGB color_;
  double duration_;
};

}  // namespace ml
