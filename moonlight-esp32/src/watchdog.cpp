#include "watchdog.h"

#include <ArduinoJson.h>

#include "net.h"
#include "timeutil.h"
#include "util.h"

static const char* STATE_PATH = "/connectivity.json";
static const char* LEVEL_NAMES[] = {"ok", "offline", "alert", "setup"};

void Watchdog::begin() {
  String raw;
  JsonDocument doc;
  if (read_file(STATE_PATH, raw) && !deserializeJson(doc, raw)) {
    offline_seconds_ = doc["offline_seconds"] | 0.0;
    last_online_ = doc["last_online"] | "";
  }
}

ConnStatus Watchdog::status() const {
  return {online_, offline_seconds_, last_online_, level_ < 0 ? Level::OFFLINE : static_cast<Level>(level_)};
}

void Watchdog::start() {
  if (running_) return;
  session_start_ = last_check_ = -1;
  level_ = -1;
  running_ = true;
  next_check_ = 0;
}

void Watchdog::stop() {
  if (!running_) return;
  running_ = false;
  persist();
}

void Watchdog::reset() {
  offline_seconds_ = 0;
  last_online_ = tu::utc_iso_now();
  persist();
}

void Watchdog::poll() {
  if (!running_ || mono() < next_check_) return;
  check();
  next_check_ = mono() + interval;
}

void Watchdog::check() {
  bool ok = internet_ok();
  double now = mono();
  if (session_start_ < 0) session_start_ = now;
  if (ok) {
    bool was_offline = offline_seconds_ > 0 || online_ == 0;
    offline_seconds_ = 0;
    last_online_ = tu::utc_iso_now();
    if (was_offline || online_ < 0) persist();
  } else {
    if (last_check_ >= 0) offline_seconds_ += now - last_check_;
    if (now - last_persist_ >= persist_every || online_ != 0) persist();
  }
  last_check_ = now;
  online_ = ok ? 1 : 0;
  int level = static_cast<int>(level_for(ok, now));
  bool changed = level != level_;
  level_ = level;
  if (changed) LOG("connectivity: %s (offline %.0f min)", LEVEL_NAMES[level], offline_seconds_ / 60);
  if (on_check) on_check(status());
}

Level Watchdog::level_for(bool ok, double now) const {
  if (ok) return Level::OK;
  if (now - session_start_ < grace) return Level::OFFLINE;
  if (offline_seconds_ >= setup_after) return Level::SETUP;
  if (offline_seconds_ >= alert_after) return Level::ALERT;
  return Level::OFFLINE;
}

void Watchdog::persist() {
  last_persist_ = mono();
  JsonDocument doc;
  doc["offline_seconds"] = offline_seconds_;
  if (last_online_.empty())
    doc["last_online"] = nullptr;
  else
    doc["last_online"] = last_online_;
  String out;
  serializeJson(doc, out);
  if (!write_file_atomic(STATE_PATH, out)) LOG("could not save connectivity state");
}
