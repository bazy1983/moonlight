#include "device.h"

#include "net.h"
#include "timeutil.h"

static const char* MODE_NAMES[] = {nullptr, "setup", "connecting", "run"};

Device::Device(SettingsStore& store, Lamp& lamp, MoonService& moon, Watchdog& watchdog, WifiNet& net)
    : store_(store), lamp_(lamp), moon_(moon), watchdog_(watchdog), net_(net) {
  lamp_.on_reset_wifi = [this] { request_reset(); };
  watchdog_.on_check = [this](const ConnStatus& s) { on_connectivity(s); };
}

void Device::set_mode(Mode m) {
  LOG("mode: %s -> %s", MODE_NAMES[mode_] ? MODE_NAMES[mode_] : "none", MODE_NAMES[m]);
  mode_ = m;
  lamp_.mode = MODE_NAMES[m];
}

void Device::stage(double v) {
  Guard g(mutex_);
  if (progress_) progress_->set_progress(v);
}

// --- entering modes --------------------------------------------------------------------------

void Device::start() {
  if (net_.has_saved()) {
    net_.begin_saved();
    enter_run();
  } else {
    enter_setup();
  }
}

void Device::enter_run() {
  set_mode(RUN);
  {
    Guard g(mutex_);
    setup_error_.clear();
    progress_.reset();
  }
  lamp_.set_override(nullptr);
  watchdog_.start();
}

void Device::enter_setup(const std::string& error) {
  if (mode_ == SETUP) {
    Guard g(mutex_);
    if (!error.empty()) setup_error_ = error;
    return;
  }
  set_mode(SETUP);
  {
    Guard g(mutex_);
    setup_error_ = error;
  }
  watchdog_.stop();
  lamp_.set_override(ml::setup_scene());
  scan();
  net_.start_hotspot();
  next_retry_ = mono() + RETRY_SAVED_EVERY;
}

void Device::scan() {
  std::vector<WifiInfo> found = net_.scan();
  Guard g(mutex_);
  networks_ = found;
}

// Portal "Rescan" button. The radio can't scan well while hosting, so the hotspot blinks off.
void Device::rescan() {
  if (mode_ != SETUP) return;
  delay(HANDOFF_DELAY_MS);
  net_.stop_hotspot();
  scan();
  net_.start_hotspot();
}

// Settings page button / long press on the reset button: forget Wi-Fi, start setup.
void Device::reset_wifi() {
  LOG("Wi-Fi reset requested");
  if (mode_ == SETUP) return;
  watchdog_.stop();
  net_.forget();
  enter_setup();
}

// --- setup -> connecting -> run ----------------------------------------------------------------

std::string Device::submit_setup(const std::string& ssid_in, const std::string& password,
                                 const std::string& location_in, const std::string& country, bool auto_location) {
  auto trim = [](const std::string& s) {
    size_t a = s.find_first_not_of(" \t\r\n"), b = s.find_last_not_of(" \t\r\n");
    return a == std::string::npos ? std::string() : s.substr(a, b - a + 1);
  };
  std::string ssid = trim(ssid_in), location = trim(location_in);
  if (ssid.empty()) return "Choose a Wi-Fi network.";
  if (location.empty() && !auto_location) return "Enter your zip code or city, or use your current location.";
  if (!password.empty() && (password.size() < 8 || password.size() > 63)) return "Wi-Fi passwords are 8 to 63 characters.";
  {
    Guard g(mutex_);
    if (mode_ != SETUP) return "The lamp is not in setup mode.";
    set_mode(CONNECTING);
    setup_error_.clear();
    joining_ = ssid;
    progress_ = std::make_shared<ml::ProgressScene>();
    pending_ssid_ = ssid;
    pending_password_ = password;
  }
  lamp_.set_override(progress_);
  // Save the location right away so it survives a failed attempt.
  std::string cc = trim(country);
  for (char& c : cc) c = static_cast<char>(tolower(static_cast<unsigned char>(c)));
  if (auto_location)
    store_.update_location("auto", "", "");
  else
    store_.update_location("search", location, cc);
  want_connect_ = true;
  return "";
}

