"""Smoke test for cat_pet.py without a real Qt: a permissive stand-in for PySide6 is injected, and the
real app code is driven through ticks, painting, mouse input, menu actions and window-perching.
It catches typos / logic errors in the shell; it cannot validate real-Qt behaviour.
Run:  python tools/qt_smoke_test.py"""
import math
import os
import sys
import types

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
from PIL import Image  # noqa: E402


# ----------------------------------------------------------------------- permissive stubs
class Any:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, n):
        if n.startswith("__"):
            raise AttributeError(n)
        v = Any()
        self.__dict__[n] = v          # memoised, so enum members compare equal by identity
        return v

    def __call__(self, *a, **k):
        return Any()

    def __or__(self, o):
        return Any()

    __ror__ = __or__

    def __iter__(self):
        return iter(())


class Meta(type):
    def __getattr__(cls, n):
        if n.startswith("__"):
            raise AttributeError(n)
        v = Any()
        setattr(cls, n, v)
        return v


class Stub(metaclass=Meta):
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, n):
        if n.startswith("__"):
            raise AttributeError(n)
        return Any()


class Signal:
    def __init__(self):
        self.slots = []

    def connect(self, f):
        self.slots.append(f)

    def emit(self, *a):
        for f in self.slots:
            f(*a)


class QPointF(Stub):
    def __init__(self, x=0.0, y=0.0):
        self._x, self._y = float(x), float(y)

    def x(self): return self._x
    def y(self): return self._y
    def __sub__(self, o): return QPointF(self._x - o._x, self._y - o._y)
    def manhattanLength(self): return abs(self._x) + abs(self._y)
    def toPoint(self): return self


class QCursor(Stub):
    pos_xy = (800, 400)

    @staticmethod
    def pos():
        return QPointF(*QCursor.pos_xy)


class QTimer(Stub):
    def __init__(self, *a):
        self.timeout = Signal()

    def start(self, ms): pass
    def stop(self): pass


class QLockFile(Stub):
    def tryLock(self, ms=0): return True


class QImage(Stub):
    Format = Any()

    def __init__(self, path=None, size=None):
        self.im = Image.open(path).convert("RGBA") if path else Image.new("RGBA", size or (1, 1))

    def convertToFormat(self, f): return self
    def width(self): return self.im.width
    def height(self): return self.im.height

    def scaled(self, w, h, *a):
        out = QImage(size=(1, 1))
        out.im = self.im.resize((w, h))
        return out

    def mirrored(self, h, v):
        out = QImage(size=(1, 1))
        out.im = self.im.transpose(Image.FLIP_LEFT_RIGHT) if h else self.im
        return out

    def pixelColor(self, x, y):
        a = self.im.getpixel((x, y))[3]
        return types.SimpleNamespace(alpha=lambda: a)


class QPixmap(Stub):
    def __init__(self, *a):
        self.img, self.dpr = QImage(size=(1, 1)), 1.0

    @staticmethod
    def fromImage(img):
        pm = QPixmap()
        pm.img = img
        return pm

    def width(self): return self.img.width()
    def height(self): return self.img.height()
    def devicePixelRatio(self): return self.dpr
    def setDevicePixelRatio(self, d): self.dpr = d
    def toImage(self): return self.img

    def scaled(self, w, h, *a):
        out = QPixmap()
        out.img = self.img.scaled(w, h)
        return out


class Screen:
    def __init__(self, x, y, w, h, taskbar=48, dpr=1.0):
        self._g, self._a, self.dpr = (x, y, w, h), (x, y, w, h - taskbar), dpr

    def _rect(self, t):
        x, y, w, h = t
        return types.SimpleNamespace(left=lambda: x, top=lambda: y, width=lambda: w, height=lambda: h)

    def geometry(self): return self._rect(self._g)
    def availableGeometry(self): return self._rect(self._a)
    def devicePixelRatio(self): return self.dpr


SCREENS = [Screen(0, 0, 1920, 1080)]


class QGuiApplication(Stub):
    @staticmethod
    def screens(): return SCREENS
    @staticmethod
    def primaryScreen(): return SCREENS[0]


class QWidget(Stub):
    moves = 0

    def __init__(self, parent=None, flags=None):
        self._w, self._h, self._vis, self._pos = 100, 100, False, (0, 0)

    def resize(self, w, h): self._w, self._h = w, h
    def width(self): return self._w
    def height(self): return self._h
    def rect(self): return Any()
    def move(self, x, y): self._pos, QWidget.moves = (x, y), QWidget.moves + 1
    def show(self): self._vis = True
    def hide(self): self._vis = False
    def isVisible(self): return self._vis
    def winId(self): return 4242


class QAction(Stub):
    def __init__(self, text="", parent=None):
        self.text, self.triggered, self.toggled, self._checked = text, Signal(), Signal(), False

    def setCheckable(self, v): pass
    def setChecked(self, v): self._checked = v
    def setText(self, t): self.text = t
    def blockSignals(self, v): pass


class QMenu(Stub):
    def __init__(self, *a):
        self.actions, self.popped = [], None

    def addAction(self, a):
        self.actions.append(a)
        return a

    def addMenu(self, name): return QMenu()
    def popup(self, pos): self.popped = pos


class QSystemTrayIcon(Stub):
    def __init__(self, *a):
        self.activated = Signal()


class Painter(Stub):
    drawn = 0

    def __init__(self, *a): pass
    def drawPixmap(self, *a): Painter.drawn += 1


class QApplication(Stub):
    pass


