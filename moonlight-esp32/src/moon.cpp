#include "moon.h"

#include <cmath>
#include <cstdlib>

#include "moon_calc.h"
#include "net.h"
#include "timeutil.h"

static const char* USNO_URL = "https://aa.usno.navy.mil/api/rstt/oneday";
static const char* NOMINATIM_URL = "https://nominatim.openstreetmap.org/search";
static const char* NOMINATIM_REVERSE_URL = "https://nominatim.openstreetmap.org/reverse";
static const char* OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast";
static const char* IPINFO_URL = "https://ipinfo.io/json";
static const char* IPAPI_URL = "https://ipapi.co/json/";
static const char* CACHE_PATH = "/moon.json";

static double round4(double x) { return std::round(x * 10000.0) / 10000.0; }

static std::string fmt_coord(double x) {
  char buf[24];
  snprintf(buf, sizeof buf, "%.4f", x);
  // trim trailing zeros like Python's str(float): 41.8800 -> 41.88
  std::string s = buf;
  while (s.size() > 1 && s.back() == '0') s.pop_back();
  if (s.back() == '.') s += '0';
  return s;
}

// Numbers sometimes arrive as strings (Nominatim).
static double num(JsonVariantConst v) {
  if (v.is<const char*>()) return atof(v.as<const char*>());
  return v.as<double>();
}

static std::string str(JsonVariantConst v) { return v.is<const char*>() ? v.as<const char*>() : ""; }

static std::string join_nonempty(std::initializer_list<std::string> parts) {
  std::string out;
  for (const std::string& p : parts) {
    if (p.empty()) continue;
    if (!out.empty()) out += ", ";
    out += p;
  }
  return out;
}

// --- geocoding -----------------------------------------------------------------------------

static bool timezone_for(double lat, double lon, std::string& tz, std::string& err) {
  JsonDocument doc;
  std::string url = with_params(OPEN_METEO_URL, {{"latitude", fmt_coord(lat)}, {"longitude", fmt_coord(lon)},
                                                 {"timezone", "auto"}, {"forecast_days", "1"}});
  if (!get_json(url, doc, err)) return false;
  tz = str(doc["timezone"]);
  if (tz.empty()) {
    err = "could not determine time zone";
    return false;
  }
  return true;
}

bool geocode(const std::string& query, const std::string& country, Location& out, std::string& err) {
  if (query.empty()) {
    err = "no location given";
    return false;
  }
  Params params = {{"q", query}, {"format", "jsonv2"}, {"limit", "1"}};
  std::string cc = country;
  for (char& c : cc) c = static_cast<char>(tolower(static_cast<unsigned char>(c)));
  if (!cc.empty()) params.push_back({"countrycodes", cc});
  JsonDocument doc;
  if (!get_json(with_params(NOMINATIM_URL, params), doc, err)) return false;
  JsonArrayConst results = doc.as<JsonArrayConst>();
  if (results.isNull() || results.size() == 0) {
    err = "could not find '" + query + "'";
    return false;
  }
  JsonObjectConst top = results[0];
  out.latitude = round4(num(top["lat"]));
  out.longitude = round4(num(top["lon"]));
  out.name = str(top["display_name"]);
  if (out.name.empty()) out.name = query;
  return timezone_for(out.latitude, out.longitude, out.timezone, err);
}

