'use strict';
const stage=document.getElementById('stage');
let state=null,page='color',polling=false,bridgeReady=false,pickerHue=262/360,pickerS=.58,pickerV=1,editingUntil=0,lastPreviewRevision=-1,cachedPreview='';
const screens={};
const $=(id,root=stage)=>root.querySelector(`[data-node-id="${id}"]`);
const $$=(name,root=stage)=>[...root.querySelectorAll(`[data-name="${name}"]`)];
const hex=rgb=>'#'+rgb.map(c=>Math.round(c).toString(16).padStart(2,'0')).join('').toUpperCase();
const fromHex=h=>[1,3,5].map(i=>parseInt(h.slice(i,i+2),16));
const text=(id,value)=>{const el=$(id);if(el&&el.textContent!==String(value))el.textContent=value;};
function toast(message){const el=document.getElementById('toast');el.textContent=message;el.style.display='block';clearTimeout(toast.timer);toast.timer=setTimeout(()=>el.style.display='none',4500);}
async function call(action,...args){
  if(!window.pywebview?.api){toast('Подключение к контроллеру…');return null;}
  try{const r=await window.pywebview.api.dispatch(action,args);if(!r.ok)throw Error(r.error);return r.value;}
  catch(e){toast(e.message||String(e));return null;}
}
const timers={};
function set(key,value,delay=0){
  editingUntil=Date.now()+600;
  if(state)state[key]=value;
  if(!delay)return call('set',key,value);
  clearTimeout(timers[key]);timers[key]=setTimeout(()=>call('set',key,value),delay);
}
function button(id,callback,label){
  const host=$(id);if(!host)return;
  const control=document.createElement('button');control.className='control-button';control.type='button';
  control.setAttribute('aria-label',label||host.textContent.trim());control.onclick=callback;
  host.append(control);return control;
}
function toggle(id,key){
  const host=$(id);if(!host)return;
  const image=host.querySelector('img')?.cloneNode(true);
  host.replaceChildren();const b=document.createElement('button');b.type='button';b.className='toggle';
  b.dataset.setting=key;b.setAttribute('role','switch');b.setAttribute('aria-label',key);
  if(image)b.append(image);
  b.onclick=()=>set(key,!state[key]);host.append(b);return b;
}
function field(id,value,callback,label){
  const host=$(id);host.replaceChildren();
  host.style.borderWidth='0';
  const input=document.createElement('input');input.className='field';input.value=value;input.spellcheck=false;input.setAttribute('aria-label',label);
  input.onchange=()=>callback(input);input.onkeydown=e=>{if(e.key==='Enter'){input.blur();}};
  host.append(input);return input;
}
function select(id,options,key){
  const host=$(id);host.replaceChildren();host.style.borderWidth='0';const input=document.createElement('select');input.className='field select';
  input.setAttribute('aria-label',host.dataset.name);for(const option of options){const el=document.createElement('option');el.value=option;el.textContent=option;input.append(el);}
  input.dataset.setting=key;input.onchange=()=>set(key,input.value);host.append(input);return input;
}
function slider(rootId,trackId,fillId,thumbId,key,displayId){
  const root=$(rootId),track=$(trackId),fill=$(fillId),thumb=$(thumbId);
  const img=thumb.querySelector('img').cloneNode(true),left=parseFloat(track.style.left),top=parseFloat(track.style.top),width=parseFloat(track.style.width);
  fill.remove();thumb.remove();track.replaceChildren();track.classList.add('range-track');track.style.overflow='visible';
  const color=document.createElement('div');color.className='range-fill';track.append(color);
  const handle=document.createElement('div');handle.className='range-thumb';handle.append(img);track.append(handle);
  const input=document.createElement('input');input.type='range';input.min=0;input.max=100;input.step=1;input.className='range-hit';input.dataset.setting=key;input.setAttribute('aria-label',key==='brightness'?'Яркость':'Плавность');
  input.oninput=()=>{color.style.width=input.value+'%';handle.style.left=`calc(${input.value}% - 9px)`;text(displayId,input.value+'%');set(key,Number(input.value),35);};
  input.update=value=>{input.value=value;color.style.width=value+'%';handle.style.left=`calc(${value}% - 9px)`;text(displayId,value+'%');};track.append(input);
  return input;
}
function hsvToRgb(h,s,v){const f=n=>{const k=(n+h*6)%6;return Math.round(v*(1-s*Math.max(0,Math.min(k,4-k,1)))*255);};return [f(5),f(3),f(1)];}
function rgbToHsv([r,g,b]){r/=255;g/=255;b/=255;const max=Math.max(r,g,b),min=Math.min(r,g,b),d=max-min;let h=0;if(d){h=max===r?((g-b)/d)%6:max===g?(b-r)/d+2:(r-g)/d+4;h/=6;if(h<0)h++;}return [h,max===0?0:d/max,max];}
function bindPointer(host,callback){
  host.tabIndex=0;host.setAttribute('role','slider');
  const move=e=>{const r=host.getBoundingClientRect();callback(Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),Math.max(0,Math.min(1,(e.clientY-r.top)/r.height)));};
  host.onpointerdown=e=>{host.setPointerCapture(e.pointerId);move(e);};
  host.onpointermove=e=>{if(e.buttons===1)move(e);};
  host.onkeydown=e=>{if(['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)){e.preventDefault();callback(Math.max(0,Math.min(1,pickerS+(e.key==='ArrowRight'?.01:e.key==='ArrowLeft'?-.01:0))),Math.max(0,Math.min(1,1-pickerV+(e.key==='ArrowDown'?.01:e.key==='ArrowUp'?-.01:0))));}};
}
function choose(rgb,delay=0){
  [pickerHue,pickerS,pickerV]=rgbToHsv(rgb);set('color',rgb,delay);updateColor(rgb,true);
}
function setupColor(){
  field('3:59','#A16BFF',input=>{let h=input.value.trim();if(!h.startsWith('#'))h='#'+h;if(!/^#[\da-f]{6}$/i.test(h)){input.classList.add('invalid');toast('HEX: введите шесть символов, например #A16BFF');return;}input.classList.remove('invalid');choose(fromHex(h));},'HEX');
  ['3:62','3:65','3:68'].forEach((id,i)=>{
    const el=field(id,[161,107,255][i],input=>{const v=Number(input.value);if(!Number.isInteger(v)||v<0||v>255){input.classList.add('invalid');toast('Значение RGB — от 0 до 255');return;}input.classList.remove('invalid');const color=state.color.slice();color[i]=v;choose(color);},['R','G','B'][i]);
    el.inputMode='numeric';el.maxLength=3;
  });
  const overlay=$('3:54'),selected=$('3:55');
  selected.classList.add('picker-thumb');overlay.style.overflow='visible';
  const hit=document.createElement('div');hit.className='picker-hit';hit.setAttribute('aria-label','Насыщенность и яркость цвета');overlay.append(hit);
  bindPointer(hit,(x,y)=>{pickerS=x;pickerV=1-y;const c=hsvToRgb(pickerHue,pickerS,pickerV);set('color',c,35);updateColor(c,false);});
  const hue=$('3:56'),thumb=$('3:57'),hueHit=document.createElement('div');hueHit.className='hue-hit';hueHit.setAttribute('aria-label','Оттенок');hue.append(hueHit);
  bindPointer(hueHit,(x)=>{pickerHue=x;const c=hsvToRgb(pickerHue,pickerS,pickerV);set('color',c,35);updateColor(c,true);});
  hueHit.onkeydown=e=>{if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.preventDefault();pickerHue=(pickerHue+(e.key==='ArrowRight'?.005:-.005)+1)%1;const c=hsvToRgb(pickerHue,pickerS,pickerV);set('color',c,35);updateColor(c,true);}};
  const colors=['FFFFFF','F9BD79','FF516B','FF8C42','4CE49B','36C8FF','6B7CFF','A16BFF','F36ECD'];
  colors.forEach((c,i)=>button('3:'+(92+i),()=>choose(fromHex('#'+c)),'Выбрать #'+c));
  button('3:101',async()=>{if(await call('save_color')){const fresh=await call('state');if(fresh)state=fresh;savedColors();}},'Сохранить цвет');
  button('3:88',()=>set('power',!state.power),'Переключить питание');
  slider('3:70','3:80','3:81','3:82','brightness','3:77');
}
function updateColor(rgb,updateGradient=false){
  const h=hex(rgb);
  for(const [id,value] of [['3:59',h],['3:62',rgb[0]],['3:65',rgb[1]],['3:68',rgb[2]]]){const e=$(id)?.querySelector('input');if(e&&e!==document.activeElement)e.value=value;}
  text('3:75',h);const glow=$('3:74');if(glow){glow.style.backgroundColor=h;glow.style.boxShadow=`0 0 30px ${h}99`;}
  if(updateGradient)$('3:53').style.background=`linear-gradient(to right,#fff,${hex(hsvToRgb(pickerHue,1,1))})`;
  const thumb=$('3:55');if(thumb){thumb.style.left=(23+pickerS*$('3:54').offsetWidth-11)+'px';thumb.style.top=(81+(1-pickerV)*212-11)+'px';}
  const ht=$('3:57');if(ht)ht.style.left=(23+pickerHue*$('3:56').offsetWidth-13.5)+'px';
}
function setupDevices(){
  const available=$('3:268');
  [...available.children].forEach(el=>{if(parseFloat(el.style.top)>=83&&el.dataset.nodeId!=='3:273')el.remove();});
  const list=document.createElement('div');list.className='device-list';list.id='devices';list.innerHTML='<div class="inline-empty">Нажмите «Найти устройства», чтобы начать поиск.</div>';available.append(list);
  button('3:271',async()=>{await call('scan');},'Найти устройства');
  button('3:266',async()=>{if(state.connected)await call('disconnect');else await call('connect',state.device_address,state.device_name);},'Подключить или отключить ленту');
  toggle('3:298','auto_connect');
}
let lastDevices='';
function renderDevices(s){
  const key=JSON.stringify([s.devices,s.connected,s.device_address,s.scanning,s.scan_error,s.status]);if(key===lastDevices)return;lastDevices=key;
  const list=document.getElementById('devices');list.replaceChildren();
  const devices=s.devices.slice();if(s.connected&&!devices.some(d=>d.address===s.device_address))devices.unshift({name:s.device_name,address:s.device_address,supported:true});
  if(!devices.length){const empty=document.createElement('div');empty.className='inline-empty';empty.textContent=s.scanning?'Поиск Bluetooth-устройств…':s.scan_error||'Устройства ещё не найдены. Проверьте питание ленты и запустите поиск.';list.append(empty);}
  devices.forEach(device=>{
    const row=document.createElement('div');row.className='device-row';
    const connected=s.connected&&device.address===s.device_address;
    const ble=document.createElement('div');ble.className='ble';ble.innerHTML=`<img src="assets/${connected?'7f7dc0d8462f0ca0':'a3b1a14689ae510a'}.svg" alt=""><span>BLE</span>`;row.append(ble);
    const identity=document.createElement('div');identity.className='identity';const name=document.createElement('strong');name.textContent=device.name;const info=document.createElement('small');
    info.textContent=connected?'Bluetooth LE · подключён':device.supported?'Bluetooth LE · доступен':device.address+' · протокол не поддерживается';identity.append(name,info);row.append(identity);
    const b=document.createElement('button');b.textContent=connected?'Подключено':device.supported?'Подключить':'Не поддерживается';b.disabled=connected||!device.supported;
    if(connected){b.classList.add('connected-badge');b.style.color='#48d7a5';b.style.background='#16372f';b.style.opacity='1';const dot=document.createElement('img');dot.src='assets/ac983d60ffad4936.svg';dot.alt='';b.prepend(dot);ble.style.color='#48d7a5';}
    b.onclick=()=>call('connect',device.address,device.name);row.append(b);list.append(row);
  });
  const label=$('3:271').querySelector('p');if(label)label.textContent=s.scanning?'Поиск…':'Найти устройства';$('3:271').querySelector('button').disabled=s.scanning;
}
function setupSettings(){
  [['3:342','startup'],['3:347','minimize_tray'],['3:359','restore_color'],['3:364','off_on_exit'],['3:376','ignore_dark']].forEach(([id,key])=>toggle(id,key));
  select('3:351',['Русский','English'],'language');select('3:368',['RGB','RBG','GRB','GBR','BRG','BGR'],'channel_order');
  button('3:380',()=>modal('Сброс настроек','<p>Сбросить параметры приложения? Выбранная лента и калибровка сохранятся.</p><br><button class="action" id="reset-confirm">Сбросить</button>',()=>document.getElementById('reset-confirm').onclick=async()=>{await call('reset');document.getElementById('modal').close();toast('Настройки сброшены');}),'Сбросить настройки');
  button('3:382',async()=>{if(await call('save'))toast('Настройки сохранены');},'Сохранить настройки');
}
function makeSync(){
  // Figma's fourth design-context request was blocked by the plan limit.
  // This functional screen uses the existing capture workflow and shared available components.
  const screen=screens.color.cloneNode(true);screen.id='screen-sync';screen.classList.remove('active');screen.dataset.page='sync';
  screen.querySelectorAll('[data-node-id]').forEach(el=>el.removeAttribute('data-node-id'));
  const content=screen.querySelector('[data-name="Content"]');
  [...content.children].forEach(el=>{if(!el.dataset.name?.startsWith('Status /')&&el.dataset.name!=='Toggle')el.remove();});
  content.insertAdjacentHTML('beforeend',`<h1 style="position:absolute;left:28px;top:24px;margin:0;font-size:28px">Синхронизация</h1><p style="position:absolute;left:28px;top:67px;color:#9aa4ba;font-size:13px">Цвета изображения передаются на светодиодную ленту</p><p style="position:absolute;left:744px;top:76px;color:#b9c1d2;font-size:12px">Питание</p>
  <div class="sync-grid"><section class="card sync-card"><h2>Захват экрана</h2><p class="subtitle" id="capture-status">Предпросмотр источника и выделенных цветов</p><div class="preview-area"><span class="preview-empty" id="preview-empty">Предпросмотр экрана</span><img id="capture-preview" alt="Захват выбранного дисплея" hidden></div><div class="sync-samples"><i></i><i></i><i></i><i></i><i></i><button id="sync-toggle">Начать захват</button></div></section>
  <section class="card sync-card sync-param"><h2>Параметры</h2><p class="subtitle">Настройка обработки изображения</p><label for="monitor">Источник</label><select class="field select" id="monitor"></select><label for="algorithm">Способ выбора цвета</label><select class="field select" id="algorithm"><option>Средний цвет кадра</option><option>Доминирующий цвет</option><option>Цвет по краям</option></select><div class="slider-title"><span>Яркость</span><span id="sync-bright-value">50%</span></div><input aria-label="Яркость синхронизации" id="sync-bright" type="range" min="0" max="100"><div class="slider-title"><span>Плавность</span><span id="sync-smooth-value">30%</span></div><input aria-label="Плавность" id="sync-smooth" type="range" min="0" max="100"><label>Частота обновления</label><div class="fps-options"><button data-fps="15">15 FPS</button><button data-fps="30">30 FPS</button><button data-fps="60">60 FPS</button></div></section></div>
  <section class="card sync-output"><h3>Цвет ленты сейчас</h3><span class="sync-state">Режим: единый цвет</span><div class="led-strip">${'<i></i>'.repeat(26)}</div></section>`);
  stage.append(screen);screens.sync=screen;
  const nav=[...screen.querySelectorAll('[data-name^="Nav /"]')];nav.forEach((el,i)=>{el.style.backgroundColor=i===1?'#32274a':'transparent';el.querySelector('[data-name="Indicator"]')?.remove();el.querySelector('p').style.color=i===1?'#b29aff':'#b9c1d2';if(i===1){const line=document.createElement('div');line.style.cssText='position:absolute;width:3px;height:24px;left:0;top:10px;border-radius:2px;background:#b29aff';el.append(line);}});
  document.getElementById('sync-toggle').onclick=()=>call('toggle_sync');
  document.getElementById('monitor').onchange=e=>set('monitor',Number(e.target.value));
  document.getElementById('algorithm').onchange=e=>set('algorithm',e.target.value);
  for(const [id,key,label] of [['sync-bright','brightness','sync-bright-value'],['sync-smooth','smoothing','sync-smooth-value']])document.getElementById(id).oninput=e=>{document.getElementById(label).textContent=e.target.value+'%';set(key,Number(e.target.value),35);};
  screen.querySelectorAll('[data-fps]').forEach(b=>b.onclick=()=>set('fps',Number(b.dataset.fps)));
}
function common(){
  Object.entries(screens).forEach(([key,screen])=>{
    const brand=screen.querySelector('[data-name="Brand"]');if(brand){brand.style.backgroundColor='transparent';const icon=document.createElement('img');icon.src='assets/lumalink-icon.png';icon.alt='LumaLink';icon.width=36;icon.height=36;brand.replaceChildren(icon);}
    const sidebar=screen.querySelector('[data-name="Sidebar"]');if(sidebar)[...sidebar.querySelectorAll('p')].find(p=>p.textContent.trim()==='L')?.remove();
    const bar=screen.querySelector('[data-name="Title bar"]');bar.classList.add('pywebview-drag-region');bar.querySelectorAll('p')[1]?.remove();
    const powerLabel=[...screen.querySelector('[data-name="Content"]').children].find(e=>e.tagName==='P'&&e.textContent.trim()==='Питание');if(powerLabel)powerLabel.classList.add('power-label');
    screen.querySelectorAll('[data-name="Button / secondary"],[data-name="Button / accent"]').forEach(b=>{if(parseFloat(b.style.left)>=700)b.classList.add('align-right');});
    const controls=document.createElement('div');controls.className='title-controls';controls.innerHTML='<button aria-label="Свернуть">—</button><button aria-label="Развернуть">□</button><button aria-label="Закрыть">×</button>';
    const actions=['minimize','maximize','close'];controls.querySelectorAll('button').forEach((b,i)=>b.onclick=()=>call('window',actions[i]));bar.append(controls);
    screen.querySelectorAll('[data-name^="Nav /"]').forEach((nav,i)=>{nav.tabIndex=0;nav.setAttribute('role','tab');nav.setAttribute('aria-label',nav.textContent.trim());const action=()=>show(['color','sync','devices','settings'][i]);nav.onclick=action;nav.onkeydown=e=>{if(e.key==='Enter'||e.key===' ')action();};});
    const version=[...screen.querySelectorAll('p')].find(p=>p.textContent.trim()==='Версия 1.0');if(version){version.style.cursor='pointer';version.tabIndex=0;version.setAttribute('role','button');version.title='Дополнительные возможности: калибровка, музыка, сохранённые цвета';version.onclick=openExtras;version.onkeydown=e=>{if(e.key==='Enter')openExtras();};}
    const toggleHost=screen.querySelector('[data-name="Content"] > [data-name="Toggle"]');if(toggleHost){const id=toggleHost.dataset.nodeId;if(id)toggle(id,'power');else{const image=toggleHost.querySelector('img').cloneNode(true);toggleHost.replaceChildren();const b=document.createElement('button');b.className='toggle';b.dataset.setting='power';b.setAttribute('role','switch');b.setAttribute('aria-label','Питание');b.append(image);b.onclick=()=>set('power',!state.power);toggleHost.append(b);}}
  });
}
function show(key){page=key;Object.entries(screens).forEach(([k,el])=>el.classList.toggle('active',k===key));if(state)render(state);}
function modal(title,html,ready){document.getElementById('modal-title').textContent=title;document.getElementById('modal-body').innerHTML=html;document.getElementById('modal').showModal();if(ready)ready();}
document.getElementById('modal-close').onclick=()=>document.getElementById('modal').close();
function savedColors(){modal('Сохранённые цвета','<div class="swatches" id="saved-swatches"></div>',()=>{const box=document.getElementById('saved-swatches');if(!state.saved_colors.length){box.textContent='Выберите цвет и нажмите «Сохранить цвет».';return;}state.saved_colors.forEach(c=>{const b=document.createElement('button');b.style.backgroundColor=hex(c);b.title=hex(c);b.setAttribute('aria-label',hex(c));b.onclick=()=>{choose(c);document.getElementById('modal').close();show('color');};box.append(b);});});}
function openExtras(){
  modal('Дополнительные возможности','<div class="extras"><button id="extra-saved">Сохранённые цвета</button><button id="extra-calibration">Калибровка цветов</button><button id="extra-music">'+(state.music?'Остановить музыку':'Синхронизация с музыкой')+'</button><button id="extra-export">Экспорт настроек</button><button id="extra-import">Импорт настроек</button><button id="extra-diagnostics">Диагностика</button></div><p style="color:#9aa4ba;line-height:1.6;margin-top:22px">'+(state.music_status||'')+'</p>',()=>{
    document.getElementById('extra-saved').onclick=savedColors;
    document.getElementById('extra-calibration').onclick=calibration;
    document.getElementById('extra-music').onclick=async()=>{await call('toggle_music');document.getElementById('modal').close();};
    document.getElementById('extra-export').onclick=()=>call('export_settings');
    document.getElementById('extra-import').onclick=()=>call('import_settings');
    document.getElementById('extra-diagnostics').onclick=()=>{modal('Диагностика','<pre id="diagnostics"></pre>');document.getElementById('diagnostics').textContent=JSON.stringify({status:state.status,error:state.error,device:state.device_name,connected:state.connected,capture_fps:state.capture_fps,capture_error:state.capture_error,window_excluded:state.window_excluded,sent_count:state.sent_count,last_packet:state.last_packet},null,2);};
  });
}
function calibration(){
  modal('Калибровка цветов','<p style="color:#9aa4ba">Сохранена калибровка прежнего контроллера. Измените RGB опорных цветов, если требуется коррекция.</p><div id="anchors"></div><br><button class="action" id="cal-save">Сохранить калибровку</button>',()=>{
    const anchors=document.getElementById('anchors');
    Object.entries(state.calibration.anchors).forEach(([name,c])=>{const label=document.createElement('label');label.textContent=name+' ';const input=document.createElement('input');input.type='color';input.value=hex(c);input.dataset.anchor=name;input.style.width='90px';input.style.height='38px';label.append(input);anchors.append(label);});
    document.getElementById('cal-save').onclick=async()=>{const c=structuredClone(state.calibration);document.querySelectorAll('[data-anchor]').forEach(i=>c.anchors[i.dataset.anchor]=fromHex(i.value));await call('calibration',c);document.getElementById('modal').close();toast('Калибровка сохранена');};
  });
}
let monitorKey='';
function render(s){
  if(Object.hasOwn(s,'preview')){cachedPreview=s.preview;lastPreviewRevision=s.preview_revision;}
  if(!s.preview_enabled)cachedPreview='';
  s.preview=cachedPreview;
  state=s;
  stage.querySelectorAll('.toggle[data-setting]').forEach(b=>{b.classList.toggle('off',!s[b.dataset.setting]);b.setAttribute('aria-checked',String(!!s[b.dataset.setting]));});
  if(Date.now()>editingUntil){stage.querySelectorAll('select[data-setting]').forEach(e=>{if(e!==document.activeElement)e.value=s[e.dataset.setting];});stage.querySelectorAll('.range-hit').forEach(e=>e.update(s[e.dataset.setting]));if(document.activeElement.tagName!=='INPUT'){[pickerHue,pickerS,pickerV]=rgbToHsv(s.color);updateColor(s.color);}}
  Object.values(screens).forEach(screen=>{
    const badge=screen.querySelector('[data-name^="Status / Bluetooth"]');if(badge){const label=badge.querySelector('p');label.textContent=s.connected?'Bluetooth подключён':s.status;label.style.color=s.connected?'#48d7a5':'#e6ba71';badge.style.backgroundColor=s.connected?'#16372f':'#392f20';badge.title=s.error;const indicator=badge.querySelector('img');if(indicator)indicator.style.opacity=s.connected?'1':'.35';}
    const device=screen.querySelector('[data-name="Connected device"]');if(device){const labels=device.querySelectorAll('p');labels[0].textContent=s.device_name;labels[0].style.fontSize=s.device_name.length>16?'11px':'14px';labels[2].textContent=s.connected?'Подключено':s.status;labels[2].style.color=s.connected?'#48d7a5':'#9aa4ba';device.title=s.error||s.device_address;device.querySelector('img').style.opacity=s.connected?'1':'.35';}
  });
  text('3:87',s.power?'Включена':'Выключена');$('3:87').style.color=s.power?'#48d7a5':'#9aa4ba';$('3:88').querySelector('p').textContent=s.power?'Выключить':'Включить';
  text('3:261',s.device_name);text('3:262',s.device_address+' · ELK / Lotus Lamp');text('3:265',s.connected?'Подключено':s.status);$('3:266').querySelector('p').textContent=s.connected?'Отключить':'Подключить';
  renderDevices(s);
  const monitors=JSON.stringify(s.monitors);if(monitors!==monitorKey){monitorKey=monitors;const select=document.getElementById('monitor');select.replaceChildren();s.monitors.forEach(m=>{const o=document.createElement('option');o.value=m.id;o.textContent=`Дисплей ${m.id} · ${m.width} × ${m.height}`;select.append(o);});}
  document.getElementById('monitor').value=s.monitor;document.getElementById('algorithm').value=s.algorithm;
  if(Date.now()>editingUntil){document.getElementById('sync-bright').value=s.brightness;document.getElementById('sync-smooth').value=s.smoothing;document.getElementById('sync-bright-value').textContent=s.brightness+'%';document.getElementById('sync-smooth-value').textContent=s.smoothing+'%';}
  document.querySelectorAll('[data-fps]').forEach(b=>b.classList.toggle('selected',Number(b.dataset.fps)===s.fps));
  document.getElementById('sync-toggle').textContent=s.sync?'Остановить захват':'Начать захват';
  document.getElementById('capture-status').textContent=s.capture_error?'Кадр недоступен: '+s.capture_error:s.sync?'Захват активен · '+s.capture_fps+' FPS':'Предпросмотр источника и выделенных цветов';
  const preview=document.getElementById('capture-preview');if(s.preview&&s.sync&&s.preview_enabled){if(preview.src!==s.preview)preview.src=s.preview;preview.hidden=false;document.getElementById('preview-empty').hidden=true;}else{preview.hidden=true;document.getElementById('preview-empty').hidden=false;document.getElementById('preview-empty').textContent=s.preview_enabled?'Предпросмотр экрана':s.sync?'Предпросмотр выключен · синхронизация работает':'Предпросмотр выключен';}
  document.getElementById('preview-toggle').textContent=s.preview_enabled?'Выключить предпросмотр':'Включить предпросмотр';
  document.getElementById('preview-toggle').setAttribute('aria-pressed',String(s.preview_enabled));
  screens.sync.querySelectorAll('.sync-samples i').forEach((el,i)=>el.style.backgroundColor=hex(s.samples[i]||[36,43,59]));
  screens.sync.querySelectorAll('.led-strip i').forEach(el=>el.style.backgroundColor=s.power?hex(s.output):'#242b3b');
  translate(s.language);
}
// Text-only translations leave all Figma positions and original asset geometry intact.
const translations={'Цвет и яркость':'Color & brightness','Синхронизация':'Synchronization','Устройства':'Devices','Настройки':'Settings','УПРАВЛЕНИЕ':'CONTROLS','МОЯ ЛЕНТА':'MY STRIP','Версия 1.0':'Version 1.0','Питание':'Power','Выбор цвета':'Color picker','Выберите оттенок или введите HEX':'Choose a color or enter HEX','Световой выход':'Light output','Текущий цвет LED Strip':'Current LED Strip color','Яркость':'Brightness','Состояние':'State','Включена':'On','Выключена':'Off','Включить':'Turn on','Выключить':'Turn off','Быстрые цвета':'Quick colors','Сохранить цвет':'Save color','Приложение':'Application','Параметры запуска и интерфейса':'Startup & interface preferences','Запускать вместе с Windows':'Launch with Windows','Автоматический запуск':'Automatic startup','Сворачивать в трей':'Minimize to tray','Продолжать работу в фоне':'Keep running in background','Язык интерфейса':'Interface language','Светодиодная лента':'LED strip','Настройки контроллера':'Controller preferences','Восстановить последний цвет':'Restore last color','При следующем подключении':'On the next connection','Выключать при выходе':'Turn off on exit','Отключить свет при закрытии':'Turn lights off when exiting','Порядок каналов':'Channel order','Захват экрана':'Screen capture','Параметры обработки цвета':'Color processing preferences','Игнорировать тёмные области':'Ignore dark areas','Уменьшает резкие затемнения':'Reduce abrupt dimming','Значения сохраняются автоматически':'Changes are saved automatically','Сбросить настройки':'Reset settings','Сохранить настройки':'Save settings','Дополнительно':'More options','Управляйте светом вручную в реальном времени':'Control your lights manually in real time','Параметры приложения и поведения LED-ленты':'Application and LED strip preferences','Подключение и управление светодиодной лентой':'Connect and manage your LED strip','Подключённое устройство':'Connected device','Доступные устройства':'Available devices','Найдите контроллеры поблизости':'Discover nearby controllers','Найти устройства':'Find devices','Автоподключение':'Auto-connect','Подключать последнюю ленту при запуске':'Connect the last strip on startup','Bluetooth подключён':'Bluetooth connected','Подключено':'Connected','Не подключено':'Disconnected','Подключение…':'Connecting…','Поиск ленты…':'Finding strip…','Нет соединения':'No connection','Отключение…':'Disconnecting…','Отключить':'Disconnect','Подключить':'Connect','Цвета изображения передаются на светодиодную ленту':'Send colors from your screen to the LED strip','Предпросмотр источника и выделенных цветов':'Preview the source and sampled colors','Предпросмотр экрана':'Screen preview','Начать захват':'Start capture','Остановить захват':'Stop capture','Параметры':'Parameters','Настройка обработки изображения':'Image processing preferences','Источник':'Source','Способ выбора цвета':'Color selection method','Плавность':'Smoothing','Частота обновления':'Update frequency','Цвет ленты сейчас':'Current strip color','Режим: единый цвет':'Mode: uniform color'};
Object.assign(translations,{'Выключить предпросмотр':'Disable preview','Включить предпросмотр':'Enable preview','Предпросмотр выключен':'Preview disabled','Предпросмотр выключен · синхронизация работает':'Preview disabled · LED sync remains active'});
const reverse=Object.fromEntries(Object.entries(translations).map(([k,v])=>[v,k]));
function translate(language){
  const walker=document.createTreeWalker(stage,NodeFilter.SHOW_TEXT);let node;
  while(node=walker.nextNode()){if(['OPTION','SCRIPT','STYLE'].includes(node.parentElement.tagName))continue;const current=node.textContent.trim(),ru=reverse[current]||current;const target=language==='English'?translations[ru]:ru;if(target&&target!==current)node.textContent=target;}
}
async function poll(){if(polling||!bridgeReady||!window.__lumalinkReady)return;polling=true;try{const s=await call('state',{preview:page==='sync'&&!document.hidden,revision:lastPreviewRevision});if(s)render(s);}finally{polling=false;}}
function resize(){const scale=Math.min(innerWidth/1200,innerHeight/820);stage.style.width=(innerWidth/scale)+'px';stage.style.height=(innerHeight/scale)+'px';stage.style.transform=`scale(${scale})`;}
async function boot(){
  const sources=await Promise.all([0,2,3].map(i=>fetch(`screen${i}.html`).then(r=>r.text())));
  ['color','devices','settings'].forEach((key,i)=>{const template=document.createElement('template');template.innerHTML=sources[i];const screen=template.content.firstElementChild;screen.classList.add('screen');screen.id='screen-'+key;screen.dataset.page=key;stage.append(screen);screens[key]=screen;});
  setupColor();setupDevices();setupSettings();makeSync();common();show('color');resize();
  const previewToggle=document.createElement('button');previewToggle.id='preview-toggle';previewToggle.className='preview-action';previewToggle.onclick=()=>set('preview_enabled',!state.preview_enabled);document.querySelector('.preview-area').append(previewToggle);
  window.__lumalinkReady=true;window.__lumalink={show,choose,call,render,get state(){return state;}};
  await poll();setInterval(poll,250);
}
window.addEventListener('resize',resize);window.addEventListener('pywebviewready',()=>{bridgeReady=true;poll();});
boot().catch(error=>{console.error(error);toast('Ошибка загрузки интерфейса: '+error.message);});
