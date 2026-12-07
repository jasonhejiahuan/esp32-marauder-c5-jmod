/* Passive USB array view; all state comes from the shared host snapshot. */
(()=>{
 'use strict';
 const $=id=>document.getElementById(id),esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const phase={detected:'已发现',connecting:'核对设备',disconnecting:'正在断开',disconnected:'已手动断开',stabilizing:'等待连接稳定',configuring:'正在重新配置',stopping:'正在停止',active:'工作中',ready:'就绪',offline:'已拔出',error:'需要处理'};
 const role={standalone:'独立设备',mixed:'2.4 / 5 GHz 分时', '2.4GHz':'2.4 GHz 接收','5GHz':'5 GHz 接收'};
 let current=null,dirty=false,selectionDirty=false,selected=new Set(),busy=false,token=null,hostOnline=true;
 function fields(){
  const text=$('array-channels').value.trim();
  if(!/^\d+(?:\s*[,，]\s*\d+)*$/.test(text))throw Error('请用逗号分隔信道，例如 1,6,11,36,149');
  const distribution=$('array-distribution').value,manual_assignments={};
  if(distribution==='manual'){for(const line of $('array-manual').value.split('\n').filter(x=>x.trim())){const [id,channels,...rest]=line.trim().split('=');if(!channels||rest.length||manual_assignments[id.toLowerCase()]||!/^\d+(?:\s*[,，]\s*\d+)*$/.test(channels))throw Error('手动分工须每行填写唯一的 设备ID=信道列表');manual_assignments[id.toLowerCase()]=channels.split(/[,，]/).map(Number);}}
  return {distribution,manual_assignments,members:[...selected],mode:$('array-mode').value,channels:text.split(/[,，]/).map(Number),dwell_ms:Number($('array-dwell').value)};
 }
 async function send(operation){
  if(busy)return;busy=true;$('array-action-result').textContent='正在提交…';
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),6000);
  try{
   const options=['enable','start','configure'].includes(operation)?fields():{};
   if(!token)token=(await (await fetch('/api/session',{signal:controller.signal})).json()).token;
   const response=await fetch('/api/array',{method:'POST',signal:controller.signal,headers:{'Content-Type':'application/json','X-Desk-Token':token},body:JSON.stringify({operation,...options})});
   const result=await response.json();if(!response.ok)throw Error(result.error||'操作失败');
   dirty=selectionDirty=false;$('array-action-result').textContent='请求已接受；请查看各板的实际生效状态。';
   if(result.array)render(result.array);
  }catch(error){$('array-action-result').textContent=error.name==='AbortError'?'请求超时，结果尚未确认。请查看当前状态后再操作。':error.message;}
  finally{clearTimeout(timer);busy=false;}
 }
 function render(state,online=hostOnline){
  if(!state)return;current=state;hostOnline=online;
  if(!selectionDirty)selected=new Set(state.devices.filter(d=>d.selected||(!state.enabled&&d.present)).map(d=>d.device_id));
  if(!dirty){$('array-mode').value=state.mode;$('array-channels').value=state.channels.join(',');$('array-dwell').value=state.dwell_ms;$('array-distribution').value=state.distribution||'auto';$('array-manual').value=Object.entries(state.manual_assignments||{}).map(([id,c])=>id+'='+c.join(',')).join('\n');}
  $('array-manual-field').hidden=$('array-distribution').value!=='manual';
  const readyCount=state.devices.filter(d=>d.selected&&d.ready).length;
  const topology={idle:state.enabled?(readyCount===2?'双板就绪':readyCount?readyCount+' 板就绪':'等待设备'):'未运行',single:'单板工作',dual:'双板协同',array:state.active_devices+' 板协同'}[state.topology];
  $('array-topology').textContent=hostOnline?topology:'状态待更新';$('array-topology').dataset.phase=state.phase;
  $('array-summary').textContent=state.enabled?(state.wanted?(state.distribution==='manual'?'手动首选分工 · ':'自动分工 · ')+'计划 '+state.generation+' · '+state.mode+' · '+state.dwell_ms+' ms / 信道':'成员已接管 · 等待开始采集'):'独立连接 · 协同未启用';
  const container=$('array-devices'),known=new Map([...container.children].map(e=>[e.dataset.id,e]));
  if(state.devices.length&&!container.children.length)container.replaceChildren();
  for(const device of state.devices){
   let card=known.get(device.device_id);
   if(!card){card=document.createElement('article');card.className='array-device';card.dataset.id=device.device_id;card.innerHTML='<label class="array-member"><input type="checkbox"><strong></strong></label><span class="array-device-phase"></span><div class="device-card-actions"><button class="device-connection"></button><button class="device-console">控制台</button></div><div class="array-device-body"></div>';card.querySelector('input').addEventListener('change',e=>{selectionDirty=true;e.target.checked?selected.add(device.device_id):selected.delete(device.device_id);render(current);});card.querySelector('.device-connection').addEventListener('click',e=>act('connections',{operation:e.currentTarget.dataset.operation,device_id:device.device_id}));card.querySelector('.device-console').addEventListener('click',()=>{window.MarauderConsole?.select(device.device_id);openConsole(true);});container.append(card);}
   known.delete(device.device_id);card.dataset.phase=hostOnline?device.phase:'offline';card.querySelector('input').checked=selected.has(device.device_id);
   card.querySelector('strong').textContent=(device.profile?.startsWith('xiao')?'XIAO C5':'ESP32-C5')+' · '+device.device_id.slice(-5);
   card.querySelector('.array-device-phase').textContent=hostOnline?(phase[device.phase]||device.phase):'状态待更新';
   const connectionButton=card.querySelector('.device-connection');connectionButton.textContent=device.ready?'断开连接':'连接设备';connectionButton.dataset.operation=device.ready?'disconnect':'connect';connectionButton.disabled=!hostOnline||!device.present||['connecting','disconnecting'].includes(device.phase);
   const actual=device.actual,confirmed=device.confirmed&&hostOnline,ready=device.ready&&hostOnline;
   card.querySelector('.array-device-body').innerHTML=`<p class="array-role">${esc(actual&&ready?(state.enabled&&device.selected&&actual.work_mode==='idle'?'协同成员 · 空闲':role[actual.role]||actual.role):device.manual_disconnected?'已手动断开':device.present?'等待确认角色':'离线')}</p><dl><dt>实际模式</dt><dd>${esc(ready?(actual?.work_mode==='native'?'原生模式 #'+actual.native_mode:actual?.work_mode||'等待设备响应'):'未知')}</dd><dt>当前信道</dt><dd>${ready&&actual?.active?esc(actual.channel):'—'}</dd><dt>已确认分工</dt><dd>${confirmed?esc(actual.channels.join(', ')):'—'}</dd><dt>待应用信道</dt><dd>${esc(device.target_channels.join(', ')||'—')}</dd><dt>信道切换</dt><dd>${ready&&actual?esc(actual.channel_switches):'—'}</dd><dt>跨频次数</dt><dd>${ready&&actual?esc(actual.band_switches):'—'}</dd><dt>观察记录</dt><dd>${device.observations.aps} AP · ${device.observations.stations} STA</dd></dl><small>${esc(device.port)} · ${esc(device.version||'固件待核对')}</small>${device.pending?`<p class="array-progress">${esc(device.progress||phase[device.phase]||'处理中')} · ${(device.elapsed_ms/1000).toFixed(1)} 秒</p>`:''}${device.error?`<div class="array-error"><strong>${esc(device.error.stage)}</strong> · ${esc(device.error.message)}<p>${esc(device.error.hint)}</p>${device.retry_in?`<p>${device.retry_in} 秒后重新核对</p>`:''}</div>`:''}`;
  }
  known.forEach(e=>e.remove());
  if(!state.devices.length)container.textContent='尚未发现 ESP32 原生 USB 设备。接入后会自动显示。';
  const banner=$('array-transition'),errors=state.devices.filter(d=>d.selected&&d.error);
  banner.hidden=!state.enabled||(!['reconfiguring','degraded'].includes(state.phase)&&!errors.length);
  banner.dataset.phase=state.phase;
  banner.textContent=state.phase==='reconfiguring'?'设备配置正在改变，请等待各板确认。已生效的成员继续工作；超时会显示具体错误。':state.missing_channels.length?'覆盖暂不完整 · 尚未确认的信道：'+state.missing_channels.join(', ')+'。正在检查设备并重新分配。':errors.length?'部分设备需要处理，请在设备协同页查看错误和恢复进度。':'';
  if(!hostOnline&&state.enabled){banner.hidden=false;banner.textContent='本机服务连接中断，设备实际状态尚未确认。恢复连接后会重新核对。';}
  $('array-stop').disabled=!state.wanted&&!state.devices.some(d=>d.actual?.active);
  $('array-disable').disabled=!state.enabled;$('array-start').disabled=!selected.size;
  $('array-enable').disabled=!selected.size;
  $('array-events').innerHTML=state.events.slice(-6).reverse().map(e=>`<li data-level="${esc(e.level)}">${esc(new Date(e.at*1000).toLocaleTimeString())} · ${esc(e.message)}</li>`).join('');
  $('array-assumptions').innerHTML=state.assumptions.map(a=>`<li>${esc(a)}</li>`).join('');
  $('array-captures').innerHTML=state.devices.flatMap(d=>d.captures.map(c=>`<p>${esc(d.device_id.slice(-5))} · ${esc(c.id)} · ${c.active?'采集中':c.error?'已结束，含缺口':'已完成'} ${!c.active?`<a href="${esc(c.download_url)}" download="${esc(d.device_id.replaceAll(':',''))}-${esc(c.id)}.pcap">下载 PCAP</a>`:''}${c.error?` · ${esc(c.error)}`:''}</p>`)).join('')||'<p>开始接收后，每块板独立记录 PCAP。</p>';
  if(state.enabled){for(const id of ['confirm-selection','ble-confirm-selection'])if($(id))$(id).disabled=true;}
 }
 function headerMode(data){
  const state=data?.state?.array;if(!state)return 'legacy';
  if(state.enabled)return 'configure';
  const present=state.devices.filter(d=>d.present),ready=present.filter(d=>d.ready);
  if(ready.filter(d=>d.cooperation_eligible).length>=2)return 'enable';
  if(present.some(d=>!d.ready))return present.length>1?'connect-all':'connect-one';
  return ready.length?'configure':'legacy';
 }
 function renderHeader(data,online,busy){
  const state=data?.state?.array;if(!state)return;
  const mode=headerMode(data),ready=state.devices.filter(d=>d.ready),pending=state.devices.some(d=>['connecting','disconnecting'].includes(d.phase));
  $('connect').textContent=({configure:'配置协同',enable:'启用协同','connect-all':'连接所有设备','connect-one':'连接设备',legacy:'连接设备'})[mode];
  $('connect').disabled=!online||busy||pending;
  $('array-disable').hidden=!state.enabled;$('array-disable').disabled=!online||busy;
  $('disconnect-devices').hidden=state.enabled||!ready.length;$('disconnect-devices').disabled=!online||busy||pending;
  $('disconnect-devices').textContent=ready.length>1?'断开全部':'断开连接';
  if(!state.enabled){$('connection').textContent=!online?'状态待更新':ready.length?`${ready.length} 块设备独立连接`:'未连接';$('connection').classList.toggle('on',online&&ready.length>0);$('side-status').textContent=ready.length?`${ready.length} 块 ESP32-C5 已连接`:'设备未连接';$('side-dot').classList.toggle('on',online&&ready.length>0);}
 }
 async function headerAction(data){
  const mode=headerMode(data);
  if(mode==='configure'){changeView('cooperation');return;}
  if(mode==='enable'){
   const state=data.state.array,eligible=state.devices.filter(d=>d.cooperation_eligible),configured=eligible.filter(d=>d.selected);
   await act('array',{operation:'enable',members:(configured.length>=2?configured:eligible).map(d=>d.device_id)});return;
  }
  if(mode.startsWith('connect-')){await act('connections',{operation:'connect'});return;}
  await act('connect',{port:$('port').value});
 }
 for(const id of ['array-mode','array-channels','array-dwell','array-distribution','array-manual'])$(id).addEventListener('input',()=>{dirty=true;$('array-manual-field').hidden=$('array-distribution').value!=='manual';if(id==='array-mode')$('array-dwell').value=$('array-mode').value==='sniffraw'?100:250;});
 for(const [id,operation] of [['array-enable','configure'],['array-start','start'],['array-stop','stop'],['array-disable','disable'],['array-retry','retry']])$(id).addEventListener('click',()=>send(operation));
 window.MarauderArray={render,renderHeader,headerAction};
})();
