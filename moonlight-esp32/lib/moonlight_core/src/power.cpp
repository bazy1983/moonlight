#include "power.h"

namespace ml {

double frame_amps(const Frame& frame) {
  long sum = 0;
  for (const RGB& p : frame) sum += p.r + p.g + p.b;
  return sum / 255.0 * MA_PER_CHANNEL / 1000.0;
}

double idle_amps(int n) { return n * IDLE_MA_PER_LED / 1000.0; }

double full_moon_amps(int n, RGB color, double brightness) {
  return frame_amps(Frame{color}) * n * brightness + idle_amps(n);
}

double limit_factor(const Frame& frame, double brightness, double limit_amps) {
  if (!(limit_amps > 0)) return brightness;
  double light = frame_amps(frame) * brightness;
  double budget = limit_amps - idle_amps(static_cast<int>(frame.size()));
  if (light <= budget) return brightness;
  if (budget <= 0) return 0.0;
  return brightness * budget / light;
}

}  // namespace ml
