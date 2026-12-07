#include "HostConnection.h"
#include "LedInterface.h"
#include "PassiveSurvey.h"
#ifdef HAS_T_DONGLE_LED
  #include "TDongleBus.h"
#endif


LedInterface::LedInterface() {

}

void LedInterface::RunSetup() {
  #ifdef HAS_STATUS_LED
    digitalWrite(LED_BUILTIN, HIGH);
    pinMode(LED_BUILTIN, OUTPUT);
  #endif
  //host_connection::console().println("Setting neopixel to black...");
  #ifdef HAS_NEOPIXEL_LED
    #ifdef MARAUDER_M5_NANO_C6
      pinMode(19, OUTPUT);
      delay(100);
      digitalWrite(19, HIGH);
    #endif
    strip.setBrightness(0);
    strip.begin();
    strip.setPixelColor(0, strip.Color(0, 0, 0));
    strip.show();
    //delay(100);
    strip.setBrightness(50);
    strip.setPixelColor(0, strip.Color(0, 0, 0));
    strip.show();
  #endif

  #ifdef HAS_T_DONGLE_LED
    pinMode(T_DONGLE_LED_DATA_PIN, OUTPUT);
    pinMode(T_DONGLE_LED_CLOCK_PIN, OUTPUT);
    this->writeApa102Color(0, 0, 0);
  #endif

  this->initTime = millis();
}

void LedInterface::main(uint32_t currentTime) {
#if defined(MARAUDER_WAVESHARE_C5_RGB)
  uint8_t red=0,green=0,blue=0;
  if(passive_survey::indicator(red,green,blue)){
    this->setColor(red,green,blue);return;
  }
#endif
  if(hostConnectionFlash.active){
    if(hostConnectionFlash.finished(currentTime,current_mode==MODE_OFF,settings_obj.loadSetting<bool>("EnableLED")))cancelHostConnectionFeedback();
    else return;
  }
#if defined(MARAUDER_XIAO_C5) || defined(MARAUDER_WAVESHARE_C5_RGB)
  // The negotiated-session flash is handled first, then standalone RGB idle is off.
  if (current_mode == MODE_OFF) {
    cancelHostConnectionFeedback();
    const bool enabled = settings_obj.loadSetting<bool>("EnableLED");
#if defined(MARAUDER_XIAO_C5)
    const bool lit = enabled && (host_connection::active() || (currentTime % 2000U < 1000U));
    digitalWrite(LED_BUILTIN, lit ? LOW : HIGH);
#else
    this->setColor(0, 0, 0);
#endif
    return;
  }
#endif
  uint8_t mode_to_render = settings_obj.loadSetting<bool>("EnableLED")
                             ? this->current_mode : MODE_OFF;

  #ifdef HAS_T_DONGLE_LED
    // Only clock a frame when the state changes.  Continuously sending idle
    // frames can make some APA102-compatible parts fall back to white.
    if (mode_to_render == this->last_t_dongle_mode) return;
    this->last_t_dongle_mode = mode_to_render;
  #endif

  if (mode_to_render == MODE_OFF) {
    this->ledOff();
    return;
  }

  else if (mode_to_render == MODE_RAINBOW) {
    this->rainbow();
  }
  else if (mode_to_render == MODE_ATTACK) {
    this->attackLed();
  }
  else if (mode_to_render == MODE_SNIFF) {
    this->sniffLed();
  }
  else if (mode_to_render == MODE_CUSTOM) {
    return;
  }
  else {
    this->ledOff();
  }
};

void LedInterface::setMode(uint8_t new_mode) {
  cancelHostConnectionFeedback();
  if(current_mode!=new_mode)lastRgbColor=0xffffffff;
  this->current_mode = new_mode;
}

void LedInterface::hostConnectionFeedback() {
#if defined(MARAUDER_WAVESHARE_C5_RGB) && defined(HAS_NEOPIXEL_LED)
  if(!hostConnectionFlash.start(millis(),current_mode==MODE_OFF&&strip.getPixelColor(0)==0,settings_obj.loadSetting<bool>("EnableLED")))return;
  hostConnectionBrightness=strip.getBrightness();
  lastRgbColor=0xffffffff;
  strip.setBrightness(128);strip.setPixelColor(0,strip.Color(255,255,255));strip.show();
#elif defined(HAS_STATUS_LED)
  if(hostConnectionFlash.start(millis(),current_mode==MODE_OFF && digitalRead(LED_BUILTIN)==HIGH,settings_obj.loadSetting<bool>("EnableLED")))digitalWrite(LED_BUILTIN,LOW);
#endif
}

