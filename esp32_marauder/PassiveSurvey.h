#pragma once
#include "HostConnection.h"
#include "PassiveScanPlan.h"
namespace passive_survey {
#ifdef HOST_CONNECTION_ENABLED
bool active();
bool fresh(uint32_t owner,uint32_t generation);
int32_t start(const PassiveScanPlan& plan,uint32_t owner,int nativeMode);
void stop();
bool tick(uint32_t now);
uint32_t waitMs(uint32_t now);
void writeStatus(host_connection::Writer& writer);
const char* workMode();
const char* roleName();
void setMembers(uint8_t expected,uint8_t ready,uint32_t owner);
bool indicator(uint8_t& red,uint8_t& green,uint8_t& blue);
#else
inline bool active(){return false;}
inline bool tick(uint32_t){return false;}
inline const char* workMode(){return "native";}
inline const char* roleName(){return "standalone";}
inline bool indicator(uint8_t&,uint8_t&,uint8_t&){return false;}
#endif
}
