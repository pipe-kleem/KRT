# -*- coding: utf-8 -*-
"""
KRT chat - everybody who uses KRT can talk to everybody else (or to one person).

Everything lives on the shared drive, nothing needs a server:

    P:\rigging_team\Pipeline_share\text\krt_chat.dat          one ENCRYPTED message per line (append only)
    P:\rigging_team\Pipeline_share\text\presence\<hash>.dat   encrypted "I am online" heartbeat of every KRT

Nothing in these files is readable (sender, receiver, text and time are all encrypted) - only KRT can
open them. The chat itself is only on the User Profile page of KRT; the notification (top-left corner) shows on any page.

Every open KRT checks the file every few seconds. A new message for you (sent to you or to
Everyone) pops up as a notification in the top-left corner of KRT - whatever page is open.
"""
import os
import json
import time
import getpass
import uuid
import hmac
import base64
import hashlib

from ..compat import QtWidgets, QtCore, QtGui

CHAT_DIR = r"P:\rigging_team\Pipeline_share\text"
CHAT_FILE = "krt_chat.dat"
POLL_MS = 3000            # how often the chat file is checked
BEAT_EVERY = 4            # presence heartbeat every N polls (~12 s)
ONLINE_SECS = 120         # seen within this many seconds = online
HISTORY_LINES = 1500      # only the newest lines are loaded
EVERYONE = "*"
TTL_SECS = 600            # a message nobody has read is removed after 10 minutes (screen AND file)
SEEN_SECS = 60            # once somebody has READ a message it is removed 1 minute later (screen AND file)
PRUNE_EVERY = 20          # polls between clean-ups of the file (~60 s)


_SECRET = b"KRT-chat/Kleem/2026/7f3a91c4-d5e2-4b86-9a0e-3c1d77b2e8f5"
_K_ENC = hashlib.sha256(b"enc|" + _SECRET).digest()
_K_MAC = hashlib.sha256(b"mac|" + _SECRET).digest()


def _stream(nonce, n):
    out, i = b"", 0
    while len(out) < n:
        out += hmac.new(_K_ENC, nonce + i.to_bytes(4, "big"), hashlib.sha256).digest()
        i += 1
    return out[:n]


def seal(obj):
    """dict -> one opaque line (base64 of nonce + encrypted json + MAC)."""
    raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    nonce = os.urandom(12)
    ct = bytes(a ^ b for a, b in zip(raw, _stream(nonce, len(raw))))
    tag = hmac.new(_K_MAC, nonce + ct, hashlib.sha256).digest()[:16]
    return base64.urlsafe_b64encode(nonce + ct + tag)


def unseal(line):
    """opaque line -> dict (None when it is not a valid KRT chat line)."""
    try:
        data = base64.urlsafe_b64decode(line.strip())
        nonce, ct, tag = data[:12], data[12:-16], data[-16:]
        if not hmac.compare_digest(tag, hmac.new(_K_MAC, nonce + ct, hashlib.sha256).digest()[:16]):
            return None
        raw = bytes(a ^ b for a, b in zip(ct, _stream(nonce, len(ct))))
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return None


def my_name():
    for k in ("KRT_CHAT_NAME",):
        if os.environ.get(k):
            return os.environ[k]
    try:
        return getpass.getuser()
    except Exception:
        return os.environ.get("USERNAME", "user")


def _has_cc():
    """This PC has Character Creator + the studio exporter tool (others may ask me for a CC export)."""
    try:
        import glob
        return bool(glob.glob(r"C:\Program Files\Reallusion\Character Creator *\Bin64\CharacterCreator.exe")) and \
            os.path.isfile(os.path.join(os.environ.get("KRT_CC_EXPORTER_TOOL", r"C:\Pipeline\CCExporterTool"), "maya_cc_export.py"))
    except Exception:
        return False


