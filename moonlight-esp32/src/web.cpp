#include "web.h"

#include <DNSServer.h>
#include <WebServer.h>

// The two pages, built into the firmware by board_build.embed_txtfiles (NUL-terminated).
extern const char portal_html_start[] asm("_binary_web_portal_html_start");
extern const char portal_html_end[] asm("_binary_web_portal_html_end");
extern const char settings_html_start[] asm("_binary_web_settings_html_start");
extern const char settings_html_end[] asm("_binary_web_settings_html_end");

static const size_t MAX_BODY = 4096;

static WebServer server(80);
static DNSServer dns;
static bool dns_running = false;
static Lamp* lamp_;
static Device* device_;
static WifiNet* net_;
static Ota* ota_;

static void send_page(const char* start, const char* end) {
  server.sendHeader("Cache-Control", "no-store");
  server.send_P(200, "text/html; charset=utf-8", start, end - start - 1);  // drop the trailing NUL
}

static void send_json(int code, JsonDocument& doc) {
  String out;
  serializeJson(doc, out);
  server.sendHeader("Cache-Control", "no-store");
  server.send(code, "application/json", out);
}

static void send_error(int code, const std::string& msg) {
  JsonDocument doc;
  doc["error"] = msg;
  send_json(code, doc);
}

static void send_ok(int code = 202) {
  JsonDocument doc;
  doc["ok"] = true;
  send_json(code, doc);
}

// Parse the JSON body. Returns false (after replying 400) if it's too big or not JSON.
static bool read_body(JsonDocument& doc) {
  const String& raw = server.arg("plain");
  if (raw.length() > MAX_BODY) {
    send_error(400, "request too large");
    return false;
  }
  if (raw.length() == 0) {
    doc.to<JsonObject>();
    return true;
  }
  if (deserializeJson(doc, raw)) {
    send_error(400, "invalid JSON");
    return false;
  }
  return true;
}

static bool text_field(JsonDocument& body, const char* key, size_t limit, std::string& out) {
  JsonVariant v = body[key];
  if (v.isNull()) {
    out.clear();
    return true;
  }
  if (!v.is<const char*>() || strlen(v.as<const char*>()) > limit) {
    send_error(400, std::string("invalid ") + key);
    return false;
  }
  out = v.as<const char*>();
  return true;
}

static String path() {
  String p = server.uri();
  int q = p.indexOf('?');
  return q >= 0 ? p.substring(0, q) : p;
}

// --- captive portal (setup mode) -----------------------------------------------------------------

static void redirect_to_portal() {
  server.sendHeader("Location", String("http://") + HOTSPOT_IP_STR + "/");
  server.sendHeader("Cache-Control", "no-store");
  server.send(302, "text/plain", "");
}

static bool for_portal() {
  String host = server.hostHeader();
  int colon = host.indexOf(':');
  if (colon >= 0) host = host.substring(0, colon);
  return host == HOTSPOT_IP_STR;
}

static void portal_get(const String& p) {
  device_->note_portal_activity();
  if (!for_portal()) return redirect_to_portal();
  if (p == "/" || p == "/index.html") return send_page(portal_html_start, portal_html_end);
  if (p == "/api/portal") {
    JsonDocument doc;
    device_->portal_json(doc.to<JsonObject>());
    return send_json(200, doc);
  }
  redirect_to_portal();
}

static void portal_post(const String& p) {
  device_->note_portal_activity();
  if (p == "/api/setup") {
    JsonDocument body;
    if (!read_body(body)) return;
    std::string ssid, password, location, country, source;
    if (!text_field(body, "ssid", 64, ssid) || !text_field(body, "password", 64, password) ||
        !text_field(body, "location", 100, location) || !text_field(body, "country", 2, country))
      return;
    bool auto_location = body["location_source"].is<const char*>() &&
                         strcmp(body["location_source"].as<const char*>(), "auto") == 0;
    std::string err = device_->submit_setup(ssid, password, location, country, auto_location);
    if (!err.empty()) return send_error(400, err);
    JsonDocument doc;
    doc["ok"] = true;
    doc["hostname"] = MOONLIGHT_HOSTNAME;
    return send_json(202, doc);
  }
  if (p == "/api/rescan") {
    send_ok();
    device_->request_rescan();
    return;
  }
  send_error(404, "not found");
}

// --- settings page (run mode) ------------------------------------------------------------------

