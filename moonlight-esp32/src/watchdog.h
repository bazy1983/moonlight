// Tracks how long the internet has been unreachable and escalates (port of watchdog.py).
// Levels: ok -> offline -> alert (>= 5 h, red breathing) -> setup (>= 2 days, back to setup mode).
// Offline time accumulates while the lamp runs and is saved to flash, so a reboot doesn't reset it.
// Time spent powered off isn't counted (no battery-backed clock to measure it).
#pragma once

#include <functional>
#include <string>

enum class Level { OK, OFFLINE, ALERT, SETUP };

struct ConnStatus {
  int online;  // -1 = not checked yet, 0 = offline, 1 = online
  double offline_seconds;
  std::string last_online;
  Level level;
};

class Watchdog {
 public:
  double alert_after = 5 * 3600;
  double setup_after = 48 * 3600;
  double interval = 60;
  double grace = 180;  // after (re)starting, Wi-Fi needs a moment to come up
  double persist_every = 300;

  std::function<void(const ConnStatus&)> on_check;

  void begin();  // load saved state
  void start();
  void stop();
  void reset();  // fresh start after a successful (re)connection
  void poll();   // call often from the worker task
  ConnStatus status() const;

 private:
  void check();
  Level level_for(bool ok, double now) const;
  void persist();

  bool running_ = false;
  double next_check_ = 0;
  double offline_seconds_ = 0;
  std::string last_online_;
  int online_ = -1;
  int level_ = -1;  // -1 = none yet
  double session_start_ = -1, last_check_ = -1, last_persist_ = 0;
};
