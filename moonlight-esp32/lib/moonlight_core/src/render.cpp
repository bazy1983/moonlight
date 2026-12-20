#include "render.h"

#include <cmath>

namespace ml {

static constexpr double PI = 3.14159265358979323846;

// Distance of an LED from the center, in symmetric groups (0 = center).
// Odd n: the center LED is group 0 alone, then pairs. Even n: the two center LEDs form group 0.
static int group_of(int index, int n) {
  return static_cast<int>(std::fabs(index - (n - 1) / 2.0));
}

int group_count(int n) { return (n + 1) / 2; }

Frame moon_frame(int n, double illumination, bool waxing, RGB color) {
  double f = std::fmax(0.0, std::fmin(1.0, illumination));
  int groups = group_count(n);
  Frame frame(n, OFF);
  if (waxing) {
    int lit = static_cast<int>(std::nearbyint(f * groups));
    for (int i = 0; i < n; i++)
      if (group_of(i, n) < lit) frame[i] = color;
  } else {
    int dark = static_cast<int>(std::nearbyint((1.0 - f) * groups));
    for (int i = 0; i < n; i++)
      if (group_of(i, n) >= dark) frame[i] = color;
  }
  return frame;
}

Frame progress_frame(int n, double progress, RGB color) {
  double p = std::fmax(0.0, std::fmin(1.0, progress)) * n;
  int full = static_cast<int>(p);
  Frame frame(n, OFF);
  for (int i = 0; i < n; i++) {
    if (i < full)
      frame[i] = color;
    else if (i == full)
      frame[i] = scale(color, p - full);
  }
  return frame;
}

double breathing_level(double t, double period, double gamma) {
  double m = std::fmod(t, period);
  if (m < 0) m += period;
  double linear = (1.0 - std::cos(2.0 * PI * m / period)) / 2.0;
  return std::pow(linear, gamma);
}

Frame solid_frame(int n, RGB color, double level) { return Frame(n, scale(color, level)); }

}  // namespace ml
