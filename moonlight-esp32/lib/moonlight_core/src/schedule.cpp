#include "schedule.h"

#include <cctype>

namespace ml {

static bool parse_int(const std::string& s, int& out) {
  size_t a = 0, b = s.size();
  while (a < b && std::isspace(static_cast<unsigned char>(s[a]))) a++;
  while (b > a && std::isspace(static_cast<unsigned char>(s[b - 1]))) b--;
  if (a == b || b - a > 4) return false;
  int v = 0;
  for (size_t i = a; i < b; i++) {
    if (!std::isdigit(static_cast<unsigned char>(s[i]))) return false;
    v = v * 10 + (s[i] - '0');
  }
  out = v;
  return true;
}

bool parse_hhmm(const std::string& value, int& minutes) {
  size_t colon = value.find(':');
  if (colon == std::string::npos || value.find(':', colon + 1) != std::string::npos) return false;
  int hh, mm;
  if (!parse_int(value.substr(0, colon), hh) || !parse_int(value.substr(colon + 1), mm)) return false;
  if (hh > 23 || mm > 59) return false;
  minutes = hh * 60 + mm;
  return true;
}

bool schedule_is_on(int now, int start, int stop) {
  if (start == stop) return true;
  if (start < stop) return start <= now && now < stop;
  return now >= start || now < stop;  // window crosses midnight
}

int schedule_duration(int start, int stop) {
  int minutes = ((stop - start) % 1440 + 1440) % 1440;
  return minutes ? minutes : 1440;
}

}  // namespace ml
