/* Per-device overview. Serial polling remains owned by the shared backend. */
(()=>{
 'use strict';
 const root=document.getElementById('device-overviews'),template=document.getElementById('device-overview-template');
 const roles={standalone:'独立设备',mixed:'2.4 / 5 GHz 分时','2.4GHz':'2.4 GHz 接收','5GHz':'5 GHz 接收',unknown:'等待确认'};
 const phases={detected:'已发现 · 未连接',connecting:'核对设备',disconnecting:'正在断开',disconnected:'已手动断开',stabilizing:'等待连接稳定',configuring:'正在配置',stopping:'正在停止',offline:'已拔出',error:'需要处理'};
 function render(data,hostOnline){
  const primary=data?.state||{},array=primary.array||{},primaryId=primary.host_connection?.device_id;
  const devices=(array.devices||[]).filter(d=>d.selected||d.present).map(d=>({...d}));
  if(primaryId&&!devices.some(d=>d.device_id===primaryId))devices.unshift({device_id:primaryId,port:primary.port,present:primary.connected});
  if(!devices.length)devices.push({device_id:'unconnected',present:false});
  const existing=new Map([...root.children].map(e=>[e.dataset.id,e]));
  const connected=devices.filter(d=>d.device_id===primaryId?primary.verified:d.performance?.state?.verified).length;
  document.getElementById('overview-summary').textContent=hostOnline?(connected?`${connected} 块设备已连接`:'等待设备连接'):'本机服务状态待更新';
  for(const device of devices){
   const id=device.device_id,performance=id===primaryId?data:device.performance||{},st=performance.state||{};
   const managed=array.enabled&&device.selected,ready=hostOnline&&st.verified&&(!managed||device.ready);
   const actual=managed?device.actual:null,mode=ready?(actual?.work_mode||st.work_mode||'unknown'):'unknown';
   const role=ready?(actual?.role||st.work_role||'unknown'):'unknown';
   const m=performance.metrics;
   let card=existing.get(id);
   if(!card){card=template.content.firstElementChild.cloneNode(true);card.dataset.id=id;card.querySelector('[data-field="device-connect"]').addEventListener('click',e=>act('connections',{operation:e.currentTarget.dataset.operation,device_id:id}));card.querySelector('[data-field="device-console"]').addEventListener('click',()=>{window.MarauderConsole?.select(id);openConsole(true);});root.append(card);}
   existing.delete(id);card.classList.toggle('device-stale',!ready);
   const $=key=>card.querySelector(`[data-field="${key}"]`);
   $('device-connect').textContent=ready?'断开连接':'连接设备';$('device-connect').dataset.operation=ready?'disconnect':'connect';$('device-connect').disabled=!hostOnline||!device.present||['connecting','disconnecting'].includes(device.phase);$('device-console').disabled=id==='unconnected';
   $('identity').textContent=id==='unconnected'?'ESP32-C5 · 未连接':`ESP32-C5 · ${id}`;
   $('connection').textContent=!hostOnline?'状态待更新':ready?(mode==='idle'?'已连接 · 空闲':'已连接 · 工作中'):phases[device.phase]||(device.present?'已发现 · 未接管':'未连接');
   $('work-mode').textContent=mode==='idle'?'空闲':mode==='unknown'?'等待设备确认':mode;
   $('work-role').textContent=managed&&ready&&mode==='idle'?'协同成员 · 空闲':roles[role]||role;
   $('channels').textContent=actual?.active&&ready?`当前 CH ${actual.channel} · 接收信道 ${actual.channels.join(', ')} · 跨频 ${actual.band_switches} 次`:(device.port||st.port||'接入原生 USB 后，在设备协同页选择成员');
   let color='',light='';const members=device.indicator_members;
   if(ready&&device.indicator_supported&&members?.[0]>=2&&!st.build_profile?.startsWith('xiao')){
    if(actual?.driver_error){color='red';light='红 · 驱动错误';}
    else if(members[1]<members[0]){color='amber';light='琥珀 · 成员缺失，临时接管';}
    else if(!actual?.active){color='white';light='低亮白 · 空闲，USB 仍连接';}
    else if(role==='2.4GHz'){color='green';light='绿 · 2.4 GHz 接收';}
    else if(role==='5GHz'){color='blue';light='蓝 · 5 GHz 接收';}
    else{color='purple';light='紫 · 混合频段接收';}
   }
   $('indicator').hidden=!light;$('indicator').dataset.color=color;$('indicator').textContent='灯效：'+light;
   $('error').hidden=!device.error;$('error').textContent=device.error?`${device.error.message} · ${device.error.hint}`:'';
   const enabled=primary.telemetry_enabled!==false;
   $('device-performance').hidden=!enabled;
   $('sampling').textContent=!enabled?'性能采样已关闭；工作状态仍会更新。':!m?'等待该设备的性能采样。':!ready?'设备未确认在线；以下保留最后一次采样。':st.telemetry_interval===0?'性能采样已暂停，显示最后采样。':'';
   $('device-source').textContent=(st.build_profile?.startsWith('xiao')?'SEEED STUDIO XIAO':'WAVESHARE')+' · '+(device.port||st.port||'未连接');
   $('device-board-name').textContent=st.build_profile?.startsWith('xiao')?'XIAO ESP32-C5':'ESP32-C5 Wi-Fi 6 Kit';
   const stale=m&&Date.now()/1000-m.received_at>Math.max(20,(st.telemetry_interval||2)*3);
   $('device-health').textContent=!ready?'未确认在线':stale?'采样已过期':'在线';
   if(!m||!enabled)continue;
   const stamp=[m.received_at,mode,role,st.firmware,st.port].join('/');
   if(card.dataset.metricStamp===stamp)continue;card.dataset.metricStamp=stamp;
   $('chip-temperature').innerHTML=m.temperature_c==null?'—':`${m.temperature_c.toFixed(1)} <em>°C</em>`;
   $('chip-frequency').innerHTML=`${m.cpu_mhz} <em>MHz</em>`;
   $('heap-percent').innerHTML=`${percent(m.heap_total-m.heap_free,m.heap_total).toFixed(1)} <em>%</em>`;
   $('psram-percent').innerHTML=`${percent(m.psram_total-m.psram_free,m.psram_total).toFixed(1)} <em>%</em>`;
   const series=(performance.metric_history||[]).filter(x=>Number.isFinite(x[1]));
   if(series.length){
    const lo=Math.min(...series.map(x=>x[1]))-1,hi=Math.max(...series.map(x=>x[1]))+1,start=series[0][0],span=Math.max(1,series.at(-1)[0]-start);
    const path=series.map(([t,v],i)=>`${i?'L':'M'} ${(t-start)/span*400} ${86-(v-lo)/(hi-lo)*80}`).join(' ');
    $('temperature-chart').innerHTML=`<svg viewBox="0 0 400 90" preserveAspectRatio="none" role="img" aria-label="该设备的芯片温度曲线"><path d="${path}"/></svg>`;
    $('temperature-range').textContent=`${lo.toFixed(1)}–${hi.toFixed(1)} °C`;
   }
   $('metrics-time').textContent='采样 '+clock(m.received_at);const secs=Math.floor(m.uptime_ms/1000);
   $('uptime').textContent=`运行 ${Math.floor(secs/3600)}:${String(Math.floor(secs/60)%60).padStart(2,'0')}:${String(secs%60).padStart(2,'0')}`;
   $('physical-flash').textContent=bytes(m.flash_physical);
   $('storage-meters').innerHTML=meter('内部文件',m.storage_used,m.storage_total)+meter('设置 · SPIFFS',m.settings_used,m.settings_total)+meter('应用分区',m.app_size,m.app_slot);
   $('memory-meters').innerHTML=meter('内部堆',m.heap_total-m.heap_free,m.heap_total)+meter('PSRAM',m.psram_total-m.psram_free,m.psram_total);
   $('memory-detail').innerHTML=detailRows([['最低空闲堆',bytes(m.heap_min)],['最大连续空闲块',bytes(m.heap_largest)]]);
   $('hardware-detail').innerHTML=detailRows([['固件',st.firmware_version||st.firmware],['芯片修订',`${Math.floor(m.revision/100)}.${m.revision%100}`],['CPU',`${m.cores} 核 · RISC-V`],['复位原因',({1:'上电',3:'软件复位',4:'异常',5:'中断看门狗',6:'任务看门狗',7:'看门狗',9:'欠压',11:'USB 复位'})[m.reset_reason]||m.reset_reason],['USB',device.port||st.port],['地址窗口',bytes(m.flash_window)]]);
   $('radio-capabilities').innerHTML=(m.radios||[]).map(x=>`<span>${esc(({'wifi6-dual-band':'Wi-Fi 6 · 双频',ble:'BLE','802.15.4':'802.15.4'})[x]||x)}</span>`).join('');
  }
  existing.forEach(e=>e.remove());
 }
 window.MarauderDevices={render};
})();
