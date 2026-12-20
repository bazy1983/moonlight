// Daily on/off window, e.g. 18:00 -> 06:00 (port of moonlight/schedule.py). Times are minutes after midnight.
#pragma once

#include <string>

namespace ml {

// "HH:MM" -> minutes after midnight. Returns false if invalid.
bool parse_hhmm(const std::string& value, int& minutes);

// True if `now` is inside [start, stop). start == stop means on all day.
bool schedule_is_on(int now, int start, int stop);

// Length of the window in minutes; start == stop is a full day.
int schedule_duration(int start, int stop);

}  // namespace ml
