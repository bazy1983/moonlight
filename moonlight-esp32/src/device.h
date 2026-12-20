// Top-level state machine: SETUP (hotspot + portal) -> CONNECTING -> RUN, and back (port of device.py).
// All slow work (Wi-Fi, HTTP) runs in one worker task; web handlers only validate and queue requests.
#pragma once

#include <ArduinoJson.h>

#include <atomic>
#include <string>
#include <vector>

#include "lamp.h"
#include "moon.h"
#include "settings.h"
#include "watchdog.h"
#include "wifi_net.h"

class Device {
 public:
  enum Mode { NONE, SETUP, CONNECTING, RUN };

  static constexpr double WIFI_TIMEOUT = 60;          // join + DHCP
  static constexpr double ONLINE_TIMEOUT = 90;        // internet reachable + clock synced, after joining
  static constexpr double RETRY_SAVED_EVERY = 15 * 60;
  static constexpr double PORTAL_IDLE = 5 * 60;       // don't drop the hotspot while someone uses the portal
  static constexpr uint32_t DONE_PAUSE_MS = 1500;     // let the user see 100 %
  static constexpr uint32_t HANDOFF_DELAY_MS = 3000;  // let the portal page get its reply first

  Device(SettingsStore& store, Lamp& lamp, MoonService& moon, Watchdog& watchdog, WifiNet& net);

  void start();      // worker task, once
  void loop_step();  // worker task, repeatedly

  // --- from the web server / button (other tasks) ---
  std::string submit_setup(const std::string& ssid, const std::string& password, const std::string& location,
                           const std::string& country, bool auto_location);  // error or ""
  void request_rescan() { want_rescan_ = true; }
  void request_reset() { want_reset_ = true; }
  void note_portal_activity() { portal_seen_ = mono(); }
  bool in_setup() const { return mode_ == SETUP || mode_ == CONNECTING; }
  void portal_json(JsonObject out);

 private:
  void enter_run();
  void enter_setup(const std::string& error = "");
  void scan();
  void rescan();
  void reset_wifi();
  void connect();
  bool wait_online(double timeout);
  bool retry_saved_once();
  void on_connectivity(const ConnStatus& status);
  void set_mode(Mode m);
  void stage(double v);

  SettingsStore& store_;
  Lamp& lamp_;
  MoonService& moon_;
  Watchdog& watchdog_;
  WifiNet& net_;

  std::atomic<int> mode_{NONE};
  RMutex mutex_;  // guards the fields below that the web server reads
  std::string setup_error_;
  std::vector<WifiInfo> networks_;
  std::string joining_;
  std::shared_ptr<ml::ProgressScene> progress_;
  std::string pending_ssid_, pending_password_;

  std::atomic<bool> want_connect_{false}, want_rescan_{false}, want_reset_{false};
  volatile double portal_seen_ = -1e18;
  double next_retry_ = 0;
  bool clock_was_ok_ = false;
};