class ChatStore(object):
    def __init__(self, folder=CHAT_DIR):
        self.folder = folder
        self.path = os.path.join(folder, CHAT_FILE)
        self.pres = os.path.join(folder, "presence")
        self.me = my_name()
        self.offset = 0
        self.seen_at = {}          # message id -> time somebody first read it

    def available(self):
        return os.path.isdir(self.folder)

    # ---- messages --------------------------------------------------------
    def load_history(self):
        """Newest HISTORY_LINES messages; remembers the end of the file for poll()."""
        self.offset = 0
        self.seen_at = {}
        if not os.path.isfile(self.path):
            return []
        with open(self.path, "rb") as f:
            data = f.read()
        end = data.rfind(b"\n") + 1            # ignore a half-written last line
        self.offset = end
        lines = data[:end].splitlines()
        msgs = self._ingest(lines)[-HISTORY_LINES:]
        return [m for m in msgs if self.alive(m)]

    def _ingest(self, raws):
        """Decode lines: 'read' receipts update self.seen_at, real messages are returned."""
        out = []
        for x in raws:
            m = unseal(x)
            if not isinstance(m, dict):
                continue
            if m.get("seen"):
                t = float(m.get("t", 0))
                ref = m["seen"]
                if ref not in self.seen_at or t < self.seen_at[ref]:
                    self.seen_at[ref] = t
            elif m.get("text") and m.get("from"):
                out.append(m)
        return out

    def alive(self, m, now=None):
        """False once the message is older than TTL_SECS, or SEEN_SECS after somebody read it."""
        now = now or time.time()
        if now - float(m.get("t", 0)) >= TTL_SECS:
            return False
        r = self.seen_at.get(m.get("id"))
        return r is None or now - r < SEEN_SECS

    def send_receipt(self, ref):
        """Tell everybody this message has been read (starts its 1-minute countdown)."""
        os.makedirs(self.folder, exist_ok=True)
        t = time.time()
        self.seen_at.setdefault(ref, t)
        with open(self.path, "ab") as f:
            f.write(seal({"seen": ref, "t": t, "by": self.me}) + b"\n")

    def poll(self):
        """New messages since the last call ([] when none / drive not reachable)."""
        if not os.path.isfile(self.path):
            return []
        size = os.path.getsize(self.path)
        if size < self.offset:                 # file was cleaned / replaced
            return self.load_history()
        if size == self.offset:
            return []
        with open(self.path, "rb") as f:
            f.seek(self.offset)
            data = f.read()
        end = data.rfind(b"\n") + 1
        if end <= 0:
            return []
        self.offset += end
        return self._ingest(data[:end].splitlines())

    def prune(self):
        """Remove the expired messages (older than TTL_SECS) from the file itself.
        Safe against a message being appended meanwhile: if the file changed while we worked, skip."""
        if not os.path.isfile(self.path):
            return
        size0 = os.path.getsize(self.path)
        with open(self.path, "rb") as f:
            data = f.read(size0)
        end = data.rfind(b"\n") + 1
        now = time.time()
        lines = [x for x in data[:end].split(b"\n") if x.strip()]
        parsed = [(x, unseal(x)) for x in lines]
        for _x, m in parsed:
            if isinstance(m, dict) and m.get("seen"):
                t, ref = float(m.get("t", 0)), m["seen"]
                if ref not in self.seen_at or t < self.seen_at[ref]:
                    self.seen_at[ref] = t
        live_ids, keep = set(), []
        for x, m in parsed:
            if isinstance(m, dict) and m.get("text") and self.alive(m, now):
                live_ids.add(m.get("id"))
        for x, m in parsed:
            if not isinstance(m, dict):
                continue
            if m.get("text") and m.get("id") in live_ids:
                keep.append(x)
            elif m.get("seen") and m["seen"] in live_ids and now - float(m.get("t", 0)) < TTL_SECS:
                keep.append(x)
        if len(keep) == len(lines) and end == size0:
            return                                      # nothing expired
        if os.path.getsize(self.path) != size0:
            return                                      # somebody wrote meanwhile - next time
        tmp = self.path + ".tmp%d" % os.getpid()
        with open(tmp, "wb") as f:
            f.write(b"".join(x + b"\n" for x in keep) + data[end:])
        if os.path.getsize(self.path) != size0:
            os.remove(tmp)
            return
        os.replace(tmp, self.path)
        self.offset = os.path.getsize(self.path)

    @staticmethod
    def _parse(raw):
        m = unseal(raw)
        if isinstance(m, dict) and m.get("text") and m.get("from"):
            return m
        return None

    def send(self, to, text):
        text = (text or "").strip()
        if not text:
            return False
        os.makedirs(self.folder, exist_ok=True)
        msg = {"id": uuid.uuid4().hex[:12], "t": time.time(), "from": self.me, "to": to or EVERYONE, "text": text}
        line = seal(msg) + b"\n"
        with open(self.path, "ab") as f:       # one single write = lines of different users never mix
            f.write(line)
        return True

    # ---- people ----------------------------------------------------------
    def _pres_file(self, user):
        return os.path.join(self.pres, hashlib.sha256(user.encode("utf-8")).hexdigest()[:20] + ".dat")

    def _now_ref(self):
        """'Now' on the SERVER's clock: presence age is judged against my own just-written heartbeat file, so PCs whose
        clocks differ by minutes no longer flicker online/offline for each other. Falls back to the local clock."""
        try:
            fp = self._pres_file(self.me)
            if not os.path.isfile(fp) or time.time() - os.path.getmtime(fp) > 5:
                self.beat()
            return os.path.getmtime(fp)
        except Exception:
            return time.time()

    def beat(self):
        try:
            os.makedirs(self.pres, exist_ok=True)
            with open(self._pres_file(self.me), "wb") as f:
                f.write(seal({"user": self.me, "t": time.time(), "cc": _has_cc()}))
        except Exception:
            pass

    def people_cc(self):
        """{user: (online, has_cc)} - has_cc is True/False, or None when that PC runs a KRT too old (or not restarted since the update) to report it."""
        out = {}
        now = self._now_ref()
        try:
            for fn in os.listdir(self.pres):
                if fn.endswith(".dat"):
                    fp = os.path.join(self.pres, fn)
                    try:
                        with open(fp, "rb") as f:
                            d = unseal(f.read()) or {}
                        t = os.path.getmtime(fp)
                    except Exception:
                        continue
                    if d.get("user"):
                        out[d["user"]] = ((now - t) < ONLINE_SECS, bool(d.get("cc")) if "cc" in d else None)
        except Exception:
            pass
        out.pop(self.me, None)
        return out

    def people(self):
        """{user: online(bool)} - everybody who was ever seen in KRT chat (never includes me)."""
        out = {}
        now = self._now_ref()
        try:
            for fn in os.listdir(self.pres):
                if fn.endswith(".dat"):
                    fp = os.path.join(self.pres, fn)
                    try:
                        with open(fp, "rb") as f:
                            d = unseal(f.read()) or {}
                        t = os.path.getmtime(fp)
                    except Exception:
                        continue
                    if d.get("user"):
                        out[d["user"]] = (now - t) < ONLINE_SECS
        except Exception:
            pass
        out.pop(self.me, None)
        return out


