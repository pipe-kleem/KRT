"""Publish celebration: colourful confetti over the whole Maya window with a big "Hari Bol" text.

A frameless, transparent, click-through overlay; it removes itself after DURATION ms and never blocks Maya.
"""
import math
import random

from ..compat import QtWidgets, QtCore, QtGui

_ACTIVE = []          # keeps a reference so the overlay is not garbage collected while it plays
_COLORS = ["#ff5252", "#ffb74d", "#ffee58", "#66bb6a", "#26c6da", "#42a5f5", "#ab47bc", "#ec407a", "#ffffff"]


def _maya_window():
    for w in QtWidgets.QApplication.topLevelWidgets():
        if w.objectName() == "MayaWindow":
            return w
    return QtWidgets.QApplication.activeWindow()


class _Confetti(QtWidgets.QWidget):
    DURATION = 10000    # ms

    def __init__(self, target, text):
        flags = (QtCore.Qt.FramelessWindowHint | QtCore.Qt.Tool | QtCore.Qt.WindowStaysOnTopHint
                 | QtCore.Qt.WindowTransparentForInput | QtCore.Qt.NoDropShadowWindowHint)
        QtWidgets.QWidget.__init__(self, None, flags)
        self.setAttribute(QtCore.Qt.WA_TranslucentBackground, True)
        self.setAttribute(QtCore.Qt.WA_ShowWithoutActivating, True)
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
        self._text = text
        geo = target.frameGeometry() if target is not None else QtWidgets.QApplication.primaryScreen().geometry()
        self.setGeometry(geo)
        self._w, self._h = geo.width(), geo.height()
        self._t0 = QtCore.QElapsedTimer()
        self._parts = []
        self._layout_particles()
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        self._t0.start()
        self._timer.start()

    def _layout_particles(self):
        k = max(0.6, min(2.0, self._w * self._h / (1920.0 * 1080.0)))
        for i in range(10):                                                    # rain across the full width, all through
            self._burst(self._w * (i + 0.5) / 10.0, -20, int(60 * k), math.pi, math.pi / 2,
                        (250, 700), width=self._w / 10.0, delay=(0.0, 8.0))
        for fx in (0.0, 1.0):                                                  # cannons from the bottom corners
            for d in (0.0, 1.5, 3.0, 4.5, 6.0, 7.5):
                self._burst(self._w * fx, self._h * 1.02, int(70 * k), 1.1,
                            -math.pi / 2 + (0.6 if fx == 0.0 else -0.6), (1100, 2000), delay=(d, d + 0.2))
        for d in (0.3, 1.6, 2.6, 4.0, 5.5, 7.0):                               # pops over the whole screen
            self._burst(self._w * random.uniform(0.2, 0.8), self._h * random.uniform(0.2, 0.5), int(70 * k),
                        spread=2 * math.pi, direction=0, speed=(300, 900), delay=(d, d + 0.1))

    def _burst(self, x, y, n, spread, direction, speed, width=0.0, delay=(0.0, 0.5)):
        for _ in range(n):
            a = direction + random.uniform(-spread / 2, spread / 2)
            v = random.uniform(*speed)
            self._parts.append({
                "x": x + random.uniform(-width / 2, width / 2), "y": y,
                "vx": math.cos(a) * v,
                "vy": -math.sin(a) * v if direction != math.pi / 2 else abs(math.sin(a)) * v * 0.5,
                "rot": random.uniform(0, 360), "vr": random.uniform(-540, 540),
                "w": random.uniform(8, 16), "h": random.uniform(14, 26),
                "c": QtGui.QColor(random.choice(_COLORS)), "round": random.random() < 0.3,
                "delay": random.uniform(*delay), "sway": random.uniform(0, 6.28),
            })

    def _tick(self):
        if self._t0.elapsed() > self.DURATION:
            self._timer.stop()
            self.hide()
            try:
                _ACTIVE.remove(self)
            except ValueError:
                pass
            self.deleteLater()
        else:
            self.update()

    def paintEvent(self, _e):
        el = self._t0.elapsed()
        if el > self.DURATION:
            return
        t = el / 1000.0
        fade = 1.0 if el < self.DURATION - 700 else max(0.0, (self.DURATION - el) / 700.0)
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing, True)
        g = 900.0
        for q in self._parts:
            tt = t - q["delay"]
            if tt < 0:
                continue
            x = q["x"] + q["vx"] * tt * 0.55 + math.sin(tt * 4 + q["sway"]) * 18
            y = q["y"] + q["vy"] * tt * 0.55 + 0.5 * g * tt * tt * 0.45
            if y > self._h + 40:
                continue
            col = QtGui.QColor(q["c"])
            col.setAlphaF(fade)
            p.save()
            p.translate(x, y)
            p.rotate(q["rot"] + q["vr"] * tt)
            p.setPen(QtCore.Qt.NoPen)
            p.setBrush(col)
            if q["round"]:
                p.drawEllipse(QtCore.QPointF(0, 0), q["w"] / 2, q["w"] / 2)
            else:
                p.drawRect(QtCore.QRectF(-q["w"] / 2, -q["h"] / 2, q["w"], q["h"]))
            p.restore()
        # big text, colour cycling
        a = min(1.0, t / 0.4) * fade
        f = QtGui.QFont("Segoe UI")
        f.setPixelSize(max(60, int(self._h * 0.12)))
        f.setBold(True)
        p.setFont(f)
        r = QtCore.QRectF(0, self._h * 0.35, self._w, self._h * 0.18)
        p.setPen(QtGui.QColor(0, 0, 0, int(160 * a)))
        p.drawText(r.translated(4, 4), QtCore.Qt.AlignCenter, self._text)
        grad_col = QtGui.QColor(_COLORS[int(t * 3) % (len(_COLORS) - 1)])
        grad_col.setAlphaF(a)
        p.setPen(grad_col)
        p.drawText(r, QtCore.Qt.AlignCenter, self._text)
        p.end()

    def closeEvent(self, e):
        try:
            _ACTIVE.remove(self)
        except ValueError:
            pass
        QtWidgets.QWidget.closeEvent(self, e)


