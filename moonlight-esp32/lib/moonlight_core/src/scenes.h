// Time-based scenes (port of moonlight/scenes.py). Each scene turns (led_count, seconds) into a frame.
#pragma once

#include <atomic>
#include <functional>
#include <memory>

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