void LedInterface::cancelHostConnectionFeedback() {
#if defined(MARAUDER_WAVESHARE_C5_RGB) && defined(HAS_NEOPIXEL_LED)
  if(!hostConnectionFlash.active)return;
  hostConnectionFlash.active=false;
  lastRgbColor=0xffffffff;
  strip.setPixelColor(0,0);strip.setBrightness(hostConnectionBrightness);strip.show();
#elif defined(HAS_STATUS_LED)
  if(!hostConnectionFlash.active)return;
  hostConnectionFlash.active=false;
  digitalWrite(LED_BUILTIN,HIGH);
#endif
}

uint8_t LedInterface::getMode() {
  return this->current_mode;
}

#ifdef HAS_T_DONGLE_LED
void LedInterface::refresh() {
  // GPIO2 is shared with the display MOSI line. Re-send the intended LED
  // frame after display traffic, even when the Marauder mode did not change.
  this->last_t_dongle_mode = 0xFF;
  this->main(millis());
}
#endif

void LedInterface::setColor(int r, int g, int b) {
  cancelHostConnectionFeedback();
#if defined(MARAUDER_WAVESHARE_C5_RGB)
  uint8_t red=0,green=0,blue=0;
  if(passive_survey::indicator(red,green,blue)){
    const bool enabled=settings_obj.loadSetting<bool>("EnableLED");
    r=enabled?red:0;g=enabled?green:0;b=enabled?blue:0;
  }
  const uint32_t color=(uint32_t(r)<<16)|(uint32_t(g)<<8)|uint32_t(b);
  if(lastRgbColor==color&&lastRgbBrightness==strip.getBrightness())return;
  lastRgbColor=color;lastRgbBrightness=strip.getBrightness();
#endif
  #ifdef HAS_STATUS_LED
    digitalWrite(LED_BUILTIN, (r || g || b) ? LOW : HIGH);
  #endif
  #ifdef HAS_NEOPIXEL_LED
    #ifdef MARAUDER_POOM
      for (uint8_t pixel = 0; pixel < Pixels; ++pixel) {
        strip.setPixelColor(pixel, strip.Color(r, g, b));
      }
    #else
      strip.setPixelColor(0, strip.Color(r, g, b));
    #endif
    strip.show();
  #endif
  #ifdef HAS_T_DONGLE_LED
    this->writeApa102Color(static_cast<uint8_t>(r), static_cast<uint8_t>(g),
                          static_cast<uint8_t>(b));
  #endif
}

#ifdef HAS_T_DONGLE_LED
void LedInterface::writeApa102Color(uint8_t red, uint8_t green, uint8_t blue) {
  const uint8_t brightness = (red || green || blue) ? 10 : 0;

  deselectTDongleSharedSpi(T_DONGLE_TFT_CS_PIN, SD_CS);

  this->t_dongle_led.startFrame();
  this->t_dongle_led.sendColor(red, green, blue, brightness);
  this->t_dongle_led.endFrame(1);
}
#endif

void LedInterface::sniffLed() {
  this->setColor(0, 0, 255);
}

void LedInterface::attackLed() {
  this->setColor(255, 0, 0);
}

void LedInterface::ledOff() {
  this->setColor(0, 0, 0);
}

void LedInterface::rainbow() {
  #ifdef HAS_NEOPIXEL_LED
    #ifdef MARAUDER_POOM
      for (uint8_t pixel = 0; pixel < Pixels; ++pixel) {
        strip.setPixelColor(pixel, this->Wheel((pixel * 256 / Pixels + this->wheel_pos) % 256));
      }
    #else
      strip.setPixelColor(0, this->Wheel((0 * 256 / 100 + this->wheel_pos) % 256));
    #endif
    strip.show();

    this->current_fade_itter++;

    this->wheel_pos = this->wheel_pos - this->wheel_speed;
    if (this->wheel_pos < 0)
      this->wheel_pos = 255;
  #endif
}

uint32_t LedInterface::Wheel(byte WheelPos) {
  #ifdef HAS_NEOPIXEL_LED
    WheelPos = 255 - WheelPos;
    if(WheelPos < 85) {
      return strip.Color(255 - WheelPos * 3, 0, WheelPos * 3);
    }
    if(WheelPos < 170) {
      WheelPos -= 85;
      return strip.Color(0, WheelPos * 3, 255 - WheelPos * 3);
    }
    WheelPos -= 170;
    return strip.Color(WheelPos * 3, 255 - WheelPos * 3, 0);
  #endif
  return 0;
}
