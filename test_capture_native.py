"""Integration check: MSS sees the real background under an excluded window."""
import ctypes
import json
import sys
import time
from ctypes import wintypes
from pathlib import Path
import mss
import webview
from windows_integration import CaptureExclusion,WindowChrome
from controller import atomic_json


def page(color):return '<html><body style="margin:0;background:'+color+';width:100vw;height:100vh"></body></html>'


if __name__=='__main__':
    background=webview.create_window('LumaLink capture test background',html=page('#c72555'),x=40,y=40,width=600,height=400,frameless=True,on_top=True)
    foreground=webview.create_window('LumaLink capture test foreground',html=page('#17d368'),x=140,y=140,width=250,height=200,frameless=True,on_top=True)
    report={}
    def run():
        guard=CaptureExclusion(lambda:foreground.native.Handle.ToInt64())
        user32=ctypes.WinDLL('user32',use_last_error=True)
        user32.GetWindowRect.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.RECT)]
        user32.IsWindowVisible.argtypes=[wintypes.HWND]
        user32.IsWindowVisible.restype=wintypes.BOOL
        def pixel():
            ctypes.WinDLL('dwmapi').DwmFlush();time.sleep(.12)
            rect=wintypes.RECT();user32.GetWindowRect(foreground.native.Handle.ToInt64(),ctypes.byref(rect))
            with mss.MSS() as screen:
                shot=screen.grab(dict(left=(rect.left+rect.right)//2,top=(rect.top+rect.bottom)//2,width=1,height=1))
                return list(shot.pixel(0,0))
        try:
            deadline=time.monotonic()+15
            while time.monotonic()<deadline:
                if foreground.evaluate_js('document.readyState')=='complete' and background.evaluate_js('document.readyState')=='complete':break
                time.sleep(.1)
            foreground.restore();foreground.show();time.sleep(.3)
            report['window_shape']=WindowChrome(lambda:foreground.native.Handle.ToInt64()).apply()
            report['before']=pixel()
            guard.enable();report['excluded']=pixel()
            report['affinity_verified']=guard.enabled
            report['window_visible']=bool(user32.IsWindowVisible(foreground.native.Handle.ToInt64()))
            report['opacity']=foreground.native.Opacity
            guard.disable();report['restored']=pixel()
            report['passed']=(report['before']==[23,211,104] and report['excluded']==[199,37,85] and report['restored']==report['before'] and report['window_visible'] and report['opacity']==1)
        except Exception as exc:report['error']=str(exc);report['passed']=False
        finally:
            guard.disable();atomic_json(Path(__file__).parent/'qa'/'capture-exclusion.json',report)
            foreground.destroy();background.destroy()
    webview.start(run,gui='edgechromium')
    print(json.dumps(report,indent=2))
    sys.exit(0 if report.get('passed') else 1)
