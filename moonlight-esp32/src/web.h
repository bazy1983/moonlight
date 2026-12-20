// Settings page + JSON API, and the captive portal in setup mode (port of web.py). Same URLs and JSON
// as the Pi version, so the two HTML pages are shared unchanged.
//
//   GET  /               settings page              | setup mode: portal page
//   GET  /api/status     moon, location, online...  | GET  /api/portal   networks, last error
//   GET  /api/settings   current settings           | POST /api/setup    {"ssid","password","location","country"}
//   POST /api/settings   partial update             | POST /api/rescan   rescan Wi-Fi
//   GET  /api/frame      current LED colors         | anything else, or another host name -> redirect to
//   POST /api/preview    play a lunar month         |   the portal, which makes phones pop it up
//   POST /api/reset-wifi back to setup mode
//   POST /api/clock/flash play the clock's top-of-the-hour flash now ("Try it")
//   GET  /api/effects    the effects library
//   POST /api/effect     play one: {"id", "color", "speed", "minutes"}; POST /api/effect/stop
//   GET  /api/update, POST /api/update/check, POST /api/update/install   software update (see ota.h)
#pragma once

#include "device.h"
#include "lamp.h"
#include "ota.h"

void web_begin(Lamp& lamp, Device& device, WifiNet& net, Ota& ota);
void web_loop();  // call from the Arduino loop