def _fmt_time(t):
    try:
        return time.strftime("%d %b %H:%M", time.localtime(t))
    except Exception:
        return ""


class ChatPanel(QtWidgets.QFrame):
    """Chat inside the KRT window (right side): Everyone + every KRT user on top (green dot = online),
    the conversation below."""

    def __init__(self, ctl, parent=None):
        super(ChatPanel, self).__init__(parent)
        self.ctl = ctl
        self.setFixedSize(290, 300)           # small - it sits next to the notes, not over them
        self.current = EVERYONE
        self.setObjectName("KRT_ChatPanel")
        self.setStyleSheet(
            "QFrame#KRT_ChatPanel{background:#1e1e1e;border-left:1px solid #333;} QListWidget{background:#252526;color:#ddd;border:1px solid #333;font-size:12px;}"
            "QListWidget::item{padding:3px;} QListWidget::item:selected{background:#2bb5a8;color:white;}"
            "QTextBrowser{background:#1b1b1b;color:#ddd;border:1px solid #333;font-size:13px;}"
            "QLineEdit{background:#2d2d30;color:white;border:1px solid #444;padding:7px;font-size:13px;}"
            "QPushButton{background:#2bb5a8;color:white;font-weight:bold;padding:7px 18px;border:none;}")
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        head = QtWidgets.QHBoxLayout()
        lbl = QtWidgets.QLabel("KRT CHAT  -  you are '%s'" % ctl.store.me)
        lbl.setStyleSheet("color:#aaa;font-weight:bold;")
        head.addWidget(lbl)
        head.addStretch()
        self.chk_blink = QtWidgets.QCheckBox("Blink")
        self.chk_blink.setToolTip("Blink the whole KRT window when a message arrives (ON by default)")
        self.chk_blink.setStyleSheet("QCheckBox{color:#ccc;font-size:11px;}")
        self.chk_blink.setChecked(ctl.blink_enabled)
        self.chk_blink.toggled.connect(ctl.set_blink_enabled)
        head.addWidget(self.chk_blink)
        lay.addLayout(head)
        self.users = QtWidgets.QListWidget()
        self.users.setFixedHeight(84)
        self.users.currentItemChanged.connect(self._on_pick)
        lay.addWidget(self.users)
        right = QtWidgets.QVBoxLayout()
        self.title = QtWidgets.QLabel()
        self.title.setStyleSheet("color:#2bb5a8;font-weight:bold;font-size:14px;")
        self.view = QtWidgets.QTextBrowser()
        row = QtWidgets.QHBoxLayout()
        self.edit = QtWidgets.QLineEdit()
        self.edit.setPlaceholderText("Type a message and press Enter ...")
        self.edit.returnPressed.connect(self._send)
        btn = QtWidgets.QPushButton("Send")
        btn.clicked.connect(self._send)
        row.addWidget(self.edit)
        row.addWidget(btn)
        right.addWidget(self.title)
        right.addWidget(self.view, 1)
        right.addLayout(row)
        lay.addLayout(right, 1)
        self.refresh_users()
        self.hide()

    def open_conversation(self, key):
        self.current = key or EVERYONE
        self.refresh_users()
        self.ctl.unread.pop(self.current, None)
        self.ctl.update_badge()
        self.render()
        self.edit.setFocus()

    def refresh_users(self):
        self.users.blockSignals(True)
        self.users.clear()
        entries = [(EVERYONE, "Everyone", None)]
        people = self.ctl.all_people()
        for u in sorted(people, key=lambda x: (not people[x], x.lower())):
            entries.append((u, u, people[u]))
        sel = 0
        for i, (key, label, online) in enumerate(entries):
            n = self.ctl.unread.get(key, 0)
            dot = "" if online is None else ("\u25CF " if online else "\u25CB ")
            it = QtWidgets.QListWidgetItem("%s%s%s" % (dot, label, ("   (%d new)" % n) if n else ""))
            it.setData(QtCore.Qt.UserRole, key)
            if online:
                it.setForeground(QtGui.QColor("#6be675"))
            elif online is False:
                it.setForeground(QtGui.QColor("#888"))
            if n:
                f = it.font(); f.setBold(True); it.setFont(f)
            self.users.addItem(it)
            if key == self.current:
                sel = i
        self.users.setCurrentRow(sel)
        self.users.blockSignals(False)

    def _on_pick(self, item, _prev=None):
        if item is None:
            return
        self.current = item.data(QtCore.Qt.UserRole)
        self.ctl.unread.pop(self.current, None)
        self.ctl.update_badge()
        self.render()

    def _belongs(self, m):
        me = self.ctl.store.me
        if self.current == EVERYONE:
            return m.get("to") == EVERYONE
        return (m.get("from") == me and m.get("to") == self.current) or \
               (m.get("from") == self.current and m.get("to") == me)

    def render(self):
        me = self.ctl.store.me
        self.title.setText("Everyone (all KRT users)" if self.current == EVERYONE else "Private chat with %s" % self.current)
        parts = []
        for m in self.ctl.messages:
            if not self._belongs(m):
                continue
            mine = m.get("from") == me
            col = "#2bb5a8" if mine else "#e0b050"
            txt = (m.get("text") or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br>")
            parts.append("<p style='margin:6px 0;'><span style='color:%s;font-weight:bold;'>%s</span> "
                         "<span style='color:#777;font-size:11px;'>%s</span><br>%s</p>"
                         % (col, "You" if mine else m.get("from"), _fmt_time(m.get("t")), txt))
        self.view.setHtml("".join(parts) or "<p style='color:#777;'>No messages yet.</p>")
        sb = self.view.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _send(self):
        text = self.edit.text().strip()
        if not text:
            return
        try:
            self.ctl.store.send(self.current, text)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self, "KRT Chat", "Could not send - is the shared drive reachable?\n\n%s" % e)
            return
        self.edit.clear()
        self.ctl.poll()          # show it straight away


