#include "animator.h"

#include "power.h"

void Animator::begin(int count, int pin) {
  Guard g(mutex_);
  count_ = count;
  pin_ = pin;
  strip_ = new Adafruit_NeoPixel(count, pin, NEO_GRB + NEO_KHZ800);
  strip_->begin();
  strip_->clear();
  strip_->show();
  LOG("LED strip: %d LEDs on GPIO%d", count, pin);
}

void Animator::start() {
  // Core 1, above the Arduino loop: animation stays smooth while web requests are served.
  xTaskCreatePinnedToCore(task_entry, "animator", 6144, this, 2, &task_, 1);
}

void Animator::set_scene(ml::ScenePtr scene) {
  {
    Guard g(mutex_);
    scene_ = std::move(scene);
    scene_start_ = mono();
  }
  if (task_) xTaskNotifyGive(task_);
}

void Animator::set_brightness(double b) {
  Guard g(mutex_);
  brightness_ = b;
}

void Animator::set_power_limit(double amps) {
  Guard g(mutex_);
  power_limit_ = amps;
}

void Animator::set_strip(int count, int pin) {
  {
    Guard g(mutex_);
    if (count == count_ && pin == pin_) return;
    strip_->clear();
    strip_->show();
    if (pin != pin_) strip_->setPin(pin);
    if (count != count_) strip_->updateLength(count);
    strip_->begin();
    count_ = count;
    pin_ = pin;
    have_last_ = false;
    LOG("LED strip: %d LEDs on GPIO%d", count, pin);
  }
  if (task_) xTaskNotifyGive(task_);
}

bool Animator::limited() {
  Guard g(mutex_);
  return limited_;
}

ml::Frame Animator::last_raw_frame() {
  Guard g(mutex_);
  return last_raw_;
}

bool Animator::render_once() {
  Guard g(mutex_);
  if (!scene_) return false;
  ml::Frame frame = scene_->frame(count_, mono() - scene_start_);
  last_raw_ = frame;
  double factor = ml::limit_factor(frame, brightness_, power_limit_);
  limited_ = factor < brightness_;
  if (factor < 1.0) {
    for (ml::RGB& p : frame)
      p = {static_cast<uint8_t>(p.r * factor + 0.5), static_cast<uint8_t>(p.g * factor + 0.5),
           static_cast<uint8_t>(p.b * factor + 0.5)};
  }
  if (!have_last_ || frame != last_frame_) {  // static scenes cost almost nothing
    for (int i = 0; i < count_; i++) strip_->setPixelColor(i, frame[i].r, frame[i].g, frame[i].b);
    strip_->show();
    last_frame_ = frame;
    have_last_ = true;
  }
  return scene_->animated();
}

void Animator::task_entry(void* self) { static_cast<Animator*>(self)->run(); }

void Animator::run() {
  for (;;) {
    double started = mono();
    bool animated = render_once();
    double interval = animated ? 1.0 / FPS : IDLE_INTERVAL;
    double wait = interval - (mono() - started);
    ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(wait > 0 ? static_cast<uint32_t>(wait * 1000) : 0));
  }
}
