// Small shared helpers: logging, a recursive mutex, monotonic time.
#pragma once

#include <Arduino.h>
#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>

#define LOG(fmt, ...) Serial.printf("[%8.1f] " fmt "\n", millis() / 1000.0, ##__VA_ARGS__)

// Seconds since boot; 64-bit, so it never wraps (millis() wraps after 49 days).
inline double mono() { return esp_timer_get_time() / 1e6; }

class RMutex {
 public:
  RMutex() : h_(xSemaphoreCreateRecursiveMutex()) {}
  void lock() { xSemaphoreTakeRecursive(h_, portMAX_DELAY); }
  void unlock() { xSemaphoreGiveRecursive(h_); }

 private:
  SemaphoreHandle_t h_;
};

class Guard {
 public:
  explicit Guard(RMutex& m) : m_(m) { m_.lock(); }
  ~Guard() { m_.unlock(); }
  Guard(const Guard&) = delete;
  Guard& operator=(const Guard&) = delete;

 private:
  RMutex& m_;
};

// Write a file atomically (temp file + rename), so a power cut never leaves half a file.
bool write_file_atomic(const char* path, const String& content);
bool read_file(const char* path, String& out);
