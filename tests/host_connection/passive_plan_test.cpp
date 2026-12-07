#include "../../esp32_marauder/PassiveScanPlan.h"
#include "../../esp32_marauder/PassiveIndicator.h"
#include <cassert>
#include <vector>
int main(){
  auto idle=passiveIndicatorColor(false,0,2,2,false);
  auto low=passiveIndicatorColor(true,2,2,2,false);
  auto high=passiveIndicatorColor(true,3,2,2,false);
  auto degraded=passiveIndicatorColor(true,1,2,1,false);
  auto error=passiveIndicatorColor(false,0,2,2,true);
  assert(idle.red==idle.green&&idle.green==idle.blue&&idle.red>0);
  assert(low.green>low.red&&low.green>low.blue);
  assert(high.blue>high.red&&high.blue>high.green);
  assert(degraded.red>degraded.green&&degraded.green>0&&degraded.blue==0);
  assert(error.red>0&&error.green==0&&error.blue==0);
  for(auto c:{idle,low,high,degraded,error})assert(c.red<=32&&c.green<=32&&c.blue<=32);
  using namespace host_connection;
  uint8_t data[100]={};Writer w(data,sizeof(data));w.u32(1);w.u8(11);w.u16(250);w.u8(3);w.u8(1);w.u8(36);w.u8(149);
  PassiveScanPlan plan;assert(plan.decode(data,w.n));assert(plan.role()==1);
  for(size_t n=0;n<w.n;n++)assert(!plan.decode(data,n));
  data[w.n]=0;assert(!plan.decode(data,w.n+1));
  for(unsigned m=0;m<256;m++){data[4]=m;assert(plan.decode(data,w.n)==(m==1||m==2||m==3||m==4||m==10||m==11||m==12));}
  data[4]=11;data[9]=1;assert(!plan.decode(data,w.n));data[9]=36;
  data[10]=68;assert(!plan.decode(data,w.n));data[10]=149;
  put16(data+5,0);assert(!plan.decode(data,w.n));put16(data+5,5001);assert(!plan.decode(data,w.n));
  put16(data+5,50);assert(plan.decode(data,w.n));put16(data+5,5000);assert(plan.decode(data,w.n));
  put16(data+5,250);put32(data,0);assert(!plan.decode(data,w.n));
  put32(data,0xffffffff);assert(plan.decode(data,w.n));
  data[7]=0;assert(!plan.decode(data,w.n));data[7]=65;assert(!plan.decode(data,w.n));
}
