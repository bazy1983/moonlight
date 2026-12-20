// Software updates from GitHub Releases ("Software update" on the settings page); counterpart of
// moonlight/update.py. The new firmware (release asset moonlight-esp32.bin) is written to the other
// app partition while the lamp keeps running, verified, and booted. Settings and Wi-Fi are kept.
#pragma once

#include <ArduinoJson.h>

#include <atomic>
#include <string>

#include "util.h"

class Ota {
 public:
  // From the web server (any task).
  void request_check();
  std::string request_install();  // error or ""
  void status_json(JsonObject out);

  // Worker task.
  void poll();

 private:
  void check();
  void install();
  bool available();

  RMutex mutex_;
  std::string state_ = "idle";  // idle, checking, downloading, installing, restarting, error
  std::string error_, latest_, url_, asset_url_, checked_at_;
  double progress_ = -1;  // -1 = unknown
  std::atomic<bool> want_check_{false}, want_install_{false};
};
