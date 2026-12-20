// Background task that renders the active scene to the WS2812B strip (port of animator.py + strip.py).
#pragma once

#include <Adafruit_NeoPixel.h>

#include "scenes.h"
#include "util.h"

class Animator {
 public:
  static constexpr double FPS = 20.0;
  static constexpr double IDLE_INTERVAL = 1.0;  // static scenes: re-check once a second (schedule edges)

  void begin(int count, int pin);
  void start();

  // Switch scenes; the time passed to the new scene restarts at 0.
  void set_scene(ml::ScenePtr scene);
  void set_brightness(double b);
  void set_power_limit(double amps);  // <= 0 = no limit
  // Change the LED count or data pin (turns the old strip off first).
  void set_strip(int count, int pin);

  bool limited();
  ml::Frame last_raw_frame();  // before brightness, for the web preview

 private:
  static void task_entry(void* self);
  void run();
  bool render_once();  // returns whether the scene is animated

  Adafruit_NeoPixel* strip_ = nullptr;
  int count_ = 0, pin_ = -1;
  ml::ScenePtr scene_;
  double scene_start_ = 0;
  double brightness_ = 1.0;
  double power_limit_ = 0;
  bool limited_ = false;
  ml::Frame last_frame_, last_raw_;
  bool have_last_ = false;
  RMutex mutex_;
  TaskHandle_t task_ = nullptr;
};
