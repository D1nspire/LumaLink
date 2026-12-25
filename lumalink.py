"""Native Windows shell for the locally rendered LumaLink interface."""
import argparse
import ctypes
import json
import logging
import os
import sys
import threading
import time
from pathlib import Path

import webview
from PIL import Image
from controller import Controller,ROOT,atomic_json
from windows_integration import CaptureExclusion,WindowChrome,set_app_identity

ICON_PNG=ROOT/'web'/'assets'/'lumalink-icon.png'
ICON_ICO=ROOT/'web'/'assets'/'lumalink.ico'


class Api:
    def __init__(self,controller):
        self._controller=controller;self._window=None;self._tray=None;self._exiting=False;self._maximized=False;self._chrome=None;self._page_loaded=False

    def dispatch(self,action,args=None):
        """Finite local API; no shell, arbitrary filesystem or network methods."""
        args=args or []
        try:
            if action=='state':
                options=args[0] if args and isinstance(args[0],dict) else {}
                visible=self._window is not None and self._window.native is not None and self._window.native.Visible and str(self._window.native.WindowState)!='Minimized'
                value=self._controller.snapshot(include_preview=options.get('preview',True) is True and visible,preview_revision=options.get('revision'))
            elif action=='set':value=self._controller.set(*args)
            elif action=='connect':value=self._controller.connect(*args)
            elif action=='disconnect':value=self._controller.disconnect()
            elif action=='scan':value=self._controller.scan()
            elif action=='toggle_sync':value=self._controller.toggle_sync()
            elif action=='toggle_music':value=self._controller.toggle_music()
            elif action=='save_color':value=self._controller.save_color()
            elif action=='reset':value=self._controller.reset()
            elif action=='calibration':value=self._controller.set_calibration(*args)
            elif action=='save':self._controller.save();value=True
            elif action=='window':value=self._window_action(*args)
            elif action=='export_settings':value=self.export_settings()
            elif action=='import_settings':value=self.import_settings()
            else:raise ValueError('Неизвестное действие')
            return dict(ok=True,value=value)
        except Exception as exc:
            logging.exception('API action %s failed',action)
            return dict(ok=False,error=str(exc))

    def _window_action(self,action):
        if action=='minimize':
            if self._controller.settings['minimize_tray']:self.hide_to_tray()
            else:self._window.minimize()
        elif action=='maximize':
            if self._maximized:self._window.restore()
            else:self._window.maximize()
            self._maximized=not self._maximized
        elif action=='close':
            if self._controller.settings['minimize_tray'] and not self._exiting:self.hide_to_tray()
            else:self.exit()
        else:raise ValueError('Неизвестное действие окна')
        return True

    def fit_chrome(self,*_):
        if not self._page_loaded or self._exiting:return
        try:
            shape=self._chrome.apply()
            if shape:self._window.evaluate_js('document.documentElement.classList.toggle("maximized",'+str(shape['maximized']).lower()+')')
        except Exception:logging.exception('Window shape update failed')

    def loaded(self):
        self._page_loaded=True;self.fit_chrome()

    def hide_to_tray(self):
        if self._tray is None:
            import pystray
            with Image.open(ICON_PNG) as source:image=source.convert('RGBA')
            self._tray=pystray.Icon('LumaLink',image,'LumaLink',menu=pystray.Menu(
                pystray.MenuItem('Открыть LumaLink',self.show,default=True),
                pystray.MenuItem('Выход',self.exit)))
            self._tray.run_detached()
        self._window.hide()

    def show(self,*_):
        self._window.show();self._window.restore()

    def closing(self):
        if self._controller.settings['minimize_tray'] and not self._exiting:
            self.hide_to_tray();return False
        with self._controller.lock:self._controller._stop_sync_locked()
        return True

    def exit(self,*_):
        self._exiting=True
        if self._tray:self._tray.stop();self._tray=None
        self._window.destroy()

    def export_settings(self):
        result=self._window.create_file_dialog(webview.FileDialog.SAVE,save_filename='LumaLink-settings.json',file_types=('JSON (*.json)',))
        if not result:return False
        path=Path(result[0] if isinstance(result,(tuple,list)) else result)
        self._controller.save();path.write_text(self._controller.file.read_text(encoding='utf-8'),encoding='utf-8')
        return True

    def import_settings(self):
        result=self._window.create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,file_types=('JSON (*.json)',))
        if not result:return False
        raw=json.loads(Path(result[0]).read_text(encoding='utf-8'))
        if not isinstance(raw,dict):raise ValueError('Файл должен содержать объект настроек')
        # Validate all values before mutating, including external startup effects.
        for key,value in raw.items():
            if key=='calibration':continue
            self._controller._validate(key,value)
        with self._controller.lock:
            old_startup=self._controller.settings['startup']
            if 'startup' in raw and raw['startup']!=old_startup:self._controller._set_startup(raw['startup'])
            self._controller.disconnect()
            self._controller._load(raw)
            if 'calibration' in raw:self._controller.set_calibration(raw['calibration'])
            self._controller.save()
            if self._controller.settings['auto_connect']:self._controller.connect(self._controller.settings['device_address'],self._controller.settings['device_name'])
        return True


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--offline',action='store_true');parser.add_argument('--data-dir');parser.add_argument('--qa',action='store_true');parser.add_argument('--debug',action='store_true');args=parser.parse_args()
    data=Path(args.data_dir) if args.data_dir else Path(os.environ.get('LOCALAPPDATA',ROOT))/'LumaLink'
    data.mkdir(parents=True,exist_ok=True)
    logging.basicConfig(filename=data/'LumaLink.log',level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s')
    mutex=None
    if not args.qa and not args.offline:
        mutex=ctypes.windll.kernel32.CreateMutexW(None,False,'Local\\LumaLinkDesktop')
        if ctypes.windll.kernel32.GetLastError()==183:
            ctypes.windll.user32.MessageBoxW(None,'LumaLink уже запущен. Проверьте окно приложения или значок в трее.','LumaLink',0x40);return
    controller=Controller(data,hardware=not args.offline)
    set_app_identity()
    api=Api(controller)
    api._window=webview.create_window('LumaLink',str(ROOT/'web'/'index.html'),js_api=api,
        width=1200,height=820,min_size=(900,615),frameless=True,easy_drag=False,
        background_color='#0d1018',text_select=False)
    api._window.events.closing+=api.closing
    controller.capture_exclusion=CaptureExclusion(lambda:api._window.native.Handle.ToInt64())
    api._chrome=WindowChrome(lambda:api._window.native.Handle.ToInt64())
    api._window.events.loaded+=api.loaded
    api._window.events.resized+=api.fit_chrome
    def qa():
        report={'checks':[]}
        try:
            deadline=time.monotonic()+25
            while time.monotonic()<deadline:
                if api._window.evaluate_js('Boolean(window.__lumalinkReady && window.__lumalink.state)'):break
                time.sleep(.2)
            else:raise RuntimeError('UI failed to become ready')
            report['loaded']=True
            def layout_bounds():
                return api._window.evaluate_js('(()=>{const r=document.querySelector(".screen.active").getBoundingClientRect();return {left:r.left,top:r.top,rightGap:innerWidth-r.right,bottomGap:innerHeight-r.bottom,width:r.width,height:r.height}})()')
            report['window_layout']=layout_bounds()
            report['no_outer_bands']=all(abs(report['window_layout'][k])<.75 for k in ('left','top','rightGap','bottomGap'))
            report['native_window_shape']=api._chrome.apply()
            report['assets']=api._window.evaluate_js("[...document.images].filter(i=>i.getAttribute('src')&&(!i.complete||!i.naturalWidth)).map(i=>i.src)")
            report['screens']=api._window.evaluate_js("[...document.querySelectorAll('.screen')].map(e=>({page:e.dataset.page,w:e.offsetWidth||1200,h:e.offsetHeight||820}))")
            for name in ('color','devices','settings','sync'):
                api._window.evaluate_js(f'window.__lumalink.show({json.dumps(name)})')
                time.sleep(.1)
                report['checks'].append(dict(page=name,active=api._window.evaluate_js("document.querySelector('.screen.active').dataset.page")))
            api._window.evaluate_js("window.__lumalink.show('color'); window.__lumalink.choose([54,200,255])")
            time.sleep(.4)
            report['color_action']=controller.snapshot()['color']
            api._window.evaluate_js("document.querySelector('[data-node-id=\"3:59\"] input').value='#36C8FF';document.querySelector('[data-node-id=\"3:59\"] input').dispatchEvent(new Event('change'))")
            time.sleep(.2)
            report['hex_entry']=controller.snapshot()['color']==[54,200,255]
            api._window.evaluate_js("document.querySelector('[data-node-id=\"3:59\"] input').value='oops';document.querySelector('[data-node-id=\"3:59\"] input').dispatchEvent(new Event('change'))")
            report['invalid_hex_rejected']=controller.snapshot()['color']==[54,200,255]
            api._window.evaluate_js("document.querySelector('[data-node-id=\"3:101\"] button').click()")
            time.sleep(.2)
            report['saved_color']=controller.snapshot()['saved_colors'][0]==[54,200,255]
            api._window.evaluate_js("document.getElementById('modal').close()")
            api._window.evaluate_js("window.__lumalink.show('settings');document.querySelector('[data-setting=\"ignore_dark\"]').click()")
            time.sleep(.2)
            report['toggle_applied']=controller.snapshot()['ignore_dark'] is False
            api._window.evaluate_js("document.querySelector('[data-node-id=\"3:368\"] select').value='BGR';document.querySelector('[data-node-id=\"3:368\"] select').dispatchEvent(new Event('change'))")
            time.sleep(.2)
            report['channel_order']=controller.snapshot()['channel_order']=='BGR'
            api._window.evaluate_js("document.querySelector('[data-node-id=\"3:382\"] button').click()")
            time.sleep(.2)
            report['save_action']=json.loads(controller.file.read_text(encoding='utf-8'))['channel_order']=='BGR'
            api._window.evaluate_js("window.__lumalink.show('color')")
            report['geometry']=api._window.evaluate_js("[...document.querySelectorAll('#screen-color [data-name]')].filter(e=>['Color picker','Output preview','Presets'].includes(e.dataset.name)).map(e=>({name:e.dataset.name,w:e.offsetWidth,h:e.offsetHeight}))")
            report['brand_icons']=api._window.evaluate_js("[...document.querySelectorAll('.screen [data-name=\"Brand\"] img')].map(e=>({loaded:e.complete&&e.naturalWidth===256,w:e.width,h:e.height}))")
            report['native_icon_present']=api._window.native.Icon is not None
            api._window.evaluate_js("window.__lumalink.show('sync');document.getElementById('sync-toggle').click()")
            time.sleep(.25)
            report['capture_exclusion_active']=controller.capture_exclusion.enabled
            report['capture_affinity']=controller.capture_exclusion._read(api._window.native.Handle.ToInt64())
            report['capture_window_still_visible']=bool(api._window.native.Visible)
            report['capture_window_opacity']=float(api._window.native.Opacity)
            api._window.evaluate_js("document.getElementById('preview-toggle').click()")
            time.sleep(.2)
            report['preview_can_stop_independently']=not controller.settings['preview_enabled'] and controller.sync
            api._window.evaluate_js("document.getElementById('preview-toggle').click()")
            time.sleep(.2)
            api._window.evaluate_js("document.getElementById('sync-toggle').click()")
            time.sleep(.25)
            report['capture_exclusion_released']=not controller.capture_exclusion.enabled
            report['capture_affinity_restored']=controller.capture_exclusion._read(api._window.native.Handle.ToInt64())==0
            api._window.resize(1440,820);time.sleep(.25)
            wide=layout_bounds();report['no_bands_after_resize']=all(abs(wide[k])<.75 for k in ('left','top','rightGap','bottomGap'))
            api._window.resize(1200,820);time.sleep(.25)
            report['maximize_action']=api.dispatch('window',['maximize'])['ok']
            report['restore_action']=api.dispatch('window',['maximize'])['ok']
            api.hide_to_tray();time.sleep(.15)
            report['tray_created']=api._tray is not None
            from PIL import ImageChops
            with Image.open(ICON_PNG) as expected:
                report['tray_uses_figma_icon']=ImageChops.difference(api._tray.icon.convert('RGBA'),expected.convert('RGBA')).getbbox() is None
            api.show();time.sleep(.15)
            report['ready']=True
        except Exception as exc:report['error']=str(exc);logging.exception('UI QA failed')
        finally:
            atomic_json(data/'qa-report.json',report)
            api._exiting=True;api._window.destroy()
    try:
        webview.start(qa if args.qa else None,gui='edgechromium',http_server=True,debug=args.debug,icon=str(ICON_ICO))
    finally:
        controller.close()
        if api._tray:api._tray.stop()
        if mutex:ctypes.windll.kernel32.CloseHandle(mutex)


if __name__=='__main__':main()