class _Toast(QtWidgets.QFrame):
    """Small notification in the top-left corner of KRT; click = open that chat."""

    def __init__(self, parent, on_click):
        super(_Toast, self).__init__(parent)
        self._on_click = on_click
        self.key = EVERYONE
        self.setStyleSheet("QFrame{background:#2bb5a8;border-radius:6px;border:1px solid #1d8077;}"
                           "QLabel{color:white;font-size:13px;background:transparent;border:none;}")
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(8, 3, 8, 3)
        self.lbl = QtWidgets.QLabel()
        self.lbl.setStyleSheet("font-size:11px;font-weight:bold;")
        lay.addWidget(self.lbl)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self.hide()

    def pop(self, key, html, ms=6000):
        self.key = key
        self.lbl.setText(html)
        self.adjustSize()
        self.move(8, 40)
        self.show()
        self.raise_()
        self._timer.start(ms)

    def mousePressEvent(self, e):
        self.hide()
        self._on_click(self.key)


def _maya_main_window():
    """The real Maya main window (None outside Maya)."""
    try:
        from maya import OpenMayaUI as omui
        try:
            from shiboken6 import wrapInstance
        except ImportError:
            from shiboken2 import wrapInstance
        ptr = omui.MQtUtil.mainWindow()
        return wrapInstance(int(ptr), QtWidgets.QWidget) if ptr else None
    except Exception:
        return None