bool ip_locate(Location& out, std::string& err) {
  JsonDocument doc;
  double lat, lon;
  std::string name, tz;
  if (get_json(IPINFO_URL, doc, err) && doc["loc"].is<const char*>()) {
    std::string loc = doc["loc"].as<const char*>();
    size_t comma = loc.find(',');
    lat = atof(loc.substr(0, comma).c_str());
    lon = atof(loc.substr(comma + 1).c_str());
    name = join_nonempty({str(doc["city"]), str(doc["region"]), str(doc["country"])});
    tz = str(doc["timezone"]);
  } else {
    doc.clear();
    if (!get_json(IPAPI_URL, doc, err) || doc["latitude"].isNull()) {
      err = "could not detect location: " + err;
      return false;
    }
    lat = num(doc["latitude"]);
    lon = num(doc["longitude"]);
    name = join_nonempty({str(doc["city"]), str(doc["region"]), str(doc["country_name"])});
    tz = str(doc["timezone"]);
  }
  out.latitude = round4(lat);
  out.longitude = round4(lon);
  out.name = name.empty() ? fmt_coord(out.latitude) + ", " + fmt_coord(out.longitude) : name;
  if (!tz.empty()) {
    out.timezone = tz;
    return true;
  }
  return timezone_for(out.latitude, out.longitude, out.timezone, err);
}

bool reverse_geocode(double lat, double lon, Location& out, std::string& err) {
  out.latitude = lat;
  out.longitude = lon;
  out.name = fmt_coord(lat) + ", " + fmt_coord(lon);
  JsonDocument doc;
  std::string ignored;
  if (get_json(with_params(NOMINATIM_REVERSE_URL,
                           {{"lat", fmt_coord(lat)}, {"lon", fmt_coord(lon)}, {"format", "jsonv2"}, {"zoom", "10"}}),
               doc, ignored)) {
    std::string name = str(doc["display_name"]);
    if (!name.empty()) out.name = name;
  }
  return timezone_for(lat, lon, out.timezone, err);
}

// --- phase ---------------------------------------------------------------------------------

static MoonPhase local_phase(int y, int m, int d) {
  double f;
  bool waxing;
  ml::moon_illumination(static_cast<double>(tu::local_noon(y, m, d)), f, waxing);
  MoonPhase p;
  p.date = tu::iso_date(y, m, d);
  p.illumination = std::round(f * 10000.0) / 10000.0;
  p.waxing = waxing;
  p.phase_name = ml::phase_name(f, waxing);
  p.source = "local";
  return p;
}

static bool fetch_usno(int y, int m, int d, double lat, double lon, MoonPhase& out, std::string& err) {
  time_t noon = tu::local_noon(y, m, d);
  char tz[16];
  snprintf(tz, sizeof tz, "%g", tu::utc_offset_hours(noon));
  JsonDocument doc;
  std::string url = with_params(USNO_URL, {{"date", tu::iso_date(y, m, d)},
                                           {"coords", fmt_coord(lat) + "," + fmt_coord(lon)},
                                           {"tz", tz},
                                           {"dst", "false"}});  // the offset already includes DST
  if (!get_json(url, doc, err)) return false;
  JsonObjectConst data = doc["properties"]["data"];
  if (data.isNull() || !data["curphase"].is<const char*>()) {
    err = "unexpected USNO reply";
    return false;
  }
  std::string name = data["curphase"].as<const char*>();
  std::string frac = data["fracillum"].is<const char*>() ? data["fracillum"].as<const char*>()
                                                         : std::to_string(data["fracillum"].as<double>());
  if (!frac.empty() && frac.back() == '%') frac.pop_back();
  std::string lowered = name;
  for (char& c : lowered) c = static_cast<char>(tolower(static_cast<unsigned char>(c)));
  bool waxing;
  if (lowered.find("waxing") != std::string::npos || lowered.find("first") != std::string::npos) {
    waxing = true;
  } else if (lowered.find("waning") != std::string::npos || lowered.find("last") != std::string::npos ||
             lowered.find("third") != std::string::npos) {
    waxing = false;
  } else {  // New/Full Moon day: direction doesn't change the display, but keep it accurate
    double f;
    ml::moon_illumination(static_cast<double>(noon), f, waxing);
  }
  out.date = tu::iso_date(y, m, d);
  out.illumination = atof(frac.c_str()) / 100.0;
  out.waxing = waxing;
  out.phase_name = name;
  out.source = "usno";
  return true;
}

// --- service -------------------------------------------------------------------------------

