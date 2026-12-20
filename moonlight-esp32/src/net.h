// HTTP helpers (port of http.py and connectivity.internet_ok).
#pragma once

#include <ArduinoJson.h>

#include <string>
#include <utility>
#include <vector>

using Params = std::vector<std::pair<const char*, std::string>>;

std::string url_encode(const std::string& s);
std::string with_params(const std::string& url, const Params& params);

// GET a JSON document over HTTP(S). Returns false and sets `err` on failure.
bool get_json(const std::string& url, JsonDocument& doc, std::string& err, uint32_t timeout_ms = 15000);

// True if any well-known plain-HTTP connectivity check answers exactly as expected.
// Plain HTTP on purpose: it works before NTP fixes the clock, and a captive portal's redirect
// or login page correctly counts as offline.
bool internet_ok();
