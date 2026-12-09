"""Small Windows-only helpers (ctypes).  On any other OS every function is a harmless no-op,
so the rest of the app can import this module unconditionally."""
import ctypes
import os
import sys

IS_WIN = sys.platform == "win32"

# window classes that are part of the shell and never something to perch on
_SKIP_CLASSES = {
    "Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "NotifyIconOverflowWindow",
    "TopLevelWindowForOverflowXamlIsland", "XamlExplorerHostIslandWindow", "Windows.UI.Core.CoreWindow",
}
_DESKTOP_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"}

if IS_WIN:
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    try:
        dwmapi = ctypes.windll.dwmapi
    except OSError:  # pragma: no cover
        dwmapi = None

    _H = wintypes.HWND
    user32.IsWindowVisible.argtypes = [_H]
    user32.IsIconic.argtypes = [_H]
    user32.IsZoomed.argtypes = [_H]
    user32.GetWindowTextLengthW.argtypes = [_H]
    user32.GetWindowLongW.argtypes = [_H, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.GetClassNameW.argtypes = [_H, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowRect.argtypes = [_H, ctypes.POINTER(wintypes.RECT)]
    user32.GetForegroundWindow.restype = _H
    user32.MonitorFromWindow.argtypes = [_H, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HANDLE
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    user32.SetWindowPos.argtypes = [_H, _H, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    _WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, _H, wintypes.LPARAM)
    if dwmapi is not None:
        dwmapi.DwmGetWindowAttribute.argtypes = [_H, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]

    class _MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]


def _class_name(hwnd):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _rect(hwnd):
    """Visible bounds (without the invisible resize border Windows 10/11 adds)."""
    r = wintypes.RECT()
    ok = False
    if dwmapi is not None:
        ok = dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r)) == 0  # EXTENDED_FRAME_BOUNDS
    if not ok:
        user32.GetWindowRect(hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


def _cloaked(hwnd):
    if dwmapi is None:
        return False
    v = wintypes.DWORD(0)
    dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(v), ctypes.sizeof(v))  # DWMWA_CLOAKED
    return v.value != 0


def list_windows(skip=()):
    """Visible top-level app windows, top of the z-order first.
    Returns [(hwnd, (left, top, right, bottom) in physical pixels, is_maximized)]."""
    if not IS_WIN:
        return []
    skip = set(skip)
    out = []

    def cb(hwnd, _lparam):
        try:
            if hwnd in skip or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return True
            ex = user32.GetWindowLongW(hwnd, -20)                 # GWL_EXSTYLE
            if (ex & 0x80) and not (ex & 0x40000):                 # TOOLWINDOW (unless APPWINDOW)
                return True
            if ex & 0x08000000:                                    # NOACTIVATE (overlays, our own cat)
                return True
            if user32.GetWindowTextLengthW(hwnd) == 0 or _cloaked(hwnd):
                return True
            if _class_name(hwnd) in _SKIP_CLASSES:
                return True
            l, t, r, b = _rect(hwnd)
            if r - l < 120 or b - t < 60:
                return True
            out.append((int(hwnd), (l, t, r, b), bool(user32.IsZoomed(hwnd))))
        except Exception:
            pass
        return True

    try:
        user32.EnumWindows(_WNDENUMPROC(cb), 0)
    except Exception:
        return []
    return out


def fullscreen_app_active(skip=()):
    """True when a full-screen app (game, video, presentation) is in the foreground."""
    if not IS_WIN:
        return False
    try:
        hwnd = user32.GetForegroundWindow()
        if not hwnd or int(hwnd) in set(skip) or _class_name(hwnd) in _DESKTOP_CLASSES:
            return False
        r = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(r))
        mon = user32.MonitorFromWindow(hwnd, 2)                   # MONITOR_DEFAULTTONEAREST
        mi = _MONITORINFO()
        mi.cbSize = ctypes.sizeof(_MONITORINFO)
        if not user32.GetMonitorInfoW(mon, ctypes.byref(mi)):
            return False
        m = mi.rcMonitor
        return r.left <= m.left and r.top <= m.top and r.right >= m.right and r.bottom >= m.bottom
    except Exception:
        return False


def prepare_overlay(hwnd):
    """Never take focus, never show in Alt-Tab / the taskbar."""
    if not IS_WIN:
        return
    try:
        get = user32.GetWindowLongPtrW
        set_ = user32.SetWindowLongPtrW
        get.argtypes, get.restype = [_H, ctypes.c_int], ctypes.c_ssize_t
        set_.argtypes, set_.restype = [_H, ctypes.c_int, ctypes.c_ssize_t], ctypes.c_ssize_t
        ex = get(hwnd, -20)
        set_(hwnd, -20, ex | 0x08000000 | 0x80)                    # NOACTIVATE | TOOLWINDOW
    except Exception:
        pass


def keep_topmost(hwnd):
    if not IS_WIN:
        return
    try:
        # HWND_TOPMOST = -1; NOSIZE|NOMOVE|NOACTIVATE|SHOWWINDOW-less
        user32.SetWindowPos(hwnd, wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
    except Exception:
        pass


# ------------------------------------------------------------------ start with Windows
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_NAME = "DesktopCat"


def autostart_enabled():
    if not IS_WIN:
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as k:
            winreg.QueryValueEx(k, _RUN_NAME)
        return True
    except OSError:
        return False


def set_autostart(enable):
    if not IS_WIN:
        return
    import winreg
    if getattr(sys, "frozen", False):
        cmd = '"%s"' % sys.executable
    else:
        exe = sys.executable
        pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
        if os.path.exists(pyw):
            exe = pyw
        cmd = '"%s" "%s"' % (exe, os.path.abspath(sys.argv[0]))
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enable:
            winreg.SetValueEx(k, _RUN_NAME, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(k, _RUN_NAME)
            except OSError:
                pass