def install_stubs():
    def mod(name, **attrs):
        m = types.ModuleType(name)
        m.__getattr__ = lambda n: type(n, (Stub,), {})
        m.__dict__.update(attrs)
        sys.modules[name] = m
        return m
    qc = mod("PySide6.QtCore", QPointF=QPointF, QTimer=QTimer, QLockFile=QLockFile, Qt=type("Qt", (Stub,), {}))
    qg = mod("PySide6.QtGui", QAction=QAction, QCursor=QCursor, QGuiApplication=QGuiApplication, QImage=QImage,
             QPixmap=QPixmap, QPainter=Painter)
    qw = mod("PySide6.QtWidgets", QWidget=QWidget, QMenu=QMenu, QSystemTrayIcon=QSystemTrayIcon,
             QApplication=QApplication)
    pkg = types.ModuleType("PySide6")
    pkg.QtCore, pkg.QtGui, pkg.QtWidgets = qc, qg, qw
    sys.modules["PySide6"] = pkg


# ----------------------------------------------------------------------- the test
def main():
    install_stubs()
    import time as _time
    clock = [1000.0]
    _time.perf_counter = lambda: clock[0]
    import cat_pet
    import winsys
    cat_pet.SETTINGS = os.path.join(ROOT, "_smoke_settings.json")
    if os.path.exists(cat_pet.SETTINGS):
        os.remove(cat_pet.SETTINGS)

    # fake windows (physical px): a browser, and a smaller window overlapping its right part
    wins = [(101, (1000, 300, 1500, 900), False),     # front window
            (102, (300, 350, 1200, 800), False),      # behind it: its right part is hidden
            (103, (0, 0, 1920, 1032), True)]          # maximised: never a platform
    winsys.list_windows = lambda skip=(): list(wins)
    winsys.fullscreen_app_active = lambda skip=(): False

    app = cat_pet.CatApp(types.SimpleNamespace(quit=lambda: None, ))
    plats = app.brain.platforms
    print("platforms:", [(p.kind, round(p.x0), round(p.x1), round(p.y)) for p in plats])
    assert any(p.kind == "floor" for p in plats)
    w102 = [p for p in plats if p.key == 102]
    assert w102 and all(p.x1 <= 1000 + 1 for p in w102), "occlusion by the front window not applied"
    assert not any(p.key == 103 for p in plats)

    def step(n, paint=True):
        for _ in range(n):
            clock[0] += 0.016
            app.tick()
            if paint:
                app.window.paintEvent(None)

    step(600)                                          # ten seconds: lands, behaves
    assert app.window._pos != (None, None) and QWidget.moves > 0
    assert Painter.drawn > 100

    # mouse: click on the cat, drag it, drop it, double click
    cat = app.brain
    w = app.window
    gp = [QPointF(500, 500)]

    def body_pos():
        """A point in the middle of the cat's current sprite (window coordinates)."""
        pm = app.sprites.get(*cat.sprite)
        return QPointF(w.width() / 2, w.height() - w.PAD_BOT - pm.height() / 3)

    def mouse(pos):
        return types.SimpleNamespace(button=lambda: cat_pet.Qt.MouseButton.LeftButton, position=lambda: pos,
                                     globalPosition=lambda: gp[0], accept=lambda: None, ignore=lambda: None)

    print("hit test on the cat's body:", w._hit(body_pos()), "| in the empty corner:", w._hit(QPointF(2, 2)))
    assert w._hit(body_pos()) and w._hit(QPointF(2, 2)) is False
    ev = mouse(body_pos())
    w.mousePressEvent(ev)
    w.mouseReleaseEvent(ev)
    assert cat.state in ("pet", "startle", "air", "prep", "land") or cat.clicks, cat.state
    step(60)
    ev = mouse(body_pos())
    gp[0] = QPointF(520, 500)
    w.mousePressEvent(ev)
    for i in range(40):
        gp[0] = QPointF(520 + i * 8, 450 - i * 3)
        w.mouseMoveEvent(ev)
        step(1)
    assert cat.state == "drag", cat.state
    w.mouseReleaseEvent(ev)
    step(240)
    assert cat.state != "drag"
    w.mouseDoubleClickEvent(mouse(body_pos()))
    step(120)

    # menu / tray actions
    for a in app.menu.actions:
        if a.text in ("Quit", "Start with Windows", "Hide cat", "Show cat"):
            continue
        (a.toggled if a.toggled.slots else a.triggered).emit(*( [False] if a.toggled.slots else []))
        step(30)
    app._set_scale(1.3)
    step(120)
    app._set_scale(0.45)
    step(120)
    app.show_menu(QPointF(10, 10))
    app._toggle_hidden(); step(5); app._toggle_hidden(); step(5)
    winsys.fullscreen_app_active = lambda skip=(): True
    app.housekeeping(); assert app.auto_hidden and not app.window.isVisible()
    winsys.fullscreen_app_active = lambda skip=(): False
    app.housekeeping(); assert not app.auto_hidden and app.window.isVisible()
    step(300)

    # a long run with a cursor that wanders, to exercise perching + chasing through the shell
    for i in range(60 * 60 * 4):
        if i % 90 == 0:
            QCursor.pos_xy = (200 + (i * 37) % 1500, 300 + (i * 53) % 600)
        clock[0] += 0.016
        app.tick()
        if i % 6 == 0:
            app.window.paintEvent(None)
        if i % 600 == 0 and i:
            wins[0] = (101, (1000 + (i // 600) * 20 % 300, 300, 1500, 900), False)
    print("final state:", cat.state, "at", round(cat.x), round(cat.y))
    os.path.exists(cat_pet.SETTINGS) and os.remove(cat_pet.SETTINGS)
    print("SHELL SMOKE TEST PASSED")


if __name__ == "__main__":
    main()
