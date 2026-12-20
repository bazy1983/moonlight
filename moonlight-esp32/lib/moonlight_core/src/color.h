// Color helpers (port of moonlight/color.py). Colors are 8-bit RGB.
#pragma once

#include <cstdint>
#include <string>

namespace ml {

struct RGB {
  uint8_t r = 0, g = 0, b = 0;
  bool operator==(const RGB& o) const { return r == o.r && g == o.g && b == o.b; }
  bool operator!=(const RGB& o) const { return !(*this == o); }
};

constexpr RGB OFF{0, 0, 0};
constexpr RGB RED{255, 0, 0};
constexpr RGB GREEN{0, 255, 0};
constexpr RGB BLUE{0, 64, 255};

// Round half to even, like Python's round(), so frames match the Pi version exactly.
uint8_t clamp8(double x);

// Approximate a color temperature as RGB (Tanner Helland's fit, valid ~1000K-40000K).
RGB kelvin_to_rgb(double kelvin);

// "#RRGGBB" or "#RGB" (the # is optional). Returns false if invalid.
bool hex_to_rgb(const std::string& value, RGB& out);

std::string rgb_to_hex(RGB c);

// Multiply a color by a brightness factor in 0..1.
RGB scale(RGB c, double factor);

}  // namespace ml