void Device::connect() {
  std::string ssid, password;
  {
    Guard g(mutex_);
    ssid = pending_ssid_;
    password = pending_password_;
    pending_password_.clear();
  }
  std::string err;
  stage(0.0);
  delay(HANDOFF_DELAY_MS);
  net_.stop_hotspot();
  stage(0.2);
  if (net_.connect(ssid, password, WIFI_TIMEOUT, err)) {
    stage(0.4);
    if (wait_online(ONLINE_TIMEOUT)) {
      stage(0.6);
      std::string geo_err;
      if (!moon_.resolve_location(geo_err) && !geo_err.empty())
        LOG("location lookup failed during setup: %s", geo_err.c_str());
      stage(0.8);
      moon_.refresh_now();
      stage(1.0);
      delay(DONE_PAUSE_MS);
      watchdog_.reset();
      enter_run();
      return;
    }
    net_.forget();
    err = "Joined “" + ssid + "”, but it has no internet connection.";
  }
  LOG("setup failed: %s", err.c_str());
  mode_ = NONE;  // allow enter_setup to run fully again
  enter_setup(err);
}

bool Device::wait_online(double timeout) {
  double deadline = mono() + timeout;
  for (;;) {
    if (internet_ok() && tu::clock_ok()) return true;
    if (mono() >= deadline) return false;
    delay(3000);
  }
}

// --- in setup mode: periodically try the old network again ---------------------------------------

bool Device::retry_saved_once() {
  if (mode_ != SETUP || !net_.has_saved()) return false;
  if (mono() - portal_seen_ < PORTAL_IDLE) return false;  // someone is setting the lamp up right now
  net_.stop_hotspot();
  bool ok = net_.try_saved(WIFI_TIMEOUT) && wait_online(ONLINE_TIMEOUT);
  if (!ok) {
    net_.start_hotspot();
    return false;
  }
  LOG("saved Wi-Fi is back, leaving setup mode");
  watchdog_.reset();
  enter_run();
  return true;
}

// --- watchdog ----------------------------------------------------------------------------------

void Device::on_connectivity(const ConnStatus& status) {
  lamp_.update_connectivity(status);
  if (!clock_was_ok_ && tu::clock_ok()) {
    clock_was_ok_ = true;
    lamp_.refresh();      // schedule can be trusted now
    moon_.invalidate();   // and the date is right
  }
  if (status.level == Level::SETUP && mode_ == RUN) {
    LOG("offline for %.1f days, starting setup mode", status.offline_seconds / 86400);
    enter_setup();
  }
}

// --- worker loop --------------------------------------------------------------------------------

void Device::loop_step() {
  if (want_reset_.exchange(false)) reset_wifi();
  if (want_connect_.exchange(false)) connect();
  if (want_rescan_.exchange(false)) rescan();

  if (mode_ == RUN) watchdog_.poll();
  if (mode_ == SETUP && mono() >= next_retry_) {
    next_retry_ = mono() + RETRY_SAVED_EVERY;
    retry_saved_once();
  }
  // Clock synced but no watchdog check yet (e.g. right after boot): refresh schedule and date now.
  if (!clock_was_ok_ && tu::clock_ok()) {
    clock_was_ok_ = true;
    lamp_.refresh();
    moon_.invalidate();
  }
  moon_.poll();
  lamp_.poll();
}

void Device::portal_json(JsonObject o) {
  Guard g(mutex_);
  o["mode"] = MODE_NAMES[mode_] ? MODE_NAMES[mode_] : nullptr;
  JsonArray nets = o["networks"].to<JsonArray>();
  for (const WifiInfo& n : networks_) {
    JsonObject j = nets.add<JsonObject>();
    j["ssid"] = n.ssid;
    j["signal"] = n.signal;
    j["secure"] = n.secure;
  }
  if (setup_error_.empty()) o["error"] = nullptr; else o["error"] = setup_error_;
  if (joining_.empty()) o["joining"] = nullptr; else o["joining"] = joining_;
  o["hostname"] = MOONLIGHT_HOSTNAME;
}
