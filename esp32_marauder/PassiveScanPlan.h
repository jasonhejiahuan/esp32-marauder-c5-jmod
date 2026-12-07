#pragma once
#include <stdint.h>
#include <stddef.h>
#include "HostConnectionCodec.h"

// Receive-only plans. This is deliberately not a general CLI/operation dispatcher.
struct PassiveScanPlan {
  static constexpr unsigned MaxChannels = 64;
  uint32_t generation=0;
  uint8_t mode=0,count=0,channels[MaxChannels]={};
  uint16_t dwellMs=250;
  static bool receiveOnly(uint8_t m) {return m==1||m==2||m==3||m==4||m==10||m==11||m==12;}
  static bool knownChannel(uint8_t c) {
    return (c>=1&&c<=14)||(c>=36&&c<=64&&c%4==0)||
      (c>=100&&c<=144&&c%4==0)||(c>=149&&c<=177&&(c-149)%4==0);
  }
  bool decode(const uint8_t* data,size_t size) {
    host_connection::Reader r(data,size);
    generation=r.u32();mode=r.u8();dwellMs=r.u16();count=r.u8();
    if(!generation||!receiveOnly(mode)||dwellMs<50||dwellMs>5000||!count||count>MaxChannels)return false;
    for(unsigned i=0;i<count;i++) {
      channels[i]=r.u8();if(!knownChannel(channels[i]))return false;
      for(unsigned j=0;j<i;j++)if(channels[j]==channels[i])return false;
    }
    return r.end();
  }
  uint8_t role() const {
    bool low=false,high=false;
    for(unsigned i=0;i<count;i++){low|=channels[i]<=14;high|=channels[i]>14;}
    return low&&high?1:low?2:high?3:0;
  }
};
