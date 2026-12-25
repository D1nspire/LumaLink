"""Windows-only integration for the app's own native window and identity."""
import ctypes
import os
import sys
import threading
from ctypes import wintypes

WDA_NONE=0
WDA_EXCLUDEFROMCAPTURE=0x11


class WindowChrome:
    """Clip the actual HWND to the same rounded outer edge as the HTML shell."""
    def __init__(self,hwnd_provider):
        self._provider=hwnd_provider;self._last=None;self._lock=threading.RLock()
        self.user32=ctypes.WinDLL('user32',use_last_error=True)
        self.gdi32=ctypes.WinDLL('gdi32',use_last_error=True)
        self.user32.GetWindowRect.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.RECT)]
        self.user32.GetClientRect.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.RECT)]
        self.user32.IsZoomed.argtypes=[wintypes.HWND]
        self.user32.IsIconic.argtypes=[wintypes.HWND]
        self.user32.SetWindowRgn.argtypes=[wintypes.HWND,wintypes.HRGN,wintypes.BOOL]
        self.gdi32.CreateRoundRectRgn.argtypes=[ctypes.c_int]*6
        self.gdi32.CreateRoundRectRgn.restype=wintypes.HRGN
        self.gdi32.DeleteObject.argtypes=[wintypes.HGDIOBJ]

    def apply(self):
        with self._lock:
            hwnd=int(self._provider())
            if self.user32.IsIconic(hwnd):return None
            rect=wintypes.RECT();client=wintypes.RECT()
            if not self.user32.GetWindowRect(hwnd,ctypes.byref(rect)):raise ctypes.WinError(ctypes.get_last_error())
            self.user32.GetClientRect(hwnd,ctypes.byref(client))
            w,h=rect.right-rect.left,rect.bottom-rect.top
            radius=max(1,round(18*min(client.right/1200,client.bottom/820)))
            maximized=bool(self.user32.IsZoomed(hwnd))
            key=(hwnd,w,h,radius,maximized)
            if key!=self._last and w>0 and h>0:
                self._last=key
                region=None if maximized else self.gdi32.CreateRoundRectRgn(0,0,w+1,h+1,radius*2,radius*2)
                if not maximized and not region:raise ctypes.WinError(ctypes.get_last_error())
                if not self.user32.SetWindowRgn(hwnd,region,True):
                    if region:self.gdi32.DeleteObject(region)
                    self._last=None;raise ctypes.WinError(ctypes.get_last_error())
                # The OS owns a successfully installed HRGN. Remove its extra border.
                color=wintypes.DWORD(0xfffffffe)
                dwm=ctypes.WinDLL('dwmapi')
                dwm.DwmSetWindowAttribute.argtypes=[wintypes.HWND,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD]
                dwm.DwmSetWindowAttribute(hwnd,34,ctypes.byref(color),ctypes.sizeof(color))
            return dict(width=w,height=h,client_width=client.right,client_height=client.bottom,radius=radius,maximized=maximized)


def set_app_identity():
    """Keep the source and frozen app grouped under LumaLink in the taskbar."""
    if sys.platform=='win32':
        shell=ctypes.WinDLL('shell32',use_last_error=True)
        shell.SetCurrentProcessExplicitAppUserModelID.argtypes=[wintypes.LPCWSTR]
        shell.SetCurrentProcessExplicitAppUserModelID.restype=ctypes.c_long
        result=shell.SetCurrentProcessExplicitAppUserModelID('LumaLink.Desktop')
        if result<0:raise OSError(f'SetCurrentProcessExplicitAppUserModelID: {result}')


class CaptureExclusion:
    """Exclude our top-level HWND from capture, without hiding or fading it.

    The HWND is resolved only after WebView2 has created its native form. A
    successful setter is read back, and failures prevent capture from starting.
    """
    def __init__(self,hwnd_provider,user32=None):
        self._hwnd_provider=hwnd_provider
        self._user32=user32 or ctypes.WinDLL('user32',use_last_error=True)
        self._lock=threading.RLock()
        self._hwnd=None
        self._previous=None
        self.enabled=False
        if user32 is None:
            self._user32.SetWindowDisplayAffinity.argtypes=[wintypes.HWND,wintypes.DWORD]
            self._user32.SetWindowDisplayAffinity.restype=wintypes.BOOL
            self._user32.GetWindowDisplayAffinity.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
            self._user32.GetWindowDisplayAffinity.restype=wintypes.BOOL
            self._user32.GetWindowThreadProcessId.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
            self._user32.GetWindowThreadProcessId.restype=wintypes.DWORD

    def _read(self,hwnd):
        value=wintypes.DWORD()
        if not self._user32.GetWindowDisplayAffinity(hwnd,ctypes.byref(value)):
            raise ctypes.WinError(ctypes.get_last_error())
        return value.value

    def enable(self):
        with self._lock:
            if sys.platform!='win32' or sys.getwindowsversion().build<19041:
                raise RuntimeError('Исключение окна из захвата требует Windows 10 2004 или новее.')
            hwnd=int(self._hwnd_provider())
            if not hwnd:raise RuntimeError('Окно LumaLink ещё не готово к захвату.')
            pid=wintypes.DWORD()
            self._user32.GetWindowThreadProcessId(hwnd,ctypes.byref(pid))
            if pid.value!=os.getpid():raise RuntimeError('Можно исключать только собственное окно LumaLink.')
            if self.enabled and hwnd==self._hwnd:
                if self._read(hwnd)==WDA_EXCLUDEFROMCAPTURE:return
            previous=self._read(hwnd)
            if not self._user32.SetWindowDisplayAffinity(hwnd,WDA_EXCLUDEFROMCAPTURE):
                raise RuntimeError('Windows не смогла исключить окно LumaLink из захвата: '+str(ctypes.WinError(ctypes.get_last_error())))
            if self._read(hwnd)!=WDA_EXCLUDEFROMCAPTURE:
                self._user32.SetWindowDisplayAffinity(hwnd,previous)
                raise RuntimeError('Windows не подтвердила исключение окна. Захват не запущен.')
            self._hwnd=hwnd;self._previous=previous;self.enabled=True
            # Commit the compositor change before the engine is allowed to sample.
            ctypes.WinDLL('dwmapi').DwmFlush()

    def disable(self):
        with self._lock:
            if not self.enabled:return
            if not self._user32.SetWindowDisplayAffinity(self._hwnd,self._previous):
                raise ctypes.WinError(ctypes.get_last_error())
            self.enabled=False;self._hwnd=None;self._previous=None