void MoonService::begin() {
  String raw;
  if (!read_file(CACHE_PATH, raw)) return;
  JsonDocument doc;
  if (deserializeJson(doc, raw) || !doc["date"].is<const char*>()) return;
  MoonPhase p;
  p.date = doc["date"].as<const char*>();
  p.illumination = doc["illumination"].as<double>();
  p.waxing = doc["waxing"].as<bool>();
  p.phase_name = str(doc["phase_name"]);
  p.source = str(doc["source"]);
  phase_ = p;
  on_update_(p);  // show the cached phase right away
}

void MoonService::invalidate() {
  force_ = true;
  next_check_ = 0;
}

void MoonService::poll() {
  if (mono() < next_check_) return;
  next_check_ = mono() + CHECK_SECONDS;
  tick();
}

bool MoonService::resolve_location(std::string& err) {
  Settings s = store_.get();
  return ensure_location(s, err);
}

MoonPhase MoonService::refresh_now() {
  force_ = false;
  last_attempt_ = mono();
  MoonPhase p = refresh(store_.get());
  set(p);
  return p;
}

void MoonService::tick() {
  if (!tu::clock_ok()) return;  // wrong clock = wrong date; keep showing the cached phase
  Settings s = store_.get();
  tu::apply_timezone(s.timezone);
  int y, m, d;
  tu::local_today(y, m, d);
  std::string today = tu::iso_date(y, m, d);
  if (!force_ && phase_ && phase_->date == today) {
    if (phase_->source == "usno") return;
    if (last_attempt_ >= 0 && mono() - last_attempt_ < RETRY_SECONDS) return;
  }
  force_ = false;
  last_attempt_ = mono();
  set(refresh(s));
}

MoonPhase MoonService::refresh(Settings s) {
  std::string err;
  if (!ensure_location(s, err) && !err.empty())
    LOG("geocoding '%s' failed: %s", s.location_query.c_str(), err.c_str());
  tu::apply_timezone(s.timezone);
  int y, m, d;
  tu::local_today(y, m, d);
  if (s.latitude && s.longitude) {
    MoonPhase p;
    if (fetch_usno(y, m, d, *s.latitude, *s.longitude, p, err)) {
      LOG("moon (USNO): %s, %.0f%%", p.phase_name.c_str(), p.illumination * 100);
      return p;
    }
    LOG("USNO fetch failed, using local calculation: %s", err.c_str());
  }
  MoonPhase p = local_phase(y, m, d);
  LOG("moon (local): %s, %.1f%%", p.phase_name.c_str(), p.illumination * 100);
  return p;
}

bool MoonService::ensure_location(Settings& s, std::string& err) {
  if (s.latitude && s.timezone) return true;
  Location loc;
  bool ok;
  if (s.location_source == "device" && s.latitude && s.longitude) {
    ok = reverse_geocode(*s.latitude, *s.longitude, loc, err);
  } else if (s.location_source == "auto") {
    ok = ip_locate(loc, err);
  } else if (!s.location_query.empty()) {
    ok = geocode(s.location_query, s.country, loc, err);
  } else {
    return false;  // nothing to look up (err stays empty)
  }
  if (!ok) return false;
  s.latitude = loc.latitude;
  s.longitude = loc.longitude;
  s.location_name = loc.name;
  s.timezone = loc.timezone;
  store_.apply_geocode(s);
  LOG("location (%s '%s') resolved to %s (%s)", s.location_source.c_str(), s.location_query.c_str(), loc.name.c_str(),
      loc.timezone.c_str());
  return true;
}

void MoonService::set(const MoonPhase& p) {
  phase_ = p;
  JsonDocument doc;
  doc["date"] = p.date;
  doc["illumination"] = p.illumination;
  doc["waxing"] = p.waxing;
  doc["phase_name"] = p.phase_name;
  doc["source"] = p.source;
  String out;
  serializeJson(doc, out);
  if (!write_file_atomic(CACHE_PATH, out)) LOG("could not write moon cache");
  on_update_(p);
}