class _Blink(QtWidgets.QWidget):
    """Whole-window flash (3 blinks) when a message arrives. Click-through, never blocks the UI."""
    TOTAL_MS = 700
    PULSES = 1
    MAX_ALPHA = 95

    def __init__(self, anchor):
        # a top-level, click-through, translucent window laid over the Maya main window (anchor = topmost parent)
        super(_Blink, self).__init__(anchor, QtCore.Qt.Tool | QtCore.Qt.FramelessWindowHint |
                                     QtCore.Qt.WindowStaysOnTopHint | QtCore.Qt.WindowTransparentForInput)
        self._anchor = anchor
        self.setAttribute(QtCore.Qt.WA_TranslucentBackground, True)
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(QtCore.Qt.WA_ShowWithoutActivating, True)
        self._alpha = 0
        self._t0 = 0.0
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._tick)
        self.hide()

    def _fit(self):
        a = self._anchor
        self.setGeometry(QtCore.QRect(a.mapToGlobal(QtCore.QPoint(0, 0)), a.size()))

    def start(self):
        if self._anchor is None or self._anchor.isMinimized():
            return
        self._fit()
        self._t0 = time.time()
        self.show()
        self.raise_()
        self._timer.start()

    def _tick(self):
        import math
        el = (time.time() - self._t0) * 1000.0
        if el >= self.TOTAL_MS:
            self._timer.stop()
            self.hide()
            return
        ph = (el / self.TOTAL_MS) * self.PULSES            # 0..PULSES
        self._alpha = int(self.MAX_ALPHA * (0.5 - 0.5 * math.cos(2 * math.pi * ph)))
        self._fit()
        self.update()

    def paintEvent(self, e):
        if self._alpha <= 0:
            return
        qp = QtGui.QPainter(self)
        qp.fillRect(self.rect(), QtGui.QColor(43, 181, 168, self._alpha))
        qp.end()


