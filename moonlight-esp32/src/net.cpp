#include "net.h"

#include <HTTPClient.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>

#include <memory>

#include "util.h"

static const char* USER_AGENT = "moonlight-lamp/0.1 (ESP32 moon-phase lamp)";

std::string url_encode(const std::string& s) {
  static const char* hex = "0123456789ABCDEF";
  std::string out;
  for (unsigned char c : s) {
    if (isalnum(c) || c == '-' || c == '_' || c == '.' || c == '~') {
      out += static_cast<char>(c);
    } else if (c == ' ') {
      out += '+';
    } else {
      out += '%';
      out += hex[c >> 4];
      out += hex[c & 15];
    }
  }
  return out;
}

std::string with_params(const std::string& url, const Params& params) {
  std::string out = url;
  char sep = '?';
  for (const auto& kv : params) {
    out += sep;
    out += kv.first;
    out += '=';
    out += url_encode(kv.second);
    sep = '&';
  }
  return out;
}

bool get_json(const std::string& url, JsonDocument& doc, std::string& err, uint32_t timeout_ms, const char* ca_certs,
              JsonDocument* filter) {
  if (WiFi.status() != WL_CONNECTED) {
    err = "no Wi-Fi connection";
    return false;
  }
  std::unique_ptr<WiFiClient> client;
  if (url.rfind("https://", 0) == 0) {
    auto* secure = new WiFiClientSecure();
    if (ca_certs) {
      secure->setCACert(ca_certs);
    } else {
      // Not checked for public, harmless data (moon phase, place names); software updates pass roots.
      secure->setInsecure();
    }
    client.reset(secure);
  } else {
    client.reset(new WiFiClient());
  }
  HTTPClient http;
  if (!http.begin(*client, url.c_str())) {
    err = "bad URL";
    return false;
  }
  http.setUserAgent(USER_AGENT);
  http.addHeader("Accept", "application/json");
  http.setConnectTimeout(timeout_ms);
  http.setTimeout(timeout_ms);
  http.setFollowRedirects(HTTPC_STRICT_FOLLOW_REDIRECTS);
  int code = http.GET();
  if (code != 200) {
    err = code < 0 ? http.errorToString(code).c_str() : ("HTTP " + std::to_string(code));
    http.end();
    return false;
  }
  String body = http.getString();
  http.end();
  DeserializationError e =
      filter ? deserializeJson(doc, body, DeserializationOption::Filter(*filter)) : deserializeJson(doc, body);
  if (e) {
    err = std::string("bad JSON: ") + e.c_str();
    return false;
  }
  return true;
}

namespace {
struct Endpoint {
  const char* url;
  int status;
  const char* marker;
};
const Endpoint ENDPOINTS[] = {
    {"http://connectivitycheck.gstatic.com/generate_204", 204, ""},
    {"http://captive.apple.com/hotspot-detect.html", 200, "Success"},
    {"http://www.msftconnecttest.com/connecttest.txt", 200, "Microsoft Connect Test"},
};
}  // namespace

bool internet_ok() {
  if (WiFi.status() != WL_CONNECTED) return false;
  for (const Endpoint& ep : ENDPOINTS) {
    WiFiClient client;
    HTTPClient http;
    if (!http.begin(client, ep.url)) continue;
    http.setUserAgent(USER_AGENT);
    http.setConnectTimeout(8000);
    http.setTimeout(8000);
    http.setFollowRedirects(HTTPC_DISABLE_FOLLOW_REDIRECTS);  // a redirect means a captive portal
    int code = http.GET();
    bool ok = code == ep.status && (!*ep.marker || http.getString().indexOf(ep.marker) >= 0);
    http.end();
    if (ok) return true;
  }
  return false;
}
