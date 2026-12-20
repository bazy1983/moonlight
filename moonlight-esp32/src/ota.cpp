#include "ota.h"

#include <HTTPUpdate.h>
#include <WiFiClientSecure.h>

#include "github_ca.h"
#include "net.h"
#include "timeutil.h"
#include "version.h"

static const char* LATEST_URL = "https://api.github.com/repos/" MOONLIGHT_REPO "/releases/latest";
static const char* ASSET_NAME = "moonlight-esp32.bin";

static bool busy(const std::string& s) {
  return s == "checking" || s == "downloading" || s == "installing" || s == "restarting";
}

bool Ota::available() { return !latest_.empty() && ml::version_newer(latest_, MOONLIGHT_VERSION); }

void Ota::request_check() {
  Guard g(mutex_);
  if (busy(state_)) return;
  state_ = "checking";
  error_.clear();
  want_check_ = true;
}

std::string Ota::request_install() {
  Guard g(mutex_);
  if (busy(state_)) return "An update is already in progress.";
  if (!available()) return "No update available. Check for updates first.";
  if (asset_url_.empty()) return "This release has no ESP32 firmware.";
  state_ = "downloading";
  error_.clear();
  progress_ = 0;
  want_install_ = true;
  return "";
}

void Ota::status_json(JsonObject o) {
  Guard g(mutex_);
  auto opt = [&](const char* key, const std::string& v) {
    if (v.empty()) o[key] = nullptr; else o[key] = v;
  };
  o["current"] = MOONLIGHT_VERSION;
  opt("latest", latest_);
  o["available"] = available();
  o["state"] = state_;
  if (progress_ < 0) o["progress"] = nullptr; else o["progress"] = progress_;
  opt("error", error_);
  o["notes"] = nullptr;
  opt("url", url_);
  opt("checked_at", checked_at_);
}

void Ota::poll() {
  if (want_check_.exchange(false)) check();
  if (want_install_.exchange(false)) install();
}

void Ota::check() {
  JsonDocument filter;  // the release JSON is large; keep only what we use
  filter["tag_name"] = true;
  filter["html_url"] = true;
  filter["assets"][0]["name"] = true;
  filter["assets"][0]["browser_download_url"] = true;
  JsonDocument doc;
  std::string err;
  bool ok = get_json(LATEST_URL, doc, err, 15000, GITHUB_ROOT_CAS, &filter) && doc["tag_name"].is<const char*>();
  Guard g(mutex_);
  if (!ok) {
    LOG("update check failed: %s", err.c_str());
    state_ = "error";
    error_ = err == "HTTP 404" ? "No releases published yet." : "Couldn't reach GitHub. Try again later.";
    return;
  }
  std::string tag = doc["tag_name"].as<const char*>();
  latest_ = (!tag.empty() && (tag[0] == 'v' || tag[0] == 'V')) ? tag.substr(1) : tag;
  url_ = doc["html_url"] | "";
  asset_url_.clear();
  for (JsonObjectConst a : doc["assets"].as<JsonArrayConst>())
    if (a["name"].is<const char*>() && strcmp(a["name"].as<const char*>(), ASSET_NAME) == 0)
      asset_url_ = a["browser_download_url"] | "";
  checked_at_ = tu::utc_iso_now();
  state_ = "idle";
  LOG("update check: running %s, latest %s%s", MOONLIGHT_VERSION, latest_.c_str(),
      asset_url_.empty() ? " (no ESP32 firmware attached)" : "");
}

void Ota::install() {
  std::string url;
  {
    Guard g(mutex_);
    url = asset_url_;
  }
  LOG("downloading update %s", url.c_str());
  WiFiClientSecure client;
  client.setCACert(GITHUB_ROOT_CAS);  // a firmware image runs with full control: always verify the server
  client.setTimeout(30);
  HTTPUpdate updater(30000);
  updater.setFollowRedirects(HTTPC_STRICT_FOLLOW_REDIRECTS);  // github.com -> release-assets host
  updater.rebootOnUpdate(false);  // reply "restarting" to the page first
  updater.onProgress([this](int done, int total) {
    Guard g(mutex_);
    progress_ = total > 0 ? static_cast<double>(done) / total : -1;
    if (total > 0 && done >= total) state_ = "installing";
  });
  t_httpUpdate_return ret = updater.update(client, url.c_str(), MOONLIGHT_VERSION);
  if (ret == HTTP_UPDATE_OK) {
    {
      Guard g(mutex_);
      state_ = "restarting";
      progress_ = -1;
    }
    LOG("update installed, restarting");
    delay(3000);  // let the settings page see it
    ESP.restart();
  }
  Guard g(mutex_);
  state_ = "error";
  progress_ = -1;
  error_ = "The update couldn't be installed (" + std::string(updater.getLastErrorString().c_str()) + ").";
  LOG("update failed: %s", updater.getLastErrorString().c_str());
}
