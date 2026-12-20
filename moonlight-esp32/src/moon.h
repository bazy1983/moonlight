// Today's moon phase: USNO API once a day, local calculation as fallback, cached in flash.
// Port of moon.py + geocode.py.
#pragma once

#include <functional>
#include <optional>
#include <string>

#include "settings.h"

struct MoonPhase {
  std::string date;  // local date, ISO format
  double illumination = 0;
  bool waxing = true;
  std::string phase_name;
  std::string source;  // "usno" or "local"
};

struct Location {
  double latitude = 0, longitude = 0;
  std::string name;      // shown for confirmation
  std::string timezone;  // IANA name
};

bool geocode(const std::string& query, const std::string& country, Location& out, std::string& err);
bool ip_locate(Location& out, std::string& err);
bool reverse_geocode(double lat, double lon, Location& out, std::string& err);

// Runs in the worker task. Checks every 10 minutes whether the local date changed; uses the
// network only when it did (or every 30 min while USNO keeps failing).
class MoonService {
 public:
  static constexpr double RETRY_SECONDS = 30 * 60;
  static constexpr double CHECK_SECONDS = 10 * 60;

  MoonService(SettingsStore& store, std::function<void(const MoonPhase&)> on_update)
      : store_(store), on_update_(std::move(on_update)) {}

  void begin();         // load the cached phase and show it right away
  void poll();          // call often from the worker task
  void invalidate();    // location changed or clock just synced: check again now (any task)
  bool resolve_location(std::string& err);  // setup flow
  MoonPhase refresh_now();                  // setup flow

 private:
  void tick();
  MoonPhase refresh(Settings s);
  bool ensure_location(Settings& s, std::string& err);
  void set(const MoonPhase& p);

  SettingsStore& store_;
  std::function<void(const MoonPhase&)> on_update_;
  std::optional<MoonPhase> phase_;
  double last_attempt_ = -1;
  double next_check_ = 0;
  volatile bool force_ = false;
};