def celebrate(text="Hari Bol"):
    """Play the confetti. Never raises."""
    try:
        w = _Confetti(_maya_window(), text)
        _ACTIVE.append(w)
        w.show()
        w.raise_()
    except Exception as e:
        print("[KRT] celebration skipped: %s" % e)


_PATH_WINDOWS = []


def show_published_path(path):
    """Compact card with the published rig path and ONE Copy button. It sits near the bottom of the Maya window, so it never covers the text. Never raises."""
    try:
        parent = _maya_window()
        d = QtWidgets.QDialog(parent)
        d.setWindowTitle("Rig published")
        d.setWindowFlags(QtCore.Qt.Tool | QtCore.Qt.WindowStaysOnTopHint | QtCore.Qt.WindowCloseButtonHint)
        d.setFixedWidth(560)
        d.setStyleSheet(
            "QDialog { background: #232629; }"
            "QLabel#t { color: #e8e8e8; font-size: 14px; font-weight: bold; }"
            "QLabel#p { color: #9ad0c8; background: #181a1c; border: 1px solid #3a3d40; border-radius: 4px; padding: 7px; }"
            "QPushButton { background: #2e7d32; color: white; border: none; border-radius: 4px; padding: 9px; font-weight: bold; }"
            "QPushButton:hover { background: #388e3c; }")
        lay = QtWidgets.QVBoxLayout(d)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)
        title = QtWidgets.QLabel("Rig published - path for the animator")
        title.setObjectName("t")
        lay.addWidget(title)
        lbl = QtWidgets.QLabel(path)
        lbl.setObjectName("p")
        lbl.setWordWrap(True)
        lbl.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        lay.addWidget(lbl)
        btn = QtWidgets.QPushButton("Copy path")
        btn.setCursor(QtCore.Qt.PointingHandCursor)

        def _copy():
            QtWidgets.QApplication.clipboard().setText(path)
            btn.setText("Copied \u2713")
        btn.clicked.connect(_copy)
        lay.addWidget(btn)

        def _show():
            try:
                d.adjustSize()
                g = parent.frameGeometry() if parent is not None else QtWidgets.QApplication.primaryScreen().geometry()
                d.move(g.center().x() - d.width() // 2, g.bottom() - d.height() - int(g.height() * 0.08))
                d.show()
                d.raise_()
            except Exception as e:
                print("[KRT] published-path window skipped: %s" % e)

        _PATH_WINDOWS.append(d)
        d.finished.connect(lambda *_: _PATH_WINDOWS.remove(d) if d in _PATH_WINDOWS else None)
        QtCore.QTimer.singleShot(600, _show)
    except Exception as e:
        print("[KRT] published-path window skipped: %s" % e)
