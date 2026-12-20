// Moonlight for ESP32: a lamp that follows the moon. Port of the Raspberry Pi version (../moonlight).
//
// Tasks:
//   animator (core 1) - renders the current scene to the LED strip, 20 fps or idle at 1 fps
//   worker   (core 0) - Wi-Fi state machine, connectivity watchdog, moon phase service (slow, blocking work)
//   Arduino loop      - web server, captive DNS, reset button
#include <Arduino.h>
#include <ESPmDNS.h>
#include <LittleFS.h>

#include "animator.h"
#include "device.h"
#include "lamp.h"
#include "moon.h"
#include "ota.h"
#include "settings.h"
#include "timeutil.h"
#include "watchdog.h"
#include "web.h"
#include "wifi_net.h"

static SettingsStore store;
static Animator animator;
static Lamp lamp(store, animator);
static MoonService moon(store, [](const MoonPhase& p) { lamp.on_moon_update(p); });
static Watchdog watchdog;
static WifiNet net;
static Device device(store, lamp, moon, watchdog, net);
static Ota ota;

// --- reset button: hold 5 s to forget Wi-Fi and start setup mode (port of button.py) ---------

static const uint32_t HOLD_MS = 5000, POLL_MS = 100;
static int button_pin = -1;
static uint32_t held_ms = 0, last_poll = 0;
static bool fired = false;

static void button_begin(std::optional<int> pin) {
  if (!pin || *pin < 0) return;
  button_pin = *pin;
  pinMode(button_pin, INPUT_PULLUP);
  LOG("reset button on GPIO%d (hold %u s)", button_pin, HOLD_MS / 1000);
}

static void button_poll() {
  if (button_pin < 0 || millis() - last_poll < POLL_MS) return;
  last_poll = millis();
  if (digitalRead(button_pin) != LOW) {
    held_ms = 0;
    fired = false;
    return;
  }
  held_ms += POLL_MS;
  if (!fired && held_ms >= HOLD_MS) {
    fired = true;
    LOG("reset button held for %u s", HOLD_MS / 1000);
    device.request_reset();
  }
}

// --- worker task -------------------------------------------------------------------------------

static void worker(void*) {
  device.start();
  for (;;) {
    device.loop_step();
    ota.poll();
    delay(100);
  }
}

void setup() {
  Serial.begin(115200);
  delay(200);
  LOG("moonlight %s starting", MOONLIGHT_VERSION);
  if (!LittleFS.begin(true)) LOG("LittleFS unavailable: settings won't be saved");

  store.load();
  Settings s = store.get();
  net.begin(MOONLIGHT_HOSTNAME);
  tu::begin_ntp();
  tu::apply_timezone(s.timezone);

  animator.begin(s.led_count, s.gpio_pin);
  animator.set_brightness(s.brightness);
  lamp.on_location_changed = [] { moon.invalidate(); };
  lamp.refresh();
  animator.start();

  watchdog.begin();
  moon.begin();
  button_begin(s.button_pin);

  if (MDNS.begin(MOONLIGHT_HOSTNAME)) MDNS.addService("http", "tcp", 80);
  web_begin(lamp, device, net, ota);
  LOG("settings page on http://%s.local", MOONLIGHT_HOSTNAME);

  // Wi-Fi and HTTPS (TLS) need a deep stack.
  xTaskCreatePinnedToCore(worker, "worker", 16384, nullptr, 1, nullptr, 0);
}

void loop() {
  web_loop();
  button_poll();
  delay(2);
}
