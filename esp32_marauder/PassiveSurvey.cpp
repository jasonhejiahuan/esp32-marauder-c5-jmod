#include "PassiveSurvey.h"
#ifdef HOST_CONNECTION_ENABLED
#include "WiFiScan.h"
#include "CombinedDiscovery.h"
#include "PassiveIndicator.h"
#include <esp_timer.h>
extern WiFiScan wifi_scan_obj;
namespace passive_survey {
namespace {
PassiveScanPlan plan;
bool running=false;
uint32_t ownerSession=0,nextDue=0,switches=0,bandSwitches=0,maxSwitchUs=0;
uint8_t cursor=0;
uint8_t expectedMembers=0,readyMembers=0;
uint32_t indicatorSession=0;
int expectedMode=0;
int32_t lastError=0;
int32_t tune(uint8_t channel,bool measure) {
  uint8_t before=0,actual=0;wifi_second_chan_t secondary;
  esp_wifi_get_channel(&before,&secondary);
  int64_t started=esp_timer_get_time();
  esp_err_t error=esp_wifi_set_channel(channel,WIFI_SECOND_CHAN_NONE);
  if(error==ESP_OK)error=esp_wifi_get_channel(&actual,&secondary);
  if(error==ESP_OK&&actual!=channel)error=ESP_FAIL;
  if(error==ESP_OK){
    wifi_scan_obj.set_channel=actual;
    if(measure&&before!=actual){++switches;if((before<=14)!=(actual<=14))++bandSwitches;}
  }
  if(measure)maxSwitchUs=std::max(maxSwitchUs,uint32_t(esp_timer_get_time()-started));
  return error;
}
}
bool active(){return running;}
void setMembers(uint8_t expected,uint8_t ready,uint32_t owner){expectedMembers=expected;readyMembers=ready;indicatorSession=owner;}
bool indicator(uint8_t& red,uint8_t& green,uint8_t& blue){
  if(expectedMembers<2||!host_connection::active()||indicatorSession!=host_connection::sessionId())return false;
  const auto color=passiveIndicatorColor(running,plan.role(),expectedMembers,readyMembers,lastError!=0);
  red=color.red;green=color.green;blue=color.blue;return true;
}
bool fresh(uint32_t owner,uint32_t generation){return owner!=ownerSession||generation>plan.generation;}
int32_t start(const PassiveScanPlan& candidate,uint32_t owner,int nativeMode){
  // Validate against the configured country and the driver, never change country.
  wifi_country_t country{};
  int32_t error=esp_wifi_get_country(&country);
  if(error!=ESP_OK){lastError=error;return error;}
  for(unsigned i=0;i<candidate.count;i++){
    uint8_t ch=candidate.channels[i];
    if(ch<=14&&(ch<country.schan||ch>=country.schan+country.nchan)){lastError=ESP_ERR_INVALID_ARG;return lastError;}
    if((error=tune(ch,false))!=ESP_OK){lastError=error;return error;}
  }
  if((error=tune(candidate.channels[0],false))!=ESP_OK){lastError=error;return error;}
  plan=candidate;ownerSession=owner;expectedMode=nativeMode;cursor=0;
  switches=bandSwitches=maxSwitchUs=0;lastError=0;
  nextDue=millis()+plan.dwellMs;running=true;return ESP_OK;
}
void stop(){
  bool owned=running;running=false;
  if(owned&&wifi_scan_obj.currentScanMode==expectedMode)wifi_scan_obj.StartScan(WIFI_SCAN_OFF,TFT_BLACK);
}
bool tick(uint32_t now){
  if(!running)return false;
  if(!host_connection::active()){stop();return true;}
  if(wifi_scan_obj.currentScanMode!=expectedMode){running=false;return false;}
  if(expectedMode==WIFI_SCAN_AP_STA_BEACON)combined::pump(now);
  if(plan.count>1&&int32_t(now-nextDue)>=0){
    cursor=(cursor+1)%plan.count;
    if((lastError=tune(plan.channels[cursor],true))!=ESP_OK){stop();return true;}
    // A delayed executor never bursts through overdue channels without dwelling.
    nextDue=millis()+plan.dwellMs;
  }
  return true;
}
uint32_t waitMs(uint32_t now){
  uint32_t wait=100;
  if(running&&plan.count>1)wait=int32_t(nextDue-now)<=0?0:std::min(wait,nextDue-now);
  if(running&&expectedMode==WIFI_SCAN_AP_STA_BEACON)wait=combined::waitMs(now,wait);
  return wait;
}
const char* workMode(){
  switch(wifi_scan_obj.currentScanMode){
    case WIFI_SCAN_OFF:return "idle";
    case WIFI_SCAN_RAW_CAPTURE:return "sniffraw";
    case WIFI_SCAN_AP:return "sniffbeacon";
    case WIFI_SCAN_PROBE:return "sniffprobe";
    case WIFI_SCAN_DEAUTH:return "sniffdeauth";
    case WIFI_SCAN_EAPOL:return "sniffpmkid";
    case WIFI_SCAN_SAE_COMMIT:return "sniffsae";
    case WIFI_SCAN_PWN:return "sniffpwn";
    case WIFI_SCAN_PINESCAN:return "sniffpinescan";
    case WIFI_SCAN_MULTISSID:return "sniffmultissid";
    case WIFI_SCAN_AP_STA:return "scanall";
    case WIFI_SCAN_ALL:return "scanap";
    case WIFI_SCAN_AP_STA_BEACON:return "scancombined";
    default:return "native";
  }
}
const char* roleName(){return !running?"standalone":plan.role()==2?"2.4GHz":plan.role()==3?"5GHz":"mixed";}
void writeStatus(host_connection::Writer& w){
  uint8_t channel=0;wifi_second_chan_t secondary;esp_wifi_get_channel(&channel,&secondary);
  w.u8(1);w.u32(plan.generation);w.u8(running);w.u8(plan.mode);w.u8(channel);w.u8(running?plan.role():0);
  w.u16(plan.dwellMs);w.u16(wifi_scan_obj.currentScanMode);
  w.u32(switches);w.u32(bandSwitches);w.u32(maxSwitchUs);w.u32(lastError);
  w.u8(running?plan.count:0);if(running)w.bytes(plan.channels,plan.count);
  w.str(workMode());
}
}
#endif
