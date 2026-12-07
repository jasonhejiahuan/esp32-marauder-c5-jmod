#pragma once
#include <stdint.h>

// Values are further scaled by the existing RGB brightness setting (50/255).
struct PassiveIndicatorColor { uint8_t red,green,blue; };
inline PassiveIndicatorColor passiveIndicatorColor(bool active,uint8_t role,uint8_t expected,uint8_t ready,bool error) {
  if(error)return {32,0,0};
  if(ready<expected)return {32,12,0};
  if(!active)return {16,16,16};
  if(role==2)return {0,32,4};
  if(role==3)return {2,8,32};
  return {16,0,24}; // A confirmed mixed-band assignment.
}
