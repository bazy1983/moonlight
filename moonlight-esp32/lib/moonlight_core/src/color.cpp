#include "color.h"

#include <cctype>
#include <cmath>
#include <cstdio>

namespace ml {

uint8_t clamp8(double x) {
  double r = std::nearbyint(x);  // default rounding mode: half to even
  if (r < 0) return 0;
  if (r > 255) return 255;
  return static_cast<uint8_t>(r);
}

RGB kelvin_to_rgb(double kelvin) {
  double t = std::fmax(1000.0, std::fmin(40000.0, kelvin)) / 100.0;
  double r, g, b;
  if (t <= 66) {
    r = 255.0;
    g = 99.4708025861 * std::log(t) - 161.1195681661;
  } else {
    r = 329.698727446 * std::pow(t - 60, -0.1332047592);
    g = 288.1221695283 * std::pow(t - 60, -0.0755148492);
  }
  if (t >= 66) {
    b = 255.0;
  } else if (t <= 19) {
    b = 0.0;
  } else {
    b = 138.5177312231 * std::log(t - 10) - 305.0447927307;
  }
  return {clamp8(r), clamp8(g), clamp8(b)};
}

static int hexval(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
  if (c >= 'a' && c <= 'f') return c - 'a' + 10;
  return -1;
}

bool hex_to_rgb(const std::string& value, RGB& out) {
  size_t a = 0, b = value.size();
  while (a < b && std::isspace(static_cast<unsigned char>(value[a]))) a++;
  while (b > a && std::isspace(static_cast<unsigned char>(value[b - 1]))) b--;
  while (a < b && value[a] == '#') a++;
  std::string s = value.substr(a, b - a);
  if (s.size() == 3) s = std::string{s[0], s[0], s[1], s[1], s[2], s[2]};
  if (s.size() != 6) return false;
  int v[6];
  for (int i = 0; i < 6; i++) {
    v[i] = hexval(s[i]);
    if (v[i] < 0) return false;
  }
  out = {static_cast<uint8_t>(v[0] * 16 + v[1]), static_cast<uint8_t>(v[2] * 16 + v[3]),
         static_cast<uint8_t>(v[4] * 16 + v[5])};
  return true;
}

std::string rgb_to_hex(RGB c) {
  char buf[8];
  std::snprintf(buf, sizeof buf, "#%02X%02X%02X", c.r, c.g, c.b);
  return buf;
}

RGB scale(RGB c, double factor) {
  double f = std::fmax(0.0, std::fmin(1.0, factor));
  return {clamp8(c.r * f), clamp8(c.g * f), clamp8(c.b * f)};
}

}  // namespace ml