def _flash_taskbar(widget, on):
    """Windows: flash the taskbar button of this window's top-level (orange) until the user brings it forward."""
    try:
        import ctypes
        from ctypes import wintypes

        class FLASHWINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("hwnd", wintypes.HWND), ("dwFlags", wintypes.DWORD),
                        ("uCount", wintypes.UINT), ("dwTimeout", wintypes.DWORD)]
        FLASHW_STOP, FLASHW_TRAY, FLASHW_TIMERNOFG = 0, 2, 12
        info = FLASHWINFO(ctypes.sizeof(FLASHWINFO), int(widget.winId()),
                          (FLASHW_TRAY | FLASHW_TIMERNOFG) if on else FLASHW_STOP, 0, 0)
        ctypes.windll.user32.FlashWindowEx(ctypes.byref(info))
    except Exception:
        pass


def _badged_icon(base, count=1):
    """The given icon with a clearly visible red speech-bubble (3 white dots) in its upper-right corner."""
    S = 64
    pm = base.pixmap(S, S) if base is not None and not base.isNull() else QtGui.QPixmap(S, S)
    if pm.isNull() or pm.width() != S:
        pm = pm.scaled(S, S, QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation) if not pm.isNull() else QtGui.QPixmap(S, S)
    if base is None or base.isNull():
        pm.fill(QtGui.QColor("#2d2d30"))
    qp = QtGui.QPainter(pm)
    qp.setRenderHint(QtGui.QPainter.Antialiasing, True)
    bubble = QtCore.QRectF(20, 0, 43, 33)
    qp.setPen(QtGui.QPen(QtGui.QColor("white"), 3))
    qp.setBrush(QtGui.QColor("#ff3b30"))
    qp.drawRoundedRect(bubble, 9, 9)
    tail = QtGui.QPolygonF([QtCore.QPointF(30, 31), QtCore.QPointF(26, 44), QtCore.QPointF(42, 32)])
    qp.drawPolygon(tail)
    qp.setPen(QtCore.Qt.NoPen)
    qp.setBrush(QtGui.QColor("white"))
    for i in range(3):
        qp.drawEllipse(QtCore.QPointF(30 + i * 11.5, 16.5), 3.4, 3.4)
    qp.end()
    return QtGui.QIcon(pm)


