#include "effects.h"

#include <cmath>
#include <cstring>

#include "clock.h"

namespace ml {

static constexpr double PI = 3.14159265358979323846;
static constexpr double TAU = 2.0 * PI;

// --- helpers (each has a twin in effects.py) ------------------------------------------------------

double effect_rand(int64_t a, int64_t b) {
  uint32_t x = static_cast<uint32_t>(a) * 0x9E3779B1u + static_cast<uint32_t>(b) * 0x85EBCA77u;
  x ^= x >> 15;
  x *= 0x2C1B3C6Du;
  x ^= x >> 12;
  x *= 0x297A2D39u;
  x ^= x >> 15;
  return x / 4294967296.0;
}

double effect_noise(int64_t a, double x) {
  double k = std::floor(x);
  double f = x - k;
  f = f * f * (3.0 - 2.0 * f);
  int64_t ki = static_cast<int64_t>(k);
  double lo = effect_rand(a, ki), hi = effect_rand(a, ki + 1);
  return lo + (hi - lo) * f;
}

static double pymod(double a, double m) {
  double r = std::fmod(a, m);
  return r < 0 ? r + m : r;
}

static double clamp01(double x) { return x < 0.0 ? 0.0 : x > 1.0 ? 1.0 : x; }

static RGB px(double r, double g, double b) {
  return {static_cast<uint8_t>(static_cast<int>(clamp01(r) * 255.0 + 0.5)),
          static_cast<uint8_t>(static_cast<int>(clamp01(g) * 255.0 + 0.5)),
          static_cast<uint8_t>(static_cast<int>(clamp01(b) * 255.0 + 0.5))};
}

static RGB tint(RGB c, double level) { return px(c.r / 255.0 * level, c.g / 255.0 * level, c.b / 255.0 * level); }

static RGB hsv(double h, double s, double v) {
  h = pymod(h, 1.0) * 6.0;
  int k = static_cast<int>(h);
  double f = h - k;
  double p = v * (1.0 - s), q = v * (1.0 - s * f), u = v * (1.0 - s * (1.0 - f));
  switch (k % 6) {
    case 0: return px(v, u, p);
    case 1: return px(q, v, p);
    case 2: return px(p, v, u);
    case 3: return px(p, q, v);
    case 4: return px(u, p, v);
    default: return px(v, p, q);
  }
}

static double ring_dist(double i, double pos, int n) {
  double d = pymod(i - pos, n);
  return std::fmin(d, n - d);
}

static double from_bottom(int i, int n) {  // 0 at 6 o'clock .. 1 at 12 o'clock
  double c = pymod(-0.25 - static_cast<double>(i) / n, 1.0);
  return std::fabs(c - 0.5) * 2.0;
}

// --- calm ------------------------------------------------------------------------------------------

static Frame breathe(int n, double t, RGB color) {
  double level = 0.08 + 0.92 * (1.0 - std::cos(TAU * t / 5.0)) / 2.0;
  return Frame(n, tint(color, level));
}

static Frame color_fade(int n, double t, RGB) { return Frame(n, hsv(t / 30.0, 1.0, 1.0)); }

static Frame candle(int n, double t, RGB) {
  double whole = effect_noise(0, t * 5.0);
  Frame out(n);
  for (int i = 0; i < n; i++) {
    double level = 0.3 + 0.5 * whole + 0.2 * effect_noise(i + 1, t * 9.0);
    double warm = effect_noise(i + 1000, t * 2.0);
    out[i] = px(level, level * (0.3 + 0.25 * warm), level * (0.04 + 0.1 * warm));
  }
  return out;
}

static Frame aurora(int n, double t, RGB) {
  Frame out(n);
  for (int i = 0; i < n; i++) {
    double x = static_cast<double>(i) / n;
    double w1 = std::sin(TAU * (x * 2.0 + t * 0.05));
    double w2 = std::sin(TAU * (x * 3.0 - t * 0.08) + 1.3);
    double glow = (w2 + 1.0) / 2.0;
    out[i] = hsv(0.42 + 0.17 * w1 + 0.1 * w2, 0.9, 0.12 + 0.88 * glow * glow);
  }
  return out;
}

// --- motion ----------------------------------------------------------------------------------------

static Frame comet(int n, double t, RGB color) {
  double head = pymod(ring_position(n, 0.0) - t * n / 3.0, n);
  double tail = std::fmax(3.0, n / 5.0);
  Frame out(n);
  for (int i = 0; i < n; i++) {
    double d = pymod(i - head, n);
    double level = 0.0;
    if (d <= tail)
      level = (1.0 - d / tail) * (1.0 - d / tail);
    else if (d > n - 1)
      level = d - (n - 1);
    out[i] = tint(color, level);
  }
  return out;
}

static Frame spinner(int n, double t, RGB color) {
  double arm = n / 3.0;
  Frame out(n);
  for (int i = 0; i < n; i++) {
    double a = pymod(i + t * n / 4.0, arm) / arm;
    out[i] = tint(color, std::fmax(0.0, 1.0 - std::fabs(a - 0.5) * 4.0));
  }
  return out;
}

static Frame theater(int n, double t, RGB color) {
  int64_t step = static_cast<int64_t>(std::floor(t * 6.0));
  Frame out(n);
  for (int i = 0; i < n; i++) out[i] = (i + step) % 3 == 0 ? color : OFF;
  return out;
}

static Frame bounce(int n, double t, RGB color) {
  double height = std::fabs(std::cos(PI * t / 1.4));
  double left = ring_position(n, 0.5 + height * 0.5);
  double right = ring_position(n, 0.5 - height * 0.5);
  Frame out(n);
  for (int i = 0; i < n; i++) {
    double d = std::fmin(ring_dist(i, left, n), ring_dist(i, right, n));
    out[i] = tint(color, std::fmax(0.0, 1.0 - d / 1.5));
  }
  return out;
}

// --- party -----------------------------------------------------------------------------------------

static Frame rainbow(int n, double t, RGB) {
  Frame out(n);
  for (int i = 0; i < n; i++) out[i] = hsv(static_cast<double>(i) / n + t * 0.2, 1.0, 1.0);
  return out;
}

static Frame twinkle(int n, double t, RGB color) {
  Frame out(n);
  for (int i = 0; i < n; i++) {
    double period = 2.0 + 3.0 * effect_rand(i, 0);
    double c = pymod(t / period + effect_rand(i, 1), 1.0);
    double spark = c < 0.15 ? std::sin(PI * c / 0.15) : 0.0;
    out[i] = tint(color, 0.04 + 0.96 * spark * spark);
  }
  return out;
}

static Frame confetti(int n, double t, RGB) {
  const double slot = 0.08;
  int64_t now = static_cast<int64_t>(std::floor(t / slot));
  Frame out(n);
  for (int i = 0; i < n; i++) {
    for (int k = 0; k < 12; k++) {
      int64_t s = now - k;
      if (effect_rand(i, s) < 0.04) {
        double level = std::exp(-(t - s * slot) * 3.0);
        out[i] = hsv(effect_rand(i + 7919, s), 0.9, level);
        break;
      }
    }
  }
  return out;
}

static Frame strobe(int n, double t, RGB color) {
  bool on = pymod(t, 1.0 / 3.0) < 0.05;
  return Frame(n, on ? color : OFF);
}

// --- nature ----------------------------------------------------------------------------------------

static Frame ocean(int n, double t, RGB) {
  Frame out(n);
  for (int i = 0; i < n; i++) {
    double x = static_cast<double>(i) / n;
    double w = 0.5 + 0.5 * std::sin(TAU * (x * 2.0 - t * 0.1));
    double w2 = 0.5 + 0.5 * std::sin(TAU * (x * 5.0 + t * 0.17));
    double foam = std::fmax(0.0, (w * w2 - 0.7) / 0.3);
    out[i] = hsv(0.53 + 0.07 * w2, 0.9 - 0.7 * foam, 0.2 + 0.8 * (0.6 * w + 0.4 * w2));
  }
  return out;
}

static Frame fire(int n, double t, RGB) {
  Frame out(n);
  for (int i = 0; i < n; i++) {
    double low = 1.0 - from_bottom(i, n);
    double heat = low * (0.45 + 0.4 * effect_noise(i, t * 6.0)) + 0.3 * low * effect_noise(i + 500, t * 2.5);
    out[i] = px(heat * 3.0, heat * 3.0 - 1.0, heat * 3.0 - 2.2);
  }
  return out;
}

static Frame sunrise(int n, double t, RGB) {
  static const double at[] = {0.0, 0.3, 0.6, 1.0};
  static const double col[][3] = {{0.0, 0.0, 0.0}, {0.45, 0.02, 0.0}, {1.0, 0.33, 0.04}, {1.0, 0.82, 0.55}};
  double p = t / 60.0;
  Frame out(n);
  for (int i = 0; i < n; i++) {
    double q = clamp01(p * 1.3 - from_bottom(i, n) * 0.3);
    for (int k = 0; k < 3; k++) {
      if (q <= at[k + 1]) {
        double f = (q - at[k]) / (at[k + 1] - at[k]);
        const double* a = col[k];
        const double* b = col[k + 1];
        out[i] = px(a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f);
        break;
      }
    }
  }
  return out;
}

static Frame lightning(int n, double t, RGB) {
  const double slot = 0.7;
  int64_t now = static_cast<int64_t>(std::floor(t / slot));
  Frame out(n);
  for (int i = 0; i < n; i++) {
    double flash = 0.0;
    for (int k = 0; k < 3; k++) {
      int64_t s = now - k;
      if (effect_rand(0, s) < 0.35) {
        double age = t - (s * slot + effect_rand(1, s) * 0.3);
        if (age >= 0) {
          double width = n * (0.15 + 0.25 * effect_rand(3, s));
          double local = std::fmax(0.0, 1.0 - ring_dist(i, effect_rand(2, s) * n, n) / width);
          double flicker = 0.6 + 0.4 * effect_rand(4, static_cast<int64_t>(std::floor(age * 30.0)) + s * 97);
          flash = std::fmax(flash, std::exp(-age * 6.0) * flicker * (0.15 + 0.85 * local));
        }
      }
    }
    double sky = 0.05 + 0.04 * effect_noise(i, t * 0.5);
    out[i] = px(sky * 0.4 + flash, sky * 0.55 + flash, sky * 1.4 + flash);
  }
  return out;
}

// --- the library -----------------------------------------------------------------------------------

const Effect EFFECTS[] = {
    {"breathe", "Breathe", "Calm", true, breathe},
    {"color_fade", "Color fade", "Calm", false, color_fade},
    {"candle", "Candle", "Calm", false, candle},
    {"aurora", "Aurora", "Calm", false, aurora},
    {"comet", "Comet", "Motion", true, comet},
    {"spinner", "Spinner", "Motion", true, spinner},
    {"theater", "Theater chase", "Motion", true, theater},
    {"bounce", "Bounce", "Motion", true, bounce},
    {"rainbow", "Rainbow", "Party", false, rainbow},
    {"twinkle", "Twinkle", "Party", true, twinkle},
    {"confetti", "Confetti", "Party", false, confetti},
    {"strobe", "Strobe", "Party", true, strobe},
    {"ocean", "Ocean", "Nature", false, ocean},
    {"fire", "Fire", "Nature", false, fire},
    {"sunrise", "Sunrise", "Nature", false, sunrise},
    {"lightning", "Lightning", "Nature", false, lightning},
};
const int EFFECT_COUNT = sizeof(EFFECTS) / sizeof(EFFECTS[0]);

const Effect* find_effect(const char* id) {
  if (!id) return nullptr;
  for (const Effect& e : EFFECTS)
    if (std::strcmp(e.id, id) == 0) return &e;
  return nullptr;
}

Frame effect_frame(const char* id, int n, double t, RGB color, double speed) {
  if (std::strcmp(id, "strobe") == 0) speed = std::fmin(speed, 1.0);  // at most 3 flashes a second
  return find_effect(id)->draw(n, t * speed, color);
}

}  // namespace ml
