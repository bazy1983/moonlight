#include "wifi_net.h"

#include <ArduinoJson.h>
#include <LittleFS.h>
#include <WiFi.h>

#include <algorithm>
#include <map>

#include "util.h"

static const char* WIFI_PATH = "/wifi.json";

void WifiNet::begin(const char* hostname) {
  hostname_ = hostname;
  WiFi.persistent(false);  // we keep the credentials ourselves
  WiFi.setHostname(hostname);
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.setSleep(true);  // modem sleep between beacons; plenty for a lamp
}

bool WifiNet::load(std::string& ssid, std::string& password) {
  String raw;
  JsonDocument doc;
  if (!read_file(WIFI_PATH, raw) || deserializeJson(doc, raw) || !doc["ssid"].is<const char*>()) return false;
  ssid = doc["ssid"].as<const char*>();
  password = doc["password"] | "";
  return !ssid.empty();
}

bool WifiNet::has_saved() {
  std::string s, p;
  return load(s, p);
}

void WifiNet::begin_saved() {
  std::string ssid, password;
  if (!load(ssid, password)) return;
  WiFi.mode(WIFI_STA);
  WiFi.setHostname(hostname_);
  WiFi.begin(ssid.c_str(), password.empty() ? nullptr : password.c_str());
  LOG("joining saved Wi-Fi '%s'", ssid.c_str());
}

void WifiNet::start_hotspot() {
  WiFi.disconnect(false, false);
  WiFi.mode(WIFI_AP);
  WiFi.softAPConfig(HOTSPOT_IP, HOTSPOT_IP, IPAddress(255, 255, 255, 0));
  WiFi.softAP(HOTSPOT_SSID);  // open network, like the Pi's hotspot
  hotspot_up = true;
  LOG("hotspot %s up on %s", HOTSPOT_SSID, HOTSPOT_IP_STR);
}

void WifiNet::stop_hotspot() {
  hotspot_up = false;
  delay(200);  // let the Arduino loop stop the DNS server
  WiFi.softAPdisconnect(true);
  WiFi.mode(WIFI_STA);
  LOG("hotspot down");
}

bool WifiNet::join(const std::string& ssid, const std::string& password, double timeout, int& last_status) {
  WiFi.mode(WIFI_STA);
  WiFi.setHostname(hostname_);
  WiFi.begin(ssid.c_str(), password.empty() ? nullptr : password.c_str());
  double deadline = mono() + timeout;
  last_status = WiFi.status();
  while (mono() < deadline) {
    int st = WiFi.status();
    if (st == WL_CONNECTED) return true;
    if (st != WL_IDLE_STATUS && st != WL_DISCONNECTED) last_status = st;
    delay(250);
  }
  return false;
}

bool WifiNet::connect(const std::string& ssid, const std::string& password, double timeout, std::string& err) {
  int last = 0;
  LOG("joining '%s'", ssid.c_str());
  if (join(ssid, password, timeout, last)) {
    JsonDocument doc;
    doc["ssid"] = ssid;
    doc["password"] = password;
    String out;
    serializeJson(doc, out);
    write_file_atomic(WIFI_PATH, out);
    LOG("connected to '%s', IP %s", ssid.c_str(), WiFi.localIP().toString().c_str());
    return true;
  }
  WiFi.disconnect(false, false);
  if (last == WL_NO_SSID_AVAIL)
    err = "Couldn’t find “" + ssid + "”. Move the lamp closer to the router and try again.";
  else if (last == WL_CONNECT_FAILED)
    err = "Couldn’t join “" + ssid + "”: the password is wrong.";
  else
    err = "Joining “" + ssid + "” took too long. Check the password and try again.";
  LOG("joining '%s' failed (status %d)", ssid.c_str(), last);
  return false;
}

bool WifiNet::try_saved(double timeout) {
  std::string ssid, password;
  if (!load(ssid, password)) return false;
  int last;
  bool ok = join(ssid, password, timeout, last);
  LOG("try saved Wi-Fi '%s': %s", ssid.c_str(), ok ? "ok" : "failed");
  if (!ok) WiFi.disconnect(false, false);
  return ok;
}

void WifiNet::forget() {
  LittleFS.remove(WIFI_PATH);
  WiFi.disconnect(false, true);
  LOG("saved Wi-Fi forgotten");
}

std::vector<WifiInfo> WifiNet::scan() {
  if (WiFi.getMode() == WIFI_AP) WiFi.mode(WIFI_AP_STA);
  int n = WiFi.scanNetworks();
  std::map<std::string, WifiInfo> best;  // one entry per name, strongest signal
  for (int i = 0; i < n; i++) {
    std::string ssid = WiFi.SSID(i).c_str();
    if (ssid.empty()) continue;
    int signal = std::max(0, std::min(100, 2 * (WiFi.RSSI(i) + 100)));
    bool secure = WiFi.encryptionType(i) != WIFI_AUTH_OPEN;
    auto it = best.find(ssid);
    if (it == best.end() || it->second.signal < signal) best[ssid] = {ssid, signal, secure};
  }
  WiFi.scanDelete();
  std::vector<WifiInfo> out;
  for (auto& kv : best) out.push_back(kv.second);
  std::sort(out.begin(), out.end(), [](const WifiInfo& a, const WifiInfo& b) { return a.signal > b.signal; });
  LOG("Wi-Fi scan: %u networks", static_cast<unsigned>(out.size()));
  return out;
}
