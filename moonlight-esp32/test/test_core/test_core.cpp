// Host-side tests for the pure logic: `pio test -e native`.
// Expected values were produced by the Raspberry Pi (Python) version, so both lamps behave the same.
#include <unity.h>

#include <cmath>

#include "color.h"
#include "moon_calc.h"
#include "power.h"
#include "render.h"
#include "scenes.h"
#include "schedule.h"
#include "version.h"
#include "clock_cases.h"
#include "effects.h"
#include "effect_cases.h"

using namespace ml;

static const RGB W{1, 1, 1};

static void assert_frame(const Frame& f, const char* pattern) {  // '#' = W, '.' = off
  TEST_ASSERT_EQUAL_size_t(std::char_traits<char>::length(pattern), f.size());
  for (size_t i = 0; i < f.size(); i++) TEST_ASSERT_TRUE_MESSAGE(f[i] == (pattern[i] == '#' ? W : OFF), pattern);
}

void test_kelvin() {
  TEST_ASSERT_TRUE((kelvin_to_rgb(4000) == RGB{255, 206, 166}));
  TEST_ASSERT_TRUE((kelvin_to_rgb(2700) == RGB{255, 167, 87}));
  TEST_ASSERT_TRUE((kelvin_to_rgb(6500) == RGB{255, 254, 250}));
}

void test_hex() {
  RGB c;
  TEST_ASSERT_TRUE(hex_to_rgb("#FFCEA6", c));
  TEST_ASSERT_TRUE((c == RGB{255, 206, 166}));
  TEST_ASSERT_TRUE(hex_to_rgb("f0a", c));
  TEST_ASSERT_TRUE((c == RGB{255, 0, 170}));
  TEST_ASSERT_FALSE(hex_to_rgb("#12345", c));
  TEST_ASSERT_FALSE(hex_to_rgb("#GGGGGG", c));
  TEST_ASSERT_EQUAL_STRING("#FFCEA6", rgb_to_hex({255, 206, 166}).c_str());
}

void test_moon_frame() {
  assert_frame(moon_frame(7, 0.5, true, W), "..###..");
  assert_frame(moon_frame(10, 0.25, false, W), "#........#");
  assert_frame(moon_frame(5, 1.0, true, W), "#####");
  assert_frame(moon_frame(5, 0.0, true, W), ".....");
  assert_frame(moon_frame(5, 1.0, false, W), "#####");
  assert_frame(moon_frame(4, 0.0, false, W), "....");
}

void test_progress_frame() {
  Frame f = progress_frame(5, 0.5, GREEN);
  TEST_ASSERT_TRUE(f[0] == GREEN);
  TEST_ASSERT_TRUE(f[1] == GREEN);
  TEST_ASSERT_TRUE((f[2] == RGB{0, 128, 0}));  // half-even rounding, like Python
  TEST_ASSERT_TRUE(f[3] == OFF);
}

void test_breathing() {
  TEST_ASSERT_FLOAT_WITHIN(1e-9, 0.0, breathing_level(0, 2));
  TEST_ASSERT_FLOAT_WITHIN(1e-9, 1.0, breathing_level(1, 2));
}

void test_schedule() {
  int a, b;
  TEST_ASSERT_TRUE(parse_hhmm("18:00", a));
  TEST_ASSERT_TRUE(parse_hhmm("06:30", b));
  TEST_ASSERT_EQUAL(1080, a);
  TEST_ASSERT_EQUAL(390, b);
  TEST_ASSERT_FALSE(parse_hhmm("25:00", a));
  TEST_ASSERT_FALSE(parse_hhmm("nope", a));
  TEST_ASSERT_TRUE(schedule_is_on(23 * 60, 1080, 390));
  TEST_ASSERT_TRUE(schedule_is_on(60, 1080, 390));
  TEST_ASSERT_FALSE(schedule_is_on(12 * 60, 1080, 390));
  TEST_ASSERT_TRUE(schedule_is_on(12 * 60, 600, 600));
  TEST_ASSERT_EQUAL(750, schedule_duration(1080, 390));
  TEST_ASSERT_EQUAL(1440, schedule_duration(600, 600));
}

void test_power() {
  Frame f(10, RGB{255, 255, 255});
  TEST_ASSERT_FLOAT_WITHIN(1e-9, 0.6, frame_amps(f));
  TEST_ASSERT_FLOAT_WITHIN(1e-9, 0.5, limit_factor(f, 0.5, 0));       // no limit
  TEST_ASSERT_FLOAT_WITHIN(1e-9, 0.5, limit_factor(f, 0.5, 1.0));     // under the limit
  TEST_ASSERT_FLOAT_WITHIN(1e-9, (0.2 - 0.01) / 0.6, limit_factor(f, 1.0, 0.2));
}

void test_moon_calc() {
  // Reference values from moonlight/moon_calc.py.
  struct { double ts, fraction; bool waxing; } cases[] = {
      {1766232000, 0.0017118782963522206, true},
      {1700000000, 0.026982596478333565, true},
      {1735732800, 0.027949133651357594, true},
  };
  for (auto& c : cases) {
    double f;
    bool w;
    moon_illumination(c.ts, f, w);
    TEST_ASSERT_DOUBLE_WITHIN(1e-9, c.fraction, f);
    TEST_ASSERT_EQUAL(c.waxing, w);
  }
  TEST_ASSERT_EQUAL_STRING("Waxing Gibbous", phase_name(0.7, true).c_str());
  TEST_ASSERT_EQUAL_STRING("Last Quarter", phase_name(0.5, false).c_str());
}

