/* Device-scoped console views; fetches cached logs only, never polls serial ports. */
(()=>{
 'use strict';
 let target='array',snapshot=null,requestPending=false,lastEnabled=null,sending=false,chosen=false;
 const caches=new Map(),drafts=new Map();
 const arrayHelp=['array status|stop|disable|retry|help',...['scanap','scanall','scancombined','sniffbeacon','sniffprobe','sniffdeauth','sniffraw'].map(n=>n+' --array auto|manual [--members <ID,ID>] [--channels <channels>] [--assign <ID=channels>] [--dwell-ms <ms>] [--duration <seconds>]')];
 function cache(id){if(!caches.has(id))caches.set(id,{logs:[],seq:0,instance:null,loaded:false,command_help:[]});return caches.get(id);}
 function select(id){
  chosen=true;
  if(id!==target){drafts.set(target,$('command').value);target=id;$('command').value=drafts.get(id)||'';completion.hide();}
  if(snapshot)render(snapshot,true);
 }
 function draw(){
  const text=cache(target).logs.map(l=>`${clock(l.t)} ${l.kind==='tx'?'›':l.kind==='error'?'!':' '} ${l.text}`).join('\n');
  if($('terminal').textContent!==text){$('terminal').textContent=text;if($('autoscroll').checked)$('terminal').scrollTop=$('terminal').scrollHeight;}
 }
 async function refresh(force=false){
  if(requestPending||!consoleOpen||!serverUp||document.hidden)return;
  const id=target,c=cache(id),array=snapshot?.state.array,device=array?.devices.find(d=>d.device_id===id);
  const revision=id==='array'?array?.console_seq:device?.console_seq;
  if(!force&&c.loaded&&revision===c.seq&&(target==='array'||device?.console_cleared===(c.cleared||0)))return;
  requestPending=true;
  try{
   const next=await api('device-console?device_id='+encodeURIComponent(id)+'&since='+(c.loaded?c.seq:0));
   if(c.instance&&c.instance!==next.instance){c.instance=next.instance;c.loaded=false;c.seq=0;c.logs=[];return;}
   c.instance=next.instance;c.logs=c.logs.filter(x=>x.id>(next.log_cleared||0));
   for(const row of next.logs)if(row.id>c.seq)c.logs.push(row);
   c.logs=c.logs.slice(-1000);c.seq=next.seq;c.cleared=next.log_cleared||0;c.loaded=true;c.command_help=next.command_help;
   if(target===id)draw();
  }catch(error){if(target===id)$('console-device-status').textContent=error.message;}
  finally{requestPending=false;}
 }
 function render(data,force=false){
  snapshot=data;const array=data?.state.array;if(!array)return;
  if(lastEnabled!==array.enabled&&!(lastEnabled===null&&chosen)){
   if(array.enabled)selectWithoutRender('array');
   else if(target==='array'){const first=array.devices.find(d=>d.ready);if(first)selectWithoutRender(first.device_id);}
   lastEnabled=array.enabled;
  }
  lastEnabled=array.enabled;
  const tabs=[{id:'array',label:'协同'},...array.devices.map(d=>({id:d.device_id,label:(d.port?.split('/').at(-1)?.replace(/^(?:cu\.|tty\.)?usbmodem/,'USB ')||'C5')+' · '+d.device_id.slice(-5),ready:d.ready}))];
  const root=$('console-tabs'),existing=new Map([...root.children].map(e=>[e.dataset.id,e]));
  for(const item of tabs){
   let button=existing.get(item.id);
   if(!button){button=document.createElement('button');button.type='button';button.dataset.id=item.id;button.setAttribute('role','tab');button.addEventListener('click',()=>select(item.id));root.append(button);}
   existing.delete(item.id);button.textContent=item.label;button.setAttribute('aria-selected',String(item.id===target));button.setAttribute('aria-controls','terminal');button.classList.toggle('console-device-offline',item.id!=='array'&&!item.ready);
  }
  existing.forEach(e=>e.remove());
  const device=array.devices.find(d=>d.device_id===target);
  $('command').placeholder=target==='array'?'协同命令':device?'发送到 '+device.device_id:'设备命令';
  $('console-device-status').textContent=target==='array'?(array.enabled?'协同控制 · '+array.phase:'协同未启用'):device?(device.ready?device.device_id+' · '+(device.actual?.work_mode||'状态待确认')+(array.enabled&&device.selected?' · 协同管理中':' · 独立控制'):device.device_id+(device.manual_disconnected?' · 已手动断开':' · 未连接')):'设备不存在';
  $('send').disabled=!serverUp||sending||busy||(target!=='array'&&(!device?.ready||device.pending));
  draw();refresh(force);
 }
 function selectWithoutRender(id){drafts.set(target,$('command').value);target=id;$('command').value=drafts.get(id)||'';}
 async function send(command){
  const id=target;sending=true;render(snapshot);notice('');
  try{
   await api('console',id==='array'?{command,scope:'array'}:{command,device_id:id});
   // A reply must not erase text typed (or restored in another tab) while it was in flight.
   if(id===target){
    if($('command').value.trim()===command)$('command').value='';
    drafts.set(id,$('command').value);
   }else if((drafts.get(id)||'').trim()===command)drafts.set(id,'');
   cache(id).loaded=false;
  }catch(error){notice(error.message);}
  finally{sending=false;render(snapshot,true);}
 }
 async function clear(){
  const id=target;
  try{const result=await api('clear_logs',{device_id:id});const c=cache(id);c.logs=[];c.seq=result.through;c.loaded=false;if(id===target)render(snapshot,true);}
  catch(error){notice(error.message);}
 }
 window.MarauderConsole={render,select,send,clear,help:()=>target==='array'?arrayHelp:cache(target).command_help,
  reset:()=>{caches.clear();lastEnabled=null;},exportText:()=>cache(target).logs.map(l=>new Date(l.t*1000).toISOString()+' '+l.kind+' '+l.text).join('\n')};
})();
