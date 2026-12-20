// Current estimates for WS2812B strips, used to stay under the power supply's limit (port of power.py).
#pragma once

#include "render.h"

namespace ml {

constexpr double MA_PER_CHANNEL = 20.0;  // each of R, G, B at full duty
constexpr double IDLE_MA_PER_LED = 1.0;  // quiescent draw, even when dark

// Current for the LEDs' light output (excluding idle draw).
double frame_amps(const Frame& frame);
double idle_amps(int n);

// Total draw with every LED showing `color` at `brightness`.
double full_moon_amps(int n, RGB color, double brightness);

// Brightness factor to use so the frame stays under `limit_amps` (<= 0 = no limit).
double limit_factor(const Frame& frame, double brightness, double limit_amps);

}  // namespace ml
