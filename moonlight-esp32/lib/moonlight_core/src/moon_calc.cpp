#include "moon_calc.h"

#include <cmath>

namespace ml {

static constexpr double PI = 3.14159265358979323846;
static double rad(double deg) { return deg * PI / 180.0; }

// Python's % (result has the sign of the divisor).
static double pymod(double a, double m) {
  double r = std::fmod(a, m);
  return r < 0 ? r + m : r;
}

void moon_illumination(double unix_seconds, double& fraction, bool& waxing) {
  double jd = unix_seconds / 86400.0 + 2440587.5;
  double t = (jd - 2451545.0) / 36525.0;

  double d = pymod(297.8501921 + 445267.1114034 * t - 0.0018819 * t * t, 360);   // mean elongation
  double m = pymod(357.5291092 + 35999.0502909 * t - 0.0001536 * t * t, 360);    // sun mean anomaly
  double mp = pymod(134.9633964 + 477198.8675055 * t + 0.0087414 * t * t, 360);  // moon mean anomaly

  double phase_angle = 180.0 - d - 6.289 * std::sin(rad(mp)) + 2.100 * std::sin(rad(m)) -
                       1.274 * std::sin(rad(2 * d - mp)) - 0.658 * std::sin(rad(2 * d)) -
                       0.214 * std::sin(rad(2 * mp)) - 0.110 * std::sin(rad(d));
  fraction = (1.0 + std::cos(rad(phase_angle))) / 2.0;
  waxing = d < 180.0;
}

std::string phase_name(double fraction, bool waxing) {
  if (fraction < 0.02) return "New Moon";
  if (fraction > 0.98) return "Full Moon";
  if (fraction >= 0.45 && fraction <= 0.55) return waxing ? "First Quarter" : "Last Quarter";
  std::string shape = fraction < 0.5 ? "Crescent" : "Gibbous";
  return std::string(waxing ? "Waxing " : "Waning ") + shape;
}

}  // namespace ml
