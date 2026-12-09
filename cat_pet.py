"""Desktop Cat -- a little calico companion that lives on top of your Windows desktop.

 * transparent, borderless, always on top, never steals focus, no taskbar button
 * walks, runs, jumps, sleeps on the taskbar, stretches, plays with yarn
 * sometimes chases your mouse cursor; reacts when you click / pet / drag it
 * can perch on the title bars of your open windows (switch off in the tray menu)
 * hides itself while a full-screen app (game, video, presentation) is in front

Run:  pythonw cat_pet.py      (or double-click run.bat)
"""
import json
import math
import os
import sys
import tempfile
import time

from PySide6.QtCore import QLockFile, QPointF, Qt, QTimer
from PySide6.QtGui import (QAction, QActionGroup, QColor, QCursor, QFont, QGuiApplication, QIcon, QImage,
                           QPainter, QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

import winsys
from cat_logic import CatBrain, Platform

BASE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
FRAMES_DIR = os.path.join(BASE, "assets", "frames")
SHEET = os.path.join(BASE, "assets", "cat_sprite_sheet.png")
SETTINGS = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "DesktopCat", "settings.json")

SIZES = [("Tiny", 0.45), ("Small", 0.6), ("Medium", 0.75), ("Large", 1.0), ("Huge", 1.3)]
DEFAULTS = {"scale": 0.75, "auto_chase": True, "follow": False, "perch": True}


