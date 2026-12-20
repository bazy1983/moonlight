// Wi-Fi control on the ESP32 (replaces NetworkManager in nm.py): the "moonlight-wifi" hotspot,
// joining the home network, and the saved credentials.
#pragma once

#include <IPAddress.h>

#include <atomic>
#include <string>
#include <vector>

static const char* HOTSPOT_SSID = "moonlight-wifi";
static const IPAddress HOTSPOT_IP(10, 42, 0, 1);  // same address as the Pi version
static const char* HOTSPOT_IP_STR = "10.42.0.1";

struct WifiInfo {
  std::string ssid;
  int signal;  // 0..100
  bool secure;
};

class WifiNet {
 public:
  void begin(const char* hostname);
  bool has_saved();
  void begin_saved();  // RUN mode: join the saved network in the background (auto-reconnects)
  void start_hotspot();
  void stop_hotspot();
  // Join a network and wait for an IP address; on success it replaces the saved network.
  // On failure returns false with a friendly message and leaves nothing saved.
  bool connect(const std::string& ssid, const std::string& password, double timeout, std::string& err);
  bool try_saved(double timeout);  // true once the saved network gives us an IP address
  void forget();
  std::vector<WifiInfo> scan();

  // The Arduino loop runs the captive DNS server while this is true.
  std::atomic<bool> hotspot_up{false};

 private:
  bool load(std::string& ssid, std::string& password);
  bool join(const std::string& ssid, const std::string& password, double timeout, int& last_status);
  const char* hostname_ = "moonlight";
};
