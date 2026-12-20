// Offline moon illumination (Meeus, Astronomical Algorithms ch. 48, low precision).
// Port of moonlight/moon_calc.py: well under 1% error, used whenever USNO is unreachable.
#pragma once

#include <string>

namespace ml {

// Illuminated fraction (0..1) and waxing flag at a Unix time (seconds, UTC).
void moon_illumination(double unix_seconds, double& fraction, bool& waxing);

// e.g. "Waxing Gibbous" (same thresholds as the Pi version).
std::string phase_name(double fraction, bool waxing);

}  // namespace ml
