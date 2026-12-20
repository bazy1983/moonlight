#include "timeutil.h"

#include <Arduino.h>

#include <cstdlib>
#include <cstring>

#include "tz_db.h"
#include "util.h"

namespace tu {

static std::string applied = "\x01";  // force the first apply
static bool synced = false;

static const char* posix_for(const std::string& iana) {
  unsigned lo = 0, hi = TZ_DB_COUNT;
  while (lo < hi) {
    unsigned mid = (lo + hi) / 2;
    int c = std::strcmp(TZ_DB[mid].name, iana.c_str());
    if (c == 0) return TZ_DB[mid].posix;
    if (c < 0)
      lo = mid + 1;
    else
      hi = mid;
  }
  return nullptr;
}

void begin_ntp() {
  configTime(0, 0, "pool.ntp.org", "time.google.com", "time.cloudflare.com");
  applied = "\x01";  // configTime resets TZ; re-apply ours on the next call
}

void apply_timezone(const std::optional<std::string>& iana) {
  std::string name = iana.value_or("");
  if (name == applied) return;
  const char* posix = name.empty() ? "UTC0" : posix_for(name);
  if (!posix) {
    LOG("unknown time zone '%s', using UTC", name.c_str());
    posix = "UTC0";
  }
  setenv("TZ", posix, 1);
  tzset();
  applied = name;
  if (!name.empty()) LOG("time zone %s (%s)", name.c_str(), posix);
}

bool clock_ok() {
  if (!synced) synced = time(nullptr) > 1735689600;  // 2025-01-01: NTP has run
  return synced;
}

int minutes_now() {
  time_t now = time(nullptr);
  struct tm lt;
  localtime_r(&now, &lt);
  return lt.tm_hour * 60 + lt.tm_min;
}

void local_today(int& y, int& m, int& d) {
  time_t now = time(nullptr);
  struct tm lt;
  localtime_r(&now, &lt);
  y = lt.tm_year + 1900;
  m = lt.tm_mon + 1;
  d = lt.tm_mday;
}

std::string iso_date(int y, int m, int d) {
  char buf[16];
  snprintf(buf, sizeof buf, "%04d-%02d-%02d", y, m, d);
  return buf;
}

time_t local_noon(int y, int m, int d) {
  struct tm tm = {};
  tm.tm_year = y - 1900;
  tm.tm_mon = m - 1;
  tm.tm_mday = d;
  tm.tm_hour = 12;
  tm.tm_isdst = -1;
  return mktime(&tm);
}

// Days since 1970-01-01 for a civil date (Howard Hinnant's algorithm).
static long days_from_civil(int y, int m, int d) {
  y -= m <= 2;
  const long era = (y >= 0 ? y : y - 399) / 400;
  const unsigned yoe = static_cast<unsigned>(y - era * 400);
  const unsigned doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
  const unsigned doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
  return era * 146097 + static_cast<long>(doe) - 719468;
}

static long long seconds_of(const struct tm& t) {
  return days_from_civil(t.tm_year + 1900, t.tm_mon + 1, t.tm_mday) * 86400LL + t.tm_hour * 3600 + t.tm_min * 60 +
         t.tm_sec;
}

double utc_offset_hours(time_t t) {
  struct tm lt, gt;
  localtime_r(&t, &lt);
  gmtime_r(&t, &gt);
  return (seconds_of(lt) - seconds_of(gt)) / 3600.0;
}

std::string utc_iso_now() {
  time_t now = time(nullptr);
  struct tm gt;
  gmtime_r(&now, &gt);
  char buf[32];
  strftime(buf, sizeof buf, "%Y-%m-%dT%H:%M:%S+00:00", &gt);
  return buf;
}

}  // namespace tu