# --------------------------------------------------------------------------- settings
def load_settings():
    cfg = dict(DEFAULTS)
    try:
        with open(SETTINGS, "r", encoding="utf-8") as fh:
            cfg.update({k: v for k, v in json.load(fh).items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    return cfg


def save_settings(cfg):
    try:
        os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
        with open(SETTINGS, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, indent=1)
    except OSError:
        pass


# --------------------------------------------------------------------------- sprites
def ensure_frames():
    """Frames ship pre-cut.  If they are missing, cut them from the sprite sheet."""
    if os.path.exists(os.path.join(FRAMES_DIR, "manifest.json")):
        return
    sys.path.insert(0, os.path.join(BASE, "tools"))
    import extract_frames  # needs numpy + scipy + Pillow
    extract_frames.main(SHEET, FRAMES_DIR)


class Sprites:
    def __init__(self):
        ensure_frames()
        with open(os.path.join(FRAMES_DIR, "manifest.json"), "r", encoding="utf-8") as fh:
            manifest = json.load(fh)
        self.images = {}
        self.sizes = {}
        for name, info in manifest.items():
            self.images[name] = [
                QImage(os.path.join(FRAMES_DIR, f)).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
                for f in info["frames"]]
            self.sizes[name] = tuple(info["size"])
        self.scale, self.dpr, self.cache = 0.75, 1.0, {}

    def configure(self, scale, dpr):
        self.scale, self.dpr, self.cache = scale, dpr, {}

    def max_size(self):
        """Largest sprite (logical px) at the current scale."""
        return (max(w for w, _ in self.sizes.values()) * self.scale,
                max(h for _, h in self.sizes.values()) * self.scale)

    def get(self, sheet, idx, flip):
        key = (sheet, idx, flip)
        pm = self.cache.get(key)
        if pm is None:
            img = self.images[sheet][idx]
            w = max(1, round(img.width() * self.scale * self.dpr))
            h = max(1, round(img.height() * self.scale * self.dpr))
            img = img.scaled(w, h, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            if flip:
                img = img.mirrored(True, False)
            pm = QPixmap.fromImage(img)
            pm.setDevicePixelRatio(self.dpr)
            self.cache[key] = pm
        return pm

    def icon(self):
        pm = QPixmap.fromImage(self.images["idle"][0]).scaled(
            64, 64, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        return QIcon(pm)


# --------------------------------------------------------------------------- the window
class CatWindow(QWidget):
    PAD_BOT = 6

    def __init__(self, app):
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
                 | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.NoDropShadowWindowHint)
        super().__init__(None, flags)
        self.app = app
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(False)
        self._press = None
        self._dragging = False
        self._last_move = time.perf_counter()
        self._key = None
        self._pos = (None, None)
        self.pad_x = self.pad_top = 0

    def resize_for(self, scale):
        mw, mh = self.app.sprites.max_size()
        self.pad_x = int(80 * scale) + 10
        self.pad_top = max(30, int(130 * scale + 90 - mh))
        self.resize(int(math.ceil(mw)) + 2 * self.pad_x, int(math.ceil(mh)) + self.pad_top + self.PAD_BOT)
        self._key = None

    # position the window so the cat's feet are at (x, y)
    def sync(self):
        cat = self.app.brain
        left = int(round(cat.x - self.width() / 2))
        top = int(round(cat.y - (self.height() - self.PAD_BOT)))
        if (left, top) != self._pos:
            self._pos = (left, top)
            self.move(left, top)
        sheet, idx, flip = cat.sprite
        key = (sheet, idx, flip, int(round(cat.tilt)))
        if key != self._key or cat.particles:
            self._key = key
            self.update()

    # ---------------------------------------------------------------- painting
    def paintEvent(self, _event):
        cat = self.app.brain
        p = QPainter(self)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.fillRect(self.rect(), Qt.GlobalColor.transparent)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        sheet, idx, flip = cat.sprite
        pm = self.app.sprites.get(sheet, idx, flip)
        pw, ph = pm.width() / pm.devicePixelRatio(), pm.height() / pm.devicePixelRatio()
        foot = QPointF(self.width() / 2.0, self.height() - self.PAD_BOT)

        p.save()
        p.translate(foot)
        if abs(cat.tilt) > 0.2:                      # dangle while being carried
            p.translate(0, -ph * 0.8)
            p.rotate(cat.tilt)
            p.translate(0, ph * 0.8)
        p.drawPixmap(QPointF(-pw / 2.0, -ph), pm)
        p.restore()

        for q in cat.particles:
            self._particle(p, q, foot)
        p.end()

    def _particle(self, p, q, foot):
        s = self.app.brain.s
        life = q["age"] / q["life"]
        alpha = int(255 * max(0.0, 1.0 - life ** 2.2))
        x, y = foot.x() + q["x"], foot.y() + q["y"]
        kind = q["kind"]
        if kind == "heart":
            sz = (7 + 4 * q["size"]) * max(0.7, s) * (0.7 + 0.5 * min(1.0, life * 4))
            path = QPainterPath()
            path.moveTo(x, y + sz * 0.9)
            path.cubicTo(x - sz * 1.6, y - sz * 0.2, x - sz * 0.7, y - sz * 1.3, x, y - sz * 0.45)
            path.cubicTo(x + sz * 0.7, y - sz * 1.3, x + sz * 1.6, y - sz * 0.2, x, y + sz * 0.9)
            p.setPen(QPen(QColor(255, 255, 255, alpha), 1.6))
            p.setBrush(QColor(255, 105, 160, alpha))
            p.drawPath(path)
        elif kind == "z":
            size = int((10 + q["age"] * 5) * max(0.8, s * 1.1))
            f = QFont("Segoe UI", size)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor(60, 40, 90, int(alpha * 0.55)))
            p.drawText(QPointF(x + 1.2, y + 1.2), "z" if q["age"] < 1.0 else "Z")
            p.setPen(QColor(215, 200, 255, alpha))
            p.drawText(QPointF(x, y), "z" if q["age"] < 1.0 else "Z")
        elif kind == "spark":
            r = 5 * q["size"] * max(0.8, s)
            path = QPainterPath()
            for i in range(8):
                ang = i * math.pi / 4
                rad = r if i % 2 == 0 else r * 0.35
                pt = QPointF(x + math.cos(ang) * rad, y + math.sin(ang) * rad)
                path.moveTo(pt) if i == 0 else path.lineTo(pt)
            path.closeSubpath()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 236, 140, alpha))
            p.drawPath(path)
        elif kind == "excl":
            for width, col in ((4.2, QColor(70, 45, 60, alpha)), (2.2, QColor(255, 255, 255, alpha))):
                pen = QPen(col, width)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                p.setPen(pen)
                for ang in (-140, -90, -40):
                    a = math.radians(ang)
                    p.drawLine(QPointF(x + math.cos(a) * 9, y + math.sin(a) * 9),
                               QPointF(x + math.cos(a) * 17, y + math.sin(a) * 17))
        elif kind == "dust":
            r = (3 + 5 * life) * q["size"]
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(235, 228, 220, int(alpha * 0.7)))
            p.drawEllipse(QPointF(x, y), r, r)

    # ---------------------------------------------------------------- mouse
    def _hit(self, pos):
        """Only the cat itself reacts to the mouse -- transparent pixels do not."""
        cat = self.app.brain
        pm = self.app.sprites.get(*cat.sprite)
        dpr = pm.devicePixelRatio()
        pw, ph = pm.width() / dpr, pm.height() / dpr
        px = pos.x() - (self.width() / 2.0 - pw / 2.0)
        py = pos.y() - (self.height() - self.PAD_BOT - ph)
        if not (0 <= px < pw and 0 <= py < ph) or abs(cat.tilt) > 0.2:
            return 0 <= px < pw and 0 <= py < ph
        return pm.toImage().pixelColor(int(px * dpr), int(py * dpr)).alpha() > 40

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._hit(e.position()):
            self._press = e.globalPosition()
            self._dragging = False
            self._last_move = time.perf_counter()
            e.accept()
        elif e.button() == Qt.MouseButton.RightButton and self._hit(e.position()):
            self.app.show_menu(e.globalPosition().toPoint())
            e.accept()
        else:
            e.ignore()

    def mouseMoveEvent(self, e):
        if self._press is None:
            return
        gp = e.globalPosition()
        brain = self.app.brain
        if not self._dragging and (gp - self._press).manhattanLength() > 6:
            self._dragging = True
            brain.begin_drag((self._press.x(), self._press.y()))
        if self._dragging:
            now = time.perf_counter()
            brain.drag_to((gp.x(), gp.y()), now - self._last_move)
            self._last_move = now

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._press is not None:
            if self._dragging:
                self.app.brain.end_drag()
            else:
                self.app.brain.click()
            self._press, self._dragging = None, False

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._hit(e.position()):
            self.app.brain.double_click()


