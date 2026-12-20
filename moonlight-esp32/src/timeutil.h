// Wall-clock helpers. The ESP32 has no battery-backed clock: time is valid only after NTP syncs.
#pragma once

#include <ctime>
#include <optional>
#include <string>

namespace tu {

// Start NTP. Call once, after Wi-Fi is initialized.
void begin_ntp();

// Set the local time zone from an IANA name ("America/Chicago"); unknown or empty = UTC.
void apply_timezone(const std::optional<std::string>& iana);

// True once NTP has set the clock. Latches.
bool clock_ok();

// Local time of day in minutes after midnight.
int minutes_now();

// Today's local date.
void local_today(int& y, int& m, int& d);
std::string iso_date(int y, int m, int d);

// Unix time of local noon on a date (USNO reports illumination for local noon).
time_t local_noon(int y, int m, int d);

// UTC offset in hours at a given instant (includes DST).
double utc_offset_hours(time_t t);

// Now in UTC, like Python's datetime.isoformat(timespec="seconds"): "2026-12-20T10:00:00+00:00".
std::string utc_iso_now();

}  // namespace tu