void test_scheduled_scene_fades() {
  int now = 12 * 60;
  auto inner = std::make_shared<MoonScene>(1.0, true, RGB{200, 200, 200});
  ScheduledScene s(inner, 18 * 60, 6 * 60, [&] { return now; });
  TEST_ASSERT_TRUE(s.frame(3, 0)[0] == OFF);  // outside the window: off right away
  TEST_ASSERT_FALSE(s.animated());
  now = 19 * 60;
  TEST_ASSERT_TRUE((s.frame(3, 1.5)[0] == RGB{100, 100, 100}));  // halfway through a 3 s fade
  TEST_ASSERT_TRUE(s.animated());
  TEST_ASSERT_TRUE((s.frame(3, 10)[0] == RGB{200, 200, 200}));
  TEST_ASSERT_FALSE(s.animated());
}

void test_versions() {
  TEST_ASSERT_TRUE(version_newer("0.3.0", "0.2.0"));
  TEST_ASSERT_TRUE(version_newer("v0.10.0", "0.9.9"));
  TEST_ASSERT_TRUE(version_newer("1.0", "0.99.99"));
  TEST_ASSERT_FALSE(version_newer("0.2.0", "0.2.0"));
  TEST_ASSERT_FALSE(version_newer("v0.1.9", "0.2.0"));
  TEST_ASSERT_FALSE(version_newer("1.2.0-beta", "1.2.0"));
  TEST_ASSERT_FALSE(version_newer("nonsense", "0.0.1"));
}

void test_clock_matches_python() {
  int k = 0;
  for (const ClockCase& c : CLOCK_CASES) {
    Frame base = moon_frame(c.n, c.illumination, c.waxing, CLOCK_MOON_COLOR);
    Frame f = clock_frame(base, c.style, c.hour, c.minute, c.second, c.flash_t);
    TEST_ASSERT_EQUAL(c.n, static_cast<int>(f.size()));
    for (int i = 0; i < c.n; i++) {
      char msg[64];
      snprintf(msg, sizeof msg, "case %d, LED %d", k, i);
      TEST_ASSERT_EQUAL_UINT8_MESSAGE(c.expected[3 * i], f[i].r, msg);
      TEST_ASSERT_EQUAL_UINT8_MESSAGE(c.expected[3 * i + 1], f[i].g, msg);
      TEST_ASSERT_EQUAL_UINT8_MESSAGE(c.expected[3 * i + 2], f[i].b, msg);
    }
    k++;
  }
}

void test_ring_position() {
  TEST_ASSERT_DOUBLE_WITHIN(1e-9, 45, ring_position(60, 0.0));   // 12 o'clock
  TEST_ASSERT_DOUBLE_WITHIN(1e-9, 30, ring_position(60, 0.25));  // 3 o'clock
  TEST_ASSERT_DOUBLE_WITHIN(1e-9, 0, ring_position(60, 0.75));   // 9 o'clock = LED 1
  TEST_ASSERT_DOUBLE_WITHIN(1e-9, 1.0, flash_elapsed(0, 1.0));
  TEST_ASSERT_TRUE(flash_elapsed(1, 0.5) < 0);
}

void test_effects_match_python() {
  for (const EffectCase& c : EFFECT_CASES) {
    Frame f = effect_frame(c.id, c.n, c.t, c.color, c.speed);
    TEST_ASSERT_EQUAL(c.n, static_cast<int>(f.size()));
    for (int i = 0; i < c.n; i++) {
      char msg[96];
      snprintf(msg, sizeof msg, "%s n=%d t=%g, LED %d", c.id, c.n, c.t, i);
      TEST_ASSERT_EQUAL_UINT8_MESSAGE(c.expected[3 * i], f[i].r, msg);
      TEST_ASSERT_EQUAL_UINT8_MESSAGE(c.expected[3 * i + 1], f[i].g, msg);
      TEST_ASSERT_EQUAL_UINT8_MESSAGE(c.expected[3 * i + 2], f[i].b, msg);
    }
  }
}

void test_effect_library() {
  TEST_ASSERT_EQUAL(16, EFFECT_COUNT);
  TEST_ASSERT_NOT_NULL(find_effect("fire"));
  TEST_ASSERT_NULL(find_effect("nope"));
  TEST_ASSERT_NULL(find_effect(nullptr));
  TEST_ASSERT_DOUBLE_WITHIN(1e-12, effect_rand(-3, -9), effect_rand(-3, -9));
}

int main(int, char**) {
  UNITY_BEGIN();
  RUN_TEST(test_kelvin);
  RUN_TEST(test_hex);
  RUN_TEST(test_moon_frame);
  RUN_TEST(test_progress_frame);
  RUN_TEST(test_breathing);
  RUN_TEST(test_schedule);
  RUN_TEST(test_power);
  RUN_TEST(test_moon_calc);
  RUN_TEST(test_scheduled_scene_fades);
  RUN_TEST(test_versions);
  RUN_TEST(test_ring_position);
  RUN_TEST(test_clock_matches_python);
  RUN_TEST(test_effect_library);
  RUN_TEST(test_effects_match_python);
  return UNITY_END();
}
