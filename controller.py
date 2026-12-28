"""LumaLink hardware engine. One BLE owner; UI never blocks on Bluetooth/capture."""
import asyncio
import base64
import copy
import io
import json
import logging
import os
import queue
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

from bleak import BleakClient, BleakScanner
from PIL import Image, ImageStat
from color_tools import ColorTools
from color_processing import analyse_sample

ROOT = Path(__file__).resolve().parent
WRITE_UUID = '0000fff3-0000-1000-8000-00805f9b34fb'
DEFAULTS = dict(color=[161,107,255], brightness=50, power=True,
    device_address='', device_name='LED Strip',
    auto_connect=True, restore_color=True, off_on_exit=False, minimize_tray=False,
    startup=False, language='Русский', channel_order='RGB', ignore_dark=True,
    fps=30, smoothing=30, monitor=1, algorithm='Средний цвет кадра',
    saved_colors=[], camera_profile_enabled=False,preview_enabled=True)


def rgb(value):
    if not isinstance(value,(list,tuple)) or len(value)!=3 or any(type(c) is not int or not 0<=c<=255 for c in value):
        raise ValueError('RGB: нужны три целых значения от 0 до 255')
    return list(value)


def packet(kind,value):
    if kind=='power': body=[4,int(bool(value)),0,0,0]
    elif kind=='brightness': body=[1,max(1,min(100,int(value))),0,0,0]
    elif kind=='color': body=[5,3,*rgb(value)]
    else: raise ValueError('Неизвестная команда')
    return bytes([0x7e,0,*body,0,0xef])


