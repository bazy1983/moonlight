#include "scenes.h"

#include <cmath>

#include "schedule.h"

namespace ml {

static constexpr double PI = 3.14159265358979323846;

Frame ProgressScene::frame(int n, double t) {
  double dt = last_t_ < 0 ? 0.0 : std::fmax(0.0, t - last_t_);
  last_t_ = t;
  double target = target_.load();
  if (shown_ < target)
    shown_ = std::fmin(target, shown_ + speed_ * dt);
  else
    shown_ = target;
  return progress_frame(n, shown_, color_);
}

bool ScheduledScene::animated() const {
  if (level_ < 0 || level_ != target_) return true;  // fading
  return level_ > 0 && inner_->animated();
}

Frame ScheduledScene::frame(int n, double t) {
  double target = schedule_is_on(now_(), start_, stop_) ? 1.0 : 0.0;
  target_ = target;
  if (level_ < 0 || fade_ <= 0) {
    level_ = target;
  } else {
    double step = std::fmax(0.0, t - last_t_) / fade_;
    level_ = level_ < target ? std::fmin(target, level_ + step) : std::fmax(target, level_ - step);
  }
  last_t_ = t;
  if (level_ <= 0.0) return Frame(n, OFF);
  Frame f = inner_->frame(n, t);
  if (level_ >= 1.0) return f;
  for (RGB& px : f) px = scale(px, level_);
  return f;
}

Frame CycleScene::frame(int n, double t) {
  double p = std::fmod(t, duration_) / duration_;  // 0 = new, 0.5 = full
  double illumination = (1.0 - std::cos(2.0 * PI * p)) / 2.0;
  return moon_frame(n, illumination, p < 0.5, color_);
}

}  // namespace ml