# --------------------------------------------------------------------------- the app
class CatApp:
    def __init__(self, qapp):
        self.qapp = qapp
        self.cfg = load_settings()
        self.sprites = Sprites()
        self.dpr = QGuiApplication.primaryScreen().devicePixelRatio()
        self.brain = CatBrain(scale=self.cfg["scale"])
        self.brain.auto_chase = self.cfg["auto_chase"]
        self.brain.follow = self.cfg["follow"]
        self.brain.perch = self.cfg["perch"]

        self.window = CatWindow(self)
        self.sprites.configure(self.cfg["scale"], self.dpr)
        self.window.resize_for(self.cfg["scale"])

        self.user_hidden = False
        self.auto_hidden = False
        self._last = time.perf_counter()
        self._plat_t = 0.0

        self.menu = self._build_menu()
        self.tray = QSystemTrayIcon(self.sprites.icon(), qapp)
        self.tray.setToolTip("Desktop Cat")
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._tray_click)
        self.tray.show()

        self.refresh_platforms()
        self.brain.spawn()
        self.window.sync()
        self.window.show()
        winsys.prepare_overlay(int(self.window.winId()))

        self.timer = QTimer()
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)
        self.slow = QTimer()
        self.slow.timeout.connect(self.housekeeping)
        self.slow.start(1500)
        self.tray.showMessage("Desktop Cat", "Meow! Right-click the cat or this tray icon for options.",
                              QSystemTrayIcon.MessageIcon.NoIcon, 4000)

    # ---------------------------------------------------------------- main loop
    def tick(self):
        now = time.perf_counter()
        dt, self._last = now - self._last, now
        if self.auto_hidden or self.user_hidden:
            return
        if now - self._plat_t > 0.4:
            self.refresh_platforms()
        cur = QCursor.pos()
        self.brain.update(dt, (cur.x(), cur.y()))
        self.window.sync()

    def housekeeping(self):
        """Hide for full-screen apps, and keep the cat above everything else."""
        hwnd = int(self.window.winId())
        fs = winsys.fullscreen_app_active(skip=(hwnd,))
        if fs and not self.auto_hidden:
            self.auto_hidden = True
            self.window.hide()
        elif not fs and self.auto_hidden:
            self.auto_hidden = False
            if not self.user_hidden:
                self.window.show()
                winsys.prepare_overlay(hwnd)
                self._last = time.perf_counter()
        if self.window.isVisible():
            winsys.keep_topmost(hwnd)

    # ---------------------------------------------------------------- the world around the cat
    def refresh_platforms(self):
        self._plat_t = time.perf_counter()
        screens = QGuiApplication.screens()
        floors = []
        for sc in screens:
            g = sc.availableGeometry()
            floors.append([float(g.left()), float(g.left() + g.width()), float(g.top() + g.height() + 1)])
        floors.sort()
        merged = []
        for x0, x1, y in floors:                              # join neighbouring monitors into one long floor
            if merged and abs(merged[-1][2] - y) < 3 and x0 <= merged[-1][1] + 3:
                merged[-1][1] = max(merged[-1][1], x1)
            else:
                merged.append([x0, x1, y])
        plats = [Platform(a, b, y, key=("floor", i), kind="floor") for i, (a, b, y) in enumerate(merged)]

        geos = [sc.geometry() for sc in screens]
        bounds = (min(g.left() for g in geos), min(g.top() for g in geos),
                  max(g.left() + g.width() for g in geos), max(g.top() + g.height() for g in geos))
        if self.cfg["perch"]:
            plats += self._window_platforms(bounds, max(y for _, _, y in merged))
        self.brain.set_platforms(plats, bounds)

    def _window_platforms(self, bounds, floor_y):
        """Top edges of open windows, minus the parts hidden behind windows that are in front."""
        dpr = self.dpr
        hwnd = int(self.window.winId())
        above = []                       # logical rects of windows nearer the top of the z-order
        out = []
        for h, (l, t, r, b), zoomed in winsys.list_windows(skip=(hwnd,))[:14]:
            L, T, R, B = l / dpr, t / dpr, r / dpr, b / dpr
            y = T + 1
            usable = (not zoomed and T > bounds[1] + 90 and y < floor_y - 90 and R > bounds[0] and L < bounds[2])
            if usable:
                segs = [(max(L, bounds[0]), min(R, bounds[2]))]
                for (aL, aT, aR, aB) in above:
                    if aT - 1 <= y <= aB:                       # this window is covering our edge
                        nxt = []
                        for s0, s1 in segs:
                            if aR <= s0 or aL >= s1:
                                nxt.append((s0, s1))
                            else:
                                if aL > s0:
                                    nxt.append((s0, aL))
                                if aR < s1:
                                    nxt.append((aR, s1))
                        segs = nxt
                for s0, s1 in segs:
                    if s1 - s0 >= 150 * self.brain.s + 40:
                        out.append(Platform(s0, s1, y, key=h, kind="window"))
            above.append((L, T, R, B))
        return out

    # ---------------------------------------------------------------- menu / tray
    def _build_menu(self):
        m = QMenu()
        m.setToolTipsVisible(True)
        b = self.brain

        def act(text, fn, checkable=False, checked=False, menu=m):
            a = QAction(text, menu)
            if checkable:
                a.setCheckable(True)
                a.setChecked(checked)
                a.toggled.connect(fn)
            else:
                a.triggered.connect(lambda _=False, f=fn: f())
            menu.addAction(a)
            return a

        act("Pet the cat", lambda: b.command("pet"))
        act("Come here!", lambda: b.command("come"))
        act("Play with yarn", lambda: b.command("play"))
        act("Stretch", lambda: b.command("stretch"))
        act("Take a nap on the taskbar", lambda: b.command("sleep"))
        act("Zoomies!", lambda: b.command("run"))
        act("Jump", lambda: b.command("hop"))
        m.addSeparator()
        self.a_chase = act("Chase my cursor now and then", self._set_chase, True, self.cfg["auto_chase"])
        self.a_follow = act("Always follow my cursor", self._set_follow, True, self.cfg["follow"])
        self.a_perch = act("Walk on top of my windows", self._set_perch, True, self.cfg["perch"])
        size_menu = m.addMenu("Size")
        group = QActionGroup(size_menu)
        group.setExclusive(True)
        for name, val in SIZES:
            a = QAction(name, size_menu)
            a.setCheckable(True)
            a.setChecked(abs(val - self.cfg["scale"]) < 0.01)
            a.triggered.connect(lambda _=False, v=val: self._set_scale(v))
            group.addAction(a)
            size_menu.addAction(a)
        self._size_group = group
        self.a_auto = act("Start with Windows", self._set_autostart, True, winsys.autostart_enabled())
        m.addSeparator()
        self.a_hide = act("Hide cat", self._toggle_hidden)
        act("Quit", self.quit)
        return m

    def show_menu(self, global_pos):
        self.menu.popup(global_pos)

    def _tray_click(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:      # single click on the tray icon: pet it
            if self.user_hidden:
                self._toggle_hidden()
            self.brain.command("come")

    def _set_chase(self, on):
        self.brain.auto_chase = on
        self.cfg["auto_chase"] = on
        save_settings(self.cfg)

    def _set_follow(self, on):
        self.brain.follow = on
        self.cfg["follow"] = on
        save_settings(self.cfg)

    def _set_perch(self, on):
        self.brain.perch = on
        self.cfg["perch"] = on
        save_settings(self.cfg)
        self.refresh_platforms()

    def _set_scale(self, v):
        self.cfg["scale"] = v
        save_settings(self.cfg)
        self.brain.set_scale(v)
        self.sprites.configure(v, self.dpr)
        self.window.resize_for(v)
        self.refresh_platforms()

    def _set_autostart(self, on):
        try:
            winsys.set_autostart(on)
        except OSError:
            self.a_auto.blockSignals(True)
            self.a_auto.setChecked(not on)
            self.a_auto.blockSignals(False)

    def _toggle_hidden(self):
        self.user_hidden = not self.user_hidden
        self.a_hide.setText("Show cat" if self.user_hidden else "Hide cat")
        if self.user_hidden:
            self.window.hide()
        elif not self.auto_hidden:
            self.window.show()
            winsys.prepare_overlay(int(self.window.winId()))
            self._last = time.perf_counter()

    def quit(self):
        self.timer.stop()
        self.slow.stop()
        self.tray.hide()
        self.window.hide()
        self.qapp.quit()


def main():
    qapp = QApplication(sys.argv)
    qapp.setApplicationName("Desktop Cat")
    qapp.setQuitOnLastWindowClosed(False)

    lock = QLockFile(os.path.join(tempfile.gettempdir(), "desktop_cat.lock"))
    lock.setStaleLockTime(15000)
    if not lock.tryLock(150):          # one cat is enough
        return 0

    cat = CatApp(qapp)                 # noqa: F841  (keep a reference alive)
    qapp.setWindowIcon(cat.sprites.icon())
    code = qapp.exec()
    lock.unlock()
    return code


if __name__ == "__main__":
    sys.exit(main())