static void handle_get() {
  String p = path();
  if (device_->in_setup()) return portal_get(p);
  if (p == "/" || p == "/index.html") return send_page(settings_html_start, settings_html_end);
  JsonDocument doc;
  if (p == "/api/status") {
    lamp_->status_json(doc.to<JsonObject>());
  } else if (p == "/api/settings") {
    lamp_->settings().to_json(doc.to<JsonObject>());
  } else if (p == "/api/effects") {
    JsonArray list = doc["effects"].to<JsonArray>();
    for (int i = 0; i < ml::EFFECT_COUNT; i++) {
      JsonObject e = list.add<JsonObject>();
      e["id"] = ml::EFFECTS[i].id;
      e["name"] = ml::EFFECTS[i].name;
      e["group"] = ml::EFFECTS[i].group;
      e["uses_color"] = ml::EFFECTS[i].uses_color;
    }
    doc["min_speed"] = ml::EFFECT_MIN_SPEED;
    doc["max_speed"] = ml::EFFECT_MAX_SPEED;
    doc["max_minutes"] = ml::EFFECT_MAX_MINUTES;
  } else if (p == "/api/frame") {
    lamp_->frame_json(doc["pixels"].to<JsonArray>());
  } else if (p == "/api/update") {
    ota_->status_json(doc.to<JsonObject>());
  } else {
    return send_error(404, "not found");
  }
  send_json(200, doc);
}

static void handle_post() {
  String p = path();
  if (device_->in_setup()) return portal_post(p);
  if (p == "/api/settings") {
    JsonDocument body;
    if (!read_body(body)) return;
    if (!body.is<JsonObject>()) return send_error(400, "expected a JSON object of settings");
    Settings updated;
    std::string err = lamp_->update_settings(body.as<JsonObjectConst>(), updated);
    if (!err.empty()) return send_error(400, err);
    JsonDocument doc;
    updated.to_json(doc.to<JsonObject>());
    return send_json(200, doc);
  }
  if (p == "/api/preview") {
    lamp_->preview();
    return send_ok();
  }
  if (p == "/api/effect") {
    JsonDocument body;
    if (!read_body(body)) return;
    if (!body.is<JsonObject>()) return send_error(400, "expected a JSON object");
    const ml::Effect* effect = body["id"].is<const char*>() ? ml::find_effect(body["id"].as<const char*>()) : nullptr;
    if (!effect) return send_error(400, "unknown effect");
    ml::RGB color{255, 255, 255};
    if (!body["color"].isNull() && (!body["color"].is<const char*>() || !ml::hex_to_rgb(body["color"].as<const char*>(), color)))
      return send_error(400, "color must be a hex color like #FF8800");
    double speed = 1.0;
    if (!body["speed"].isNull()) {
      if (body["speed"].is<bool>() || !(body["speed"].is<double>() || body["speed"].is<long>())) speed = -1;
      else speed = body["speed"].as<double>();
      if (!(speed >= ml::EFFECT_MIN_SPEED && speed <= ml::EFFECT_MAX_SPEED))
        return send_error(400, "speed must be between 0.25 and 3");
    }
    long minutes = 0;
    if (!body["minutes"].isNull()) {
      minutes = body["minutes"].is<bool>() || !body["minutes"].is<long>() ? -1 : body["minutes"].as<long>();
      if (minutes < 0 || minutes > ml::EFFECT_MAX_MINUTES)
        return send_error(400, "minutes must be a whole number from 0 to 240");
    }
    lamp_->play_effect(effect, color, speed, static_cast<int>(minutes));
    return send_ok();
  }
  if (p == "/api/effect/stop") {
    lamp_->stop_effect();
    return send_ok();
  }
  if (p == "/api/clock/flash") {
    lamp_->test_flash();
    return send_ok();
  }
  if (p == "/api/reset-wifi") {
    send_ok();  // reply first: the network is about to change
    lamp_->reset_wifi();
    return;
  }
  if (p == "/api/update/check" || p == "/api/update/install") {
    if (p == "/api/update/check") {
      ota_->request_check();
    } else {
      std::string err = ota_->request_install();
      if (!err.empty()) return send_error(400, err);
    }
    JsonDocument doc;
    ota_->status_json(doc.to<JsonObject>());
    return send_json(202, doc);
  }
  send_error(404, "not found");
}

static void handle_any() {
  if (server.method() == HTTP_POST)
    handle_post();
  else if (server.method() == HTTP_GET || server.method() == HTTP_HEAD)
    handle_get();
  else
    send_error(405, "method not allowed");
}

void web_begin(Lamp& lamp, Device& device, WifiNet& net, Ota& ota) {
  lamp_ = &lamp;
  ota_ = &ota;
  device_ = &device;
  net_ = &net;
  server.onNotFound(handle_any);  // one dispatcher for every path, like web.py
  server.begin();
}

void web_loop() {
  // Captive DNS: every name resolves to the lamp while the hotspot is up.
  bool want_dns = net_->hotspot_up;
  if (want_dns && !dns_running) {
    dns.setErrorReplyCode(DNSReplyCode::NoError);
    dns.start(53, "*", HOTSPOT_IP);
    dns_running = true;
  } else if (!want_dns && dns_running) {
    dns.stop();
    dns_running = false;
  }
  if (dns_running) dns.processNextRequest();
  server.handleClient();
}
