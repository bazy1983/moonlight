#include "clock.h"

#include <cmath>

namespace ml {

static constexpr double PI = 3.14159265358979323846;

static double pymod(double a, double m) {
  double r = std::fmod(a, m);
  return r < 0 ? r + m : r;
}

static int imod(long j, int n) { return static_cast<int>(((j % n) + n) % n); }

double ring_position(int n, double fraction) { return pymod((-0.25 - fraction) * n, n); }

static RGB blend(RGB px, RGB c, double alpha) {
  if (alpha <= 0) return px;
  if (alpha >= 1) return c;
  auto mix = [alpha](uint8_t a, uint8_t b) { return static_cast<uint8_t>(a + (b - a) * alpha + 0.5); };
  return {mix(px.r, c.r), mix(px.g, c.g), mix(px.b, c.b)};
}

// Paint a band `width` LEDs wide centered at `pos`; edge LEDs get partial coverage (anti-aliasing).
static void brush(Frame& frame, double pos, double width, RGB color, double alpha = 1.0) {
  int n = static_cast<int>(frame.size());
  double half = width / 2.0;
  long lo = static_cast<long>(std::floor(pos - half - 1));
  long hi = static_cast<long>(std::ceil(pos + half + 1));
  for (long j = lo; j <= hi; j++) {
    double d = j - pos;
    double cover = std::fmin(d + 0.5, half) - std::fmax(d - 0.5, -half);
    if (cover > 0) {
      int i = imod(j, n);
      frame[i] = blend(frame[i], color, std::fmin(1.0, cover) * alpha);
    }
  }
}

static void flash(Frame& frame, const ClockStyle& style, double t) {
  int n = static_cast<int>(frame.size());
  if (style.flash == "pulse") {
    double alpha = (1.0 - std::cos(2.0 * PI * t / FLASH_SECONDS)) / 2.0;
    for (RGB& px : frame) px = blend(px, style.flash_color, alpha);
    return;
  }
  // ripple: two waves leave 12 o'clock, meet at 6 o'clock after 2 s, then fade out
  double front = std::fmin(t / 2.0, 1.0) * 0.5;
  double fade = t < 2.0 ? 1.0 : std::fmax(0.0, FLASH_SECONDS - t);
  double top = ring_position(n, 0.0);
  for (int i = 0; i < n; i++) {
    double dist = std::fabs(pymod(i - top + n / 2.0, n) - n / 2.0) / n;  // 0 at 12 o'clock .. 0.5 at 6
    double alpha = std::fmax(0.0, 1.0 - std::fabs(dist - front) * n / 2.0) * fade;
    frame[i] = blend(frame[i], style.flash_color, alpha);
  }
}

Frame clock_frame(const Frame& base, const ClockStyle& style, int hour, int minute, double second, double flash_t) {
  int n = static_cast<int>(base.size());
  Frame frame(n);
  for (int i = 0; i < n; i++) frame[i] = scale(base[i], style.moon_level);
  if (!style.smooth) second = std::floor(second);

  int count = style.markers == "hours" ? 12 : style.markers == "quarters" ? 4 : 0;
  for (int k = 0; k < count; k++)
    frame[imod(static_cast<long>(std::nearbyint(ring_position(n, static_cast<double>(k) / count))), n)] =
        style.marker_color;

  auto hand = [&](double fraction) {
    double pos = ring_position(n, fraction);
    return style.smooth ? pos : static_cast<double>(imod(static_cast<long>(std::nearbyint(pos)), n));
  };
  double h = hand(((hour % 12) + minute / 60.0 + second / 3600.0) / 12.0);
  double m = hand((minute + second / 60.0) / 60.0);
  brush(frame, h, style.hour_width, style.hour_color);
  brush(frame, m, style.minute_width, style.minute_color);

  if (style.show_seconds) {
    double s = hand(second / 60.0);
    for (int k = style.second_tail; k > 0; k--)  // time runs toward lower indexes: the tail trails above
      brush(frame, s + k, 1, style.second_color, 1.0 - static_cast<double>(k) / (style.second_tail + 1));
    brush(frame, s, 1, style.second_color);
  }

  if (flash_t >= 0 && flash_t < FLASH_SECONDS && style.flash != "off") flash(frame, style, flash_t);
  return frame;
}

double flash_elapsed(int minute, double second) { return minute == 0 && second < FLASH_SECONDS ? second : -1; }

}  // namespace ml