def atomic_json(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    os.replace(temp,path)


class Controller:
    def __init__(self,data_dir=None,hardware=True):
        self.data_dir=Path(data_dir or (Path(os.environ.get('LOCALAPPDATA',ROOT))/'LumaLink'))
        self.data_dir.mkdir(parents=True,exist_ok=True)
        self.file=self.data_dir/'settings.json'
        self.lock=threading.RLock()
        self.settings=copy.deepcopy(DEFAULTS)
        self.calibration=ColorTools.load_calibration({})
        if self.file.exists():
            try:
                raw=json.loads(self.file.read_text(encoding='utf-8'))
                self.calibration=ColorTools.load_calibration(raw.get('calibration',{}))
                self._load(raw)
            except (OSError,ValueError,TypeError): logging.exception('Settings could not be loaded')
        self.stop_event=threading.Event()
        self.hardware=hardware
        self.wanted=bool(hardware and self.settings['auto_connect'] and self.settings['device_address'])
        self.generation=0
        self.status='Не подключено'
        self.connected=False
        self.error=''
        self.devices=[]
        self.scanning=False
        self.scan_requested=False
        self.scan_error=''
        self.pending={}
        self.sync=False
        self.capture_exclusion=None
        self.capture_epoch=0
        self.music=False
        self.music_status='Остановлено'
        self.music_events=queue.Queue()
        self.music_analyzer=None
        self.preview=''
        self.preview_revision=0
        self.preview_requested_until=0
        self.preview_encode_count=0
        self.samples=[]
        self.capture_error=''
        self.capture_count=0
        self.capture_fps=0
        self.monitors=[]
        self.output=list(self.settings['color'])
        self.last_sent=None
        self.sent_count=0
        self.last_packet=''
        self.pre_sync_color=None
        self.last_save=time.monotonic()
        self.dirty=False
        self.save()
        self.threads=[]
        if hardware:
            for target in (self._ble_thread,self._capture_loop,self._maintenance):
                thread=threading.Thread(target=target,daemon=True)
                self.threads.append(thread);thread.start()

    def _load(self,raw):
        for key in DEFAULTS:
            if key not in raw: continue
            try: self._validate(key,raw[key])
            except (ValueError,TypeError): continue
            self.settings[key]=raw[key]

    @staticmethod
    def _validate(key,value):
        if key in ('color',): rgb(value)
        elif key=='saved_colors':
            if not isinstance(value,list) or len(value)>24: raise ValueError('Слишком много цветов')
            for item in value: rgb(item)
        elif type(DEFAULTS.get(key)) is bool:
            if type(value) is not bool: raise ValueError('Нужно логическое значение')
        elif key in ('brightness','smoothing','fps','monitor'):
            limits={'brightness':(0,100),'smoothing':(0,100),'fps':(15,60),'monitor':(1,32)}
            low,high=limits[key]
            if type(value) is not int or not low<=value<=high: raise ValueError('Значение вне диапазона')
            if key=='fps' and value not in (15,30,60): raise ValueError('Частота: 15, 30 или 60 FPS')
        elif key=='channel_order':
            if value not in ('RGB','RBG','GRB','GBR','BRG','BGR'): raise ValueError('Неверный порядок каналов')
        elif key=='language':
            if value not in ('Русский','English'): raise ValueError('Неподдерживаемый язык')
        elif key=='algorithm':
            if value not in ('Средний цвет кадра','Доминирующий цвет','Цвет по краям'): raise ValueError('Неверный алгоритм')
        elif key in ('device_name','device_address'):
            if not isinstance(value,str) or not 1<=len(value)<=128: raise ValueError('Неверное устройство')
        else: raise ValueError('Неизвестная настройка')

    def save(self):
        with self.lock:
            raw=copy.deepcopy(self.settings);raw['calibration']=self.calibration
            atomic_json(self.file,raw)
            self.dirty=False;self.last_save=time.monotonic()

    def snapshot(self,include_preview=True,preview_revision=None):
        with self.lock:
            if include_preview:self.preview_requested_until=time.monotonic()+1.2
            state=copy.deepcopy(self.settings)
            state.update(connected=self.connected,status=self.status,error=self.error,
                devices=copy.deepcopy(self.devices),scanning=self.scanning,scan_error=self.scan_error,
                sync=self.sync,music=self.music,music_status=self.music_status,
                window_excluded=bool(self.capture_exclusion and self.capture_exclusion.enabled),
                samples=self.samples[:],capture_error=self.capture_error,
                preview_revision=self.preview_revision,
                capture_fps=self.capture_fps,monitors=copy.deepcopy(self.monitors),
                output=self.output[:],sent_count=self.sent_count,last_packet=self.last_packet,
                calibration=copy.deepcopy(self.calibration))
            if include_preview and preview_revision!=self.preview_revision:
                state['preview']=self.preview if self.settings['preview_enabled'] else ''
            return state

    def set(self,key,value):
        self._validate(key,value)
        with self.lock:
            if key=='startup': self._set_startup(value)
            if key=='color':
                self._stop_sync_locked();self.stop_music();self.output=rgb(value)
            self.settings[key]=value
            self.dirty=True
            if key=='preview_enabled' and not value:
                self.preview='';self.preview_revision+=1;self.samples=[]
            if key=='power' and not value:
                self._stop_sync_locked();self.stop_music()
                self.pending.pop('color',None)
            if key in ('power','brightness'):
                self.pending['power']=self.settings['power'] and self.settings['brightness']>0
                if value and key=='power':
                    self.pending['color']=self.settings['color'][:]
                    self.pending['brightness']=max(1,self.settings['brightness'])
            if key=='brightness':
                self.pending['brightness']=max(1,value)
                if value>0:self.pending['color']=self.settings['color'][:]
            if key in ('color','channel_order'):
                self.pending['color']=self.settings['color'][:]
            if key in ('auto_connect','startup','minimize_tray','restore_color','off_on_exit','language','channel_order'):
                self.save()
        return self.snapshot()

    def connect(self,address,name):
        if not address:raise ValueError('Сначала найдите и выберите ленту в разделе «Устройства».')
        self._validate('device_address',address);self._validate('device_name',name)
        with self.lock:
            self.settings.update(device_address=address,device_name=name)
            self.generation+=1;self.wanted=True;self.error='';self.status='Подключение…'
            self.save()
        return True

    def disconnect(self):
        with self.lock:
            self._stop_sync_locked();self.stop_music();self.wanted=False;self.generation+=1
            self.pending.clear();self.status='Отключение…';self.connected=False
        return True

    def scan(self):
        with self.lock:
            if self.scanning:return False
            self.scanning=True;self.scan_error='';self.scan_requested=True
        return True

    def _stop_sync_locked(self):
        self.sync=False;self.capture_epoch+=1
        if self.capture_exclusion:
            try:self.capture_exclusion.disable()
            except OSError:logging.exception('Could not restore window capture affinity')

    def toggle_sync(self):
        with self.lock:
            if self.sync:
                self._stop_sync_locked()
                if self.pre_sync_color:self.settings['color']=self.pre_sync_color;self.pending['color']=self.pre_sync_color[:]
            else:
                if self.capture_exclusion:self.capture_exclusion.enable()
                self.stop_music();self.pre_sync_color=self.settings['color'][:]
                self.capture_epoch+=1;self.sync=True;self.settings['power']=True
                self.pending['power']=self.settings['brightness']>0
                self.capture_error=''
        return self.sync

    def corrected(self,value):
        result=ColorTools.apply_calibration(SimpleNamespace(calibration=self.calibration),value)
        order=self.settings['channel_order']
        return [result['RGB'.index(c)] for c in order]

    def _ble_thread(self):
        try: asyncio.run(self._ble_loop())
        except Exception:
            logging.exception('Bluetooth worker terminated')
            with self.lock:self.error='Ошибка Bluetooth';self.connected=False

    async def _ble_loop(self):
        client=None;generation=-1;retry_at=0;last_color=None;last_color_time=0
        try:
            while not self.stop_event.is_set():
                with self.lock:
                    gen=self.generation;wanted=self.wanted;scan=self.scan_requested
                    self.scan_requested=False
                    address=self.settings['device_address'];name=self.settings['device_name']
                if client and (gen!=generation or not wanted):
                    try:await client.disconnect()
                    except Exception:pass
                    client=None;self.connected=False;self.status='Не подключено';retry_at=0
                if scan:
                    try:
                        discovered=await BleakScanner.discover(timeout=4,return_adv=True)
                        result=[]
                        for dev,adv in discovered.values():
                            label=dev.name or adv.local_name or 'Без имени'
                            supported=label.upper().startswith(('ELK-','ELK_'))
                            result.append(dict(name=label,address=dev.address,rssi=adv.rssi,supported=supported))
                        with self.lock:self.devices=sorted(result,key=lambda d:(not d['supported'],-d['rssi']))
                    except Exception as exc:
                        logging.exception('BLE scan failed')
                        with self.lock:self.scan_error=f'Ошибка поиска: {exc}'
                    finally:
                        with self.lock:self.scanning=False
                if not wanted:
                    self.status='Не подключено';await asyncio.sleep(.08);continue
                try:
                    if client is None or not client.is_connected:
                        self.connected=False
                        if time.monotonic()<retry_at:await asyncio.sleep(.1);continue
                        self.status='Поиск ленты…'
                        device=await BleakScanner.find_device_by_address(address,timeout=5)
                        if not device:raise RuntimeError('Лента не найдена. Проверьте питание и Bluetooth.')
                        if self.generation!=gen or not self.wanted:continue
                        self.status='Подключение…'
                        client=BleakClient(device,timeout=12)
                        await client.connect()
                        generation=gen
                        characteristic=client.services.get_characteristic(WRITE_UUID)
                        if characteristic is None or not any(p in characteristic.properties for p in ('write','write-without-response')):
                            raise RuntimeError('Этот контроллер не поддерживает протокол ELK / Lotus Lamp')
                        self.write_response='write-without-response' not in characteristic.properties
                        if gen!=self.generation or not self.wanted:continue
                        with self.lock:
                            self.connected=True;self.status='Подключено';self.error=''
                            if self.settings['restore_color']:
                                self.pending.update(power=self.settings['power'] and self.settings['brightness']>0,
                                    brightness=max(1,self.settings['brightness']),color=self.settings['color'][:])
                        last_color=None;last_color_time=0;self.last_sent=None
                    with self.lock:
                        pending=self.pending.copy();self.pending.clear()
                        if not self.settings['power'] or self.settings['brightness']==0:pending.pop('color',None)
                    for kind in ('power','brightness','color'):
                        if kind not in pending:continue
                        if gen!=self.generation or not self.wanted:break
                        value=pending[kind]
                        if kind=='color' and (not self.settings['power'] or self.settings['brightness']==0):continue
                        if kind=='power' and bool(value)!=(self.settings['power'] and self.settings['brightness']>0):continue
                        if kind=='color':
                            target=self.corrected(value)
                            # Continue toward the newest target from the transmitted colour.
                            # Frequent samples never cancel an unstarted transition.
                            now=time.monotonic();duration=self.settings['smoothing']/100
                            alpha=1 if last_color is None or duration==0 else min(1,(now-last_color_time)/max(.016,duration))
                            value=[b if a==b else a+(1 if b>a else -1)*max(1,round(abs(b-a)*alpha)) for a,b in zip(last_color or target,target)]
                            if value!=target:
                                with self.lock:self.pending.setdefault('color',pending[kind])
                            last_color=value;last_color_time=now
                            if value==self.last_sent:continue
                        data=packet(kind,value)
                        await client.write_gatt_char(WRITE_UUID,data,response=self.write_response)
                        with self.lock:
                            self.sent_count+=1;self.last_packet=data.hex(' ')
                            if kind=='color':self.last_sent=value
                        await asyncio.sleep(.008)
                    await asyncio.sleep(.012)
                except Exception as exc:
                    logging.info('BLE: %s',exc)
                    with self.lock:self.connected=False;self.status='Нет соединения';self.error=str(exc)
                    if client:
                        try:await client.disconnect()
                        except Exception:pass
                    client=None;retry_at=time.monotonic()+4
        finally:
            if client:
                try:
                    if self.settings['off_on_exit'] and client.is_connected:
                        await client.write_gatt_char(WRITE_UUID,packet('power',False),response=False)
                    await client.disconnect()
                except Exception:logging.exception('Disconnect on exit failed')

    def _capture_loop(self):
        import mss
        with mss.MSS() as screen:
            self.monitors=[dict(id=i,width=m['width'],height=m['height'],left=m['left'],top=m['top']) for i,m in enumerate(screen.monitors) if i]
            preview_at=0;fps_at=time.monotonic();frames=0
            while not self.stop_event.is_set():
                started=time.monotonic()
                with self.lock:active=self.sync;settings=self.settings.copy();epoch=self.capture_epoch
                if not active:self.stop_event.wait(.1);continue
                try:
                    monitor=screen.monitors[min(settings['monitor'],len(screen.monitors)-1)]
                    shot=screen.grab(monitor)
                    image=Image.frombytes('RGB',shot.size,shot.bgra,'raw','BGRX')
                    # Resize directly instead of copying a full desktop-sized RGB image.
                    sample=image.resize((120,68),Image.Resampling.BOX)
                    target=analyse_sample(sample,settings['algorithm'],settings['ignore_dark'],settings['color'])
                    samples=None
                    preview=None
                    if settings['preview_enabled'] and started<self.preview_requested_until and started-preview_at>.25:
                        samples=[]
                        for i in range(5):
                            part=sample.crop((i*sample.width//5,0,(i+1)*sample.width//5,sample.height))
                            samples.append([round(c) for c in ImageStat.Stat(part).mean])
                        image.thumbnail((500,268));buffer=io.BytesIO();image.save(buffer,format='JPEG',quality=72)
                        preview='data:image/jpeg;base64,'+base64.b64encode(buffer.getvalue()).decode();preview_at=started
                    with self.lock:
                        if self.sync and epoch==self.capture_epoch:
                            self.settings['color']=list(target);self.output=list(target);self.pending['color']=list(target)
                            if samples is not None:self.samples=samples
                            self.capture_error='';self.capture_count+=1
                            if preview and self.settings['preview_enabled']:
                                self.preview=preview;self.preview_revision+=1;self.preview_encode_count+=1
                    frames+=1
                    if started-fps_at>=1:
                        self.capture_fps=round(frames/(started-fps_at));fps_at=started;frames=0
                except Exception as exc:
                    self.capture_error=str(exc);logging.exception('Screen capture failed');self.stop_event.wait(.5)
                self.stop_event.wait(max(.001,1/settings['fps']-(time.monotonic()-started)))

    def stop_music(self):
        self.music=False
        if self.music_analyzer:self.music_analyzer.stop();self.music_analyzer=None

    def toggle_music(self):
        with self.lock:
            if self.music:self.stop_music();return False
            from legacy.music_sync import MusicAnalyzer
            self._stop_sync_locked();self.music=True;self.settings['power']=True;self.pending['power']=True
            self.music_status='Подключение к системному звуку…'
            self.music_analyzer=MusicAnalyzer(self.music_events)
            self.music_analyzer.start();return True

    def _maintenance(self):
        while not self.stop_event.wait(.04):
            try:
                while True:
                    event=self.music_events.get_nowait()
                    with self.lock:
                        if not self.music:continue
                        if event.get('type')=='error':self.music_status=event.get('text','Ошибка');self.stop_music()
                        elif event.get('type')=='status':self.music_status=event.get('text','Слушаю музыку')
                        elif event.get('type')=='frame':
                            color=event.get('color',event.get('rgb'))
                            if color:
                                self.settings['color']=rgb(list(color));self.output=list(color);self.pending['color']=list(color)
                            if 'brightness' in event:self.pending['brightness']=max(1,min(100,int(event['brightness'])))
                # no busy-loop
            except queue.Empty:pass
            except Exception:logging.exception('Audio event failed')
            if self.dirty and time.monotonic()-self.last_save>.6:
                try:self.save()
                except OSError:logging.exception('Settings save failed')

    def save_color(self):
        with self.lock:
            color=self.settings['color'][:]
            self.settings['saved_colors']=[color]+[c for c in self.settings['saved_colors'] if c!=color][:23]
            self.save()
        return True

    def reset(self):
        with self.lock:
            self.stop_music();self._stop_sync_locked()
            device={k:self.settings[k] for k in ('device_name','device_address')}
            self._set_startup(False)
            self.settings=copy.deepcopy(DEFAULTS);self.settings.update(device)
            self.pending.update(power=True,brightness=50,color=self.settings['color'][:]);self.save()
        return True

    def set_calibration(self,value):
        with self.lock:
            self.calibration=ColorTools.load_calibration(value);self.save()
            self.pending['color']=self.settings['color'][:]
        return True

    @staticmethod
    def _set_startup(enabled):
        import winreg
        path=r'Software\Microsoft\Windows\CurrentVersion\Run'
        if enabled:
            key=winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,path,0,winreg.KEY_SET_VALUE)
        else:
            try:key=winreg.OpenKey(winreg.HKEY_CURRENT_USER,path,0,winreg.KEY_SET_VALUE)
            except FileNotFoundError:return
        with key:
            if enabled:
                exe=Path(sys.executable)
                if not getattr(sys,'frozen',False):exe=exe.with_name('pythonw.exe')
                command=f'"{exe}"' if getattr(sys,'frozen',False) else f'"{exe}" "{ROOT / "lumalink.py"}"'
                winreg.SetValueEx(key,'LumaLink',0,winreg.REG_SZ,command)
            else:
                try:winreg.DeleteValue(key,'LumaLink')
                except FileNotFoundError:pass

    def close(self):
        with self.lock:self._stop_sync_locked();self.stop_music();self.save()
        self.stop_event.set()
        for thread in self.threads:thread.join(timeout=3)
