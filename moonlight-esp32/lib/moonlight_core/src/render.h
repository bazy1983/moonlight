// Pure frame builders (port of moonlight/render.py): inputs -> one RGB per LED.
#pragma once

#include <vector>

#include "color.h"

namespace ml {

using Frame = std::vector<RGB>;

int group_count(int n);

// Moon phase as a symmetric bar.
// Waxing: lit region grows from the center outward until the strip is full.
// Waning: dark region grows from the center outward until the strip is empty.
Frame moon_frame(int n, double illumination, bool waxing, RGB color);

// Progress bar filling left to right; the leading LED fades in for smooth motion.
Frame progress_frame(int n, double progress, RGB color);

// Smooth 0 -> 1 -> 0 envelope over `period` seconds, gamma-corrected so the fade looks even.
double breathing_level(double t, double period, double gamma = 2.2);

Frame solid_frame(int n, RGB color, double level = 1.0);

}  // namespace ml