class KrtChat(QtCore.QObject):
    """Owns the chat file polling, the unread counters, the toast and the chat window."""

    def __init__(self, main_window):
        super(KrtChat, self).__init__(main_window)
        self.win = main_window
        self.store = ChatStore()
        self.messages = []
        self._seen = set()
        self._receipted = set()
        self.unread = {}
        self.panel = None
        self.button = None
        self._n = 0
        try:
            self._settings = QtCore.QSettings("Kleem", "KRT")
            v = self._settings.value("chat_blink", True)
            self.blink_enabled = str(v).lower() not in ("false", "0", "")
        except Exception:
            self._settings, self.blink_enabled = None, True
        self.panel = ChatPanel(self, None)       # hosted by the User Profile page (see ChatHost)
        self.toast = _Toast(main_window, self.open)
        top = _maya_main_window()
        if top is None:
            top = main_window
            while top.parentWidget() is not None:      # fallback: topmost parent
                top = top.parentWidget()
        self.maya_win = top
        self.blink = _Blink(top)
        self._alert_on = False
        self._orig_icon = None
        self._orig_title = None
        self._ind_timer = QtCore.QTimer(self)
        self._ind_timer.timeout.connect(self._sync_indicator)
        self._ind_timer.start(700)
        try:
            self.messages = self.store.load_history()
            self._seen = set(m.get("id") for m in self.messages)
            self.store.beat()
        except Exception:
            pass
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(POLL_MS)

    def set_blink_enabled(self, on):
        self.blink_enabled = bool(on)
        try:
            self._settings.setValue("chat_blink", bool(on))
        except Exception:
            pass

    def stop(self):
        try:
            self._ind_timer.stop()
            self.unread = {}
            self._sync_indicator()
            self.timer.stop()
        except Exception:
            pass

    def all_people(self):
        people = dict(self.store.people())
        me = self.store.me
        for m in self.messages:
            for u in (m.get("from"), m.get("to")):
                if u and u != EVERYONE and u != me:
                    people.setdefault(u, False)
        return people

    def update_badge(self):
        try:
            self.panel.refresh_users()
        except Exception:
            pass
        self._sync_indicator()

    def _sync_profile_badge(self, n):
        """Red speech-bubble on the User Profile button (left nav bar) of every session while messages are unread."""
        try:
            stack = self.win.session_stack
            for i in range(stack.count()):
                btn = getattr(stack.widget(i), "btn_prof", None)
                if btn is None:
                    continue
                lbl = btn.findChild(QtWidgets.QLabel, "krt_chat_badge")
                if n <= 0:
                    if lbl is not None:
                        lbl.hide()
                    continue
                if lbl is None:
                    lbl = QtWidgets.QLabel(btn)
                    lbl.setObjectName("krt_chat_badge")
                    lbl.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
                    lbl.setStyleSheet("QLabel{background:#ff3b30;color:white;font-size:10px;font-weight:bold;"
                                      "border:2px solid white;border-radius:8px;padding:0 2px;}")
                lbl.setText("\U0001F4AC%d" % n)
                lbl.adjustSize()
                lbl.move(max(0, btn.width() - lbl.width() - 1), 1)
                lbl.show()
                lbl.raise_()
        except Exception:
            pass

    def _sync_indicator(self):
        try:
            self._mark_seen()
        except Exception:
            pass
        """Unread messages (KRT open or not): red speech-bubble on the KRT window icon + '(n) New message' in its
        title. If Maya or KRT is also minimised: the Maya taskbar button flashes. Back to normal once read."""
        try:
            n = sum(self.unread.values())
            self._sync_profile_badge(n)
            minimised = (self.maya_win is not None and self.maya_win.isMinimized()) or \
                self.win.isMinimized() or not self.win.isVisible()
            if n > 0 and not self._alert_on:
                self._alert_on = True
                self._orig_icon = self.win.windowIcon()
                self._orig_title = self.win.windowTitle()
                base = self._orig_icon
                if base is None or base.isNull():
                    base = self.maya_win.windowIcon() if self.maya_win is not None else None
                self.win.setWindowIcon(_badged_icon(base, n))
            if n > 0:
                self.win.setWindowTitle("(%d) New message  |  %s" % (n, self._orig_title))
            elif self._alert_on:
                self._alert_on = False
                if self._orig_icon is not None:
                    self.win.setWindowIcon(self._orig_icon)
                if self._orig_title is not None:
                    self.win.setWindowTitle(self._orig_title)
            want_flash = n > 0 and minimised
            if want_flash != getattr(self, "_flash_on", False) and self.maya_win is not None:
                self._flash_on = want_flash
                _flash_taskbar(self.maya_win, want_flash)
        except Exception:
            pass

    def bring_to_front(self):
        """Click on the small sign: restore KRT and open the chat of the newest unread message."""
        try:
            if self.win.isMinimized():
                self.win.showNormal()
            self.win.show()
            self.win.raise_()
            self.win.activateWindow()
        except Exception:
            pass
        key = next(iter(self.unread), None)
        self.open(key)
    def _cc_poll(self):
        """Somebody asked me for a Character Creator export (needs CC on this PC): ask, then run it in the background."""
        if not _has_cc() or getattr(self, "_cc_busy", None) is not None and not self._cc_busy.done:
            return
        from ..PanelScripts import cc_fbx_export as ccx
        reqs = ccx.pending_requests(self.store.me)
        if not reqs:
            return
        r = reqs[0]
        box = QtWidgets.QMessageBox(self.win)
        box.setWindowTitle("Character Creator request")
        box.setIcon(QtWidgets.QMessageBox.Question)
        box.setText("%s asks you to export a Character Creator project to FBX (with QC videos).\n\n%s\n\n"
                    "Character Creator will open on this PC for a few minutes. Accept?" % (r.get("from"), r.get("cc_file")))
        box.setStandardButtons(QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No)
        if (box.exec() if hasattr(box, "exec") else box.exec_()) == QtWidgets.QMessageBox.Yes:
            self._cc_busy = ccx.accept_request(self.store.me, r)
        else:
            ccx.decline_request(self.store.me, r)

    def poll(self):
        self._n += 1
        if self._n % 2 == 0:
            try:
                self._cc_poll()
            except Exception:
                pass
        try:
            if self._n % BEAT_EVERY == 1:
                self.store.beat()
            if self._n % PRUNE_EVERY == 0:
                self.store.prune()          # expired messages are deleted from the file too
            new = self.store.poll()
        except Exception:
            return                      # drive not reachable right now - try again next time
        # expired messages disappear from the screen as well
        now = time.time()
        old_n = len(self.messages)
        self.messages = [m for m in self.messages if self.store.alive(m, now)]
        expired = len(self.messages) != old_n
        new = [m for m in new
               if m.get("id") not in self._seen and self.store.alive(m, now)]   # file re-read after a clean-up
        if not new:
            if expired and self.panel.isVisible():
                self.panel.render()
            return
        self._seen.update(m.get("id") for m in new)
        me = self.store.me
        self.messages.extend(new)
        self.messages = self.messages[-HISTORY_LINES:]
        for m in new:
            if m.get("from") == me:
                continue
            to = m.get("to")
            if to not in (EVERYONE, me):
                continue                # private message for somebody else
            key = EVERYONE if to == EVERYONE else m.get("from")
            if self.blink_enabled:
                try:
                    self.blink.start()              # the whole KRT window blinks
                except Exception:
                    pass
            watching = (self.panel.isVisible() and self.panel.current == key and
                        self.win.isActiveWindow() and not self.win.isMinimized())
            if not watching:
                self.unread[key] = self.unread.get(key, 0) + 1
                n = sum(self.unread.values())          # no sender, no text - only "there is a message"
                self.toast.pop(key, "\U0001F4AC New message" if n == 1 else "\U0001F4AC %d new messages" % n)
        self.update_badge()
        if self.panel.isVisible():
            self.panel.refresh_users()
            self.panel.render()

    def _mark_seen(self):
        """Messages shown on screen to me (chat page open, KRT active) are reported as READ -> they vanish 1 min later."""
        if not (self.panel.isVisible() and self.win.isActiveWindow() and not self.win.isMinimized()):
            return
        me, cur = self.store.me, self.panel.current
        sent = False
        for m in list(self.messages):
            mid = m.get("id")
            if not mid or mid in self._receipted or m.get("from") == me:
                continue
            if cur == EVERYONE:
                mine = m.get("to") == EVERYONE
            else:
                mine = m.get("from") == cur and m.get("to") == me
            if not mine:
                continue
            self._receipted.add(mid)
            try:
                self.store.send_receipt(mid)
                sent = True
            except Exception:
                self._receipted.discard(mid)        # drive not reachable - try again
        return sent

    def host_panel(self, host):
        """The User Profile page that is on screen takes the (single) chat panel."""
        host.layout().addWidget(self.panel, 0, QtCore.Qt.AlignTop)
        self.panel.show()
        self.panel.open_conversation(self.panel.current)

    def open(self, key=None):
        """Notification click: jump to the User Profile page of the current session and open that chat."""
        if not self.store.available():
            QtWidgets.QMessageBox.information(self.win, "KRT Chat",
                                              "The chat folder is not reachable right now:\n%s" % self.store.folder)
            return
        self.panel.current = key or self.panel.current
        try:
            ws = self.win.session_stack.currentWidget()
            ws.switch_tab(4)                    # User Profile page
        except Exception:
            pass
        self.panel.open_conversation(self.panel.current)


class ChatHost(QtWidgets.QWidget):
    """Placeholder on the User Profile page: whenever the page is shown it takes the chat panel."""

    def __init__(self, main_window, parent=None):
        super(ChatHost, self).__init__(parent)
        QtWidgets.QVBoxLayout(self).setContentsMargins(0, 0, 0, 0)
        self._win = main_window

    def showEvent(self, e):
        super(ChatHost, self).showEvent(e)
        ctl = getattr(self._win, "chat", None)
        if ctl is not None:
            ctl.host_panel(self)
