"""Rig & Model Status tab: every asset of a project with its latest model and latest rig.

Folder layout read (nothing is ever written):
    <project root>/<root>/<asset>/publish/workfile/workfileMaster_model/vNN/*.blend   latest model
    <root>/<asset>/publish/rig/rigMain/vNN/*.ma                        latest rig
A rig is RED when the latest model file is newer than the latest rig file (the rig was built on an older
model), GREEN when the rig is at least as new as the model.
"""
import os
import re
import subprocess
import time
from ._shared import *

DEFAULT_STATUS_ROOT = r"P:\kl_assets\KL_ASSETS\assets"      # READ ONLY: server folder, only listed / dated, never written
_MODEL_SUB = ("publish", "workfile", "workfileMaster_model")
# Props / locations / many characters keep their model in workfileModel_lod instead; the newest file of either counts.
_MODEL_SUBS = (_MODEL_SUB,)      # only workfileMaster_model counts as the model (workfileModel_lod is ignored)
_RIG_SUB = ("publish", "rig", "rigMain")
_CC_SUB = ("publish", "workfile", "workfileCc_model")
_CC_EXT = (".ccproject",)
_MODEL_EXT = (".blend",)
_RIG_EXT = (".ma", ".mb")
_RED = "#ef9a9a"
_GREEN = "#a5d6a7"
_GREY = "#9e9e9e"
# Type tag colours (the Type column is highlighted like a tag): characters / props / locations / anything else
_TYPE_COLORS = {"characters": "#4dd0e1", "props": "#ffb74d", "locations": "#ba68c8"}
_TYPE_OTHER = "#90a4ae"


def _latest(base, exts, cutoff=None):
    """-> (path, mtime) of the file with one of `exts` inside the highest vNN folder of `base`
    (<base>/vNN/<file>). Only lists folders and reads dates - nothing is written."""
    vers = []
    try:
        for n in os.listdir(base):
            m = re.match(r"^v(\d+)$", n, re.I)
            if m and os.path.isdir(os.path.join(base, n)):
                vers.append((int(m.group(1)), os.path.join(base, n)))
    except OSError:
        return "", 0.0
    vers.sort(reverse=True)
    for _n, d in vers:                      # highest version first; with a cutoff, the newest one that existed by then
        best, best_t = "", 0.0
        try:
            for n in os.listdir(d):
                if n.lower().endswith(exts):
                    p = os.path.join(d, n)
                    try:
                        t = os.path.getctime(p)
                    except OSError:
                        continue
                    if cutoff is not None and t >= cutoff:
                        continue
                    if t > best_t:
                        best, best_t = p, t
        except OSError:
            pass
        if best:
            return best, best_t
    return "", 0.0


def _ver(path):
    """'v04' from the file name (first _vNN / vNN token); if the name has none, from the vNN folder it sits in."""
    if not path:
        return ""
    m = re.search(r"(?:^|[_\-.])v(\d+)", os.path.basename(path), re.I)
    if m:
        return "v" + m.group(1)
    m = re.match(r"^v(\d+)$", os.path.basename(os.path.dirname(path)), re.I)
    return "v" + m.group(1) if m else ""


def _fmt(t):
    return time.strftime("%d-%m-%Y %H:%M", time.localtime(t)) if t else "-"


def _find_assets(root, rel="", depth=0):
    """Asset folders = folders that contain 'publish'. A folder without it (e.g. parshuramsubassets) is a group:
    look one or two levels deeper. Only lists folders."""
    out = []
    try:
        names = sorted(os.listdir(root), key=str.lower)
    except OSError:
        return out
    for n in names:
        p = os.path.join(root, n)
        if n.startswith(".") or not os.path.isdir(p):
            continue
        r = (rel + "/" + n) if rel else n
        if os.path.isdir(os.path.join(p, "publish")):
            out.append((r, p))
        elif depth < 3:
            out.extend(_find_assets(p, r, depth + 1))
    return out


def scan_project(root, cutoff=None):
    """-> list of dicts, one per asset (also assets inside group folders), sorted by name. Read only."""
    rows = []
    for rel, a in _find_assets(root):
        atype, _, rel = rel.partition("/")        # first folder under assets = type (characters / props / locations ...)
        if not rel:
            continue
        mp, mt = "", 0.0
        subs = _MODEL_SUBS if atype == "characters" else _MODEL_SUBS + (("publish", "workfile", "workfileModel_lod"),)
        for sub in subs:
            p2, t2 = _latest(os.path.join(a, *sub), _MODEL_EXT, cutoff)
            if p2 and t2 >= mt:
                mp, mt = p2, t2
        cp, ct = _latest(os.path.join(a, *_CC_SUB), _CC_EXT, cutoff)
        lod_only = False
        if atype == "characters" and not mp:
            # no master model (a CC file may exist): a model that only exists in workfileModel_lod is still listed, but flagged (wrong place)
            p2, t2 = _latest(os.path.join(a, "publish", "workfile", "workfileModel_lod"), _MODEL_EXT, cutoff)
            if p2:
                mp, mt, lod_only = p2, t2, True
        # Rig = newest .ma/.mb in rigMain/vNN/ OR in a sub-folder of rigMain (e.g. rigMain/rigging/vNNN/*_Rig_built.ma, hero/)
        rp, rt = "", 0.0
        rbase = os.path.join(a, *_RIG_SUB)
        cands = [rbase]
        try:
            cands += [os.path.join(rbase, n) for n in sorted(os.listdir(rbase))
                      if os.path.isdir(os.path.join(rbase, n)) and not re.match(r"^v\d+$", n, re.I)]
        except OSError:
            pass
        for c in cands:
            p2, t2 = _latest(c, _RIG_EXT, cutoff)
            if p2 and t2 >= rt:
                rp, rt = p2, t2
        src_t = max(mt, ct)               # the rig must be at least as new as the newest model / CC file
        if not mp and not cp:
            state = "nomodel"
        elif not rp:
            state = "norig"
        elif rt < src_t:
            state = "old"
        else:
            state = "ok"
        cc_state = "" if not cp else ("old" if (not rp or rt < ct) else "ok")   # CC comes with modeling: red when the rig is older than it
        rows.append({"asset": rel, "type": atype, "model": mp, "model_t": mt, "cc": cp, "cc_t": ct, "cc_state": cc_state,
                     "rig": rp, "rig_t": rt, "state": state, "lod_only": lod_only})
    return rows


class _ClickLabel(QtWidgets.QLabel):
    def __init__(self, text, cb):
        QtWidgets.QLabel.__init__(self, text)
        self._cb = cb
        self.setCursor(QtCore.Qt.PointingHandCursor)

    def mousePressEvent(self, e):
        if e.button() == QtCore.Qt.LeftButton:
            self._cb()
            e.accept()
        else:
            e.ignore()


class _ClickFrame(QtWidgets.QFrame):
    def __init__(self, cb):
        QtWidgets.QFrame.__init__(self)
        self._cb = cb
        self.setCursor(QtCore.Qt.PointingHandCursor)

    def mousePressEvent(self, e):
        if e.button() == QtCore.Qt.LeftButton:
            self._cb()
            e.accept()
        else:
            e.ignore()


class _ClearFilter(QtCore.QObject):
    """A left click on empty space (page background, or empty table area) clears the summary-box isolation."""
    def __init__(self, parent, table, cb):
        QtCore.QObject.__init__(self, parent)
        self._table = table
        self._cb = cb

    def eventFilter(self, obj, ev):
        try:
            if ev.type() == QtCore.QEvent.MouseButtonPress and ev.button() == QtCore.Qt.LeftButton:
                if obj is self._table.viewport() and self._table.indexAt(ev.pos()).isValid():
                    return False
                self._cb()
        except Exception:
            pass
        return False


class WorkspaceStatusMixin(object):

    def page_status(self):
        QT = QtCore.Qt
        w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(w)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(10)

        title = QtWidgets.QLabel("RIG & MODEL STATUS")
        title.setStyleSheet("font-size: 15px; font-weight: bold; color: white; letter-spacing: 1px;")
        lay.addWidget(title)

        bar = QtWidgets.QHBoxLayout()
        bar.addWidget(QtWidgets.QLabel("Project:"))
        self.status_project = QtWidgets.QComboBox()
        self.status_project.setMinimumWidth(240)
        bar.addWidget(self.status_project)
        self.status_search = QtWidgets.QLineEdit()
        self.status_search.setPlaceholderText("Filter assets...  (several names separated by comma)")
        self.status_search.setMinimumWidth(200)
        bar.addWidget(self.status_search)
        self.status_when = QtWidgets.QComboBox()
        for label, key in (("Any date", "all"), ("Today", "today"), ("Yesterday", "yesterday"),
                           ("Last 7 days", "7d"), ("Last 30 days (1 month)", "30d"), ("Between dates...", "custom")):
            self.status_when.addItem(label, key)
        self.status_when.setToolTip("Only show assets whose model, CC or rig file was saved in this period")
        bar.addWidget(self.status_when)
        self.status_from = QtWidgets.QDateEdit(QtCore.QDate.currentDate().addDays(-7))
        self.status_to = QtWidgets.QDateEdit(QtCore.QDate.currentDate())
        for d in (self.status_from, self.status_to):
            d.setCalendarPopup(True)
            d.setDisplayFormat("dd-MM-yyyy")
            d.setVisible(False)
            bar.addWidget(d)
        self.status_asof = QtWidgets.QCheckBox("Status on date")
        self.status_asof.setToolTip("Show only the assets whose model, CC or rig file was created on the chosen day")
        bar.addWidget(self.status_asof)
        self.status_asof_date = QtWidgets.QDateEdit(QtCore.QDate.currentDate())
        self.status_asof_date.setCalendarPopup(True)
        self.status_asof_date.setDisplayFormat("dd-MM-yyyy")
        self.status_asof_date.setVisible(False)
        bar.addWidget(self.status_asof_date)
        bar.addStretch()
        self.status_skip_nomodel = QtWidgets.QCheckBox("Skip empty")
        self.status_skip_nomodel.setToolTip("Ignore assets that have neither a model / CC file nor a rig (empty folders) - they are left out of the list and of every count.")
        bar.addWidget(self.status_skip_nomodel)
        btn_iso = QtWidgets.QPushButton("Isolate selected")
        btn_iso.setToolTip("Show only the rows you selected (click empty space in the list to show all again)")
        btn_iso.setFixedHeight(28)
        bar.addWidget(btn_iso)
        btn_copy = QtWidgets.QPushButton("Copy table")
        btn_copy.setToolTip("Copy every row currently shown (respects filter / sort) as tab-separated text - paste into Excel, chat or mail")
        btn_copy.setFixedHeight(28)
        bar.addWidget(btn_copy)
        btn_sheet = QtWidgets.QPushButton("Google Sheet")
        btn_sheet.setToolTip("Make the tracker sheet (CH / DRAFT 1 / DRAFT 2 / HAIR-CLOTH / Ready for RIG / RIG STATUS ...) from the rows shown, then open Google Sheets to import it")
        btn_sheet.setFixedHeight(28)
        bar.addWidget(btn_sheet)
        btn_check = QtWidgets.QPushButton("Check")
        btn_check.setToolTip("Read only: compare the Model / CC versions in the newest rigMain publish comment (AYON) "
                             "with the versions this table shows. Opens its own window; the table is not changed.")
        btn_check.setFixedHeight(28)
        bar.addWidget(btn_check)
        btn_refresh = QtWidgets.QPushButton("Refresh")
        btn_refresh.setToolTip("Re-scan the project folders now")
        btn_refresh.setFixedHeight(28)
        bar.addWidget(btn_refresh)
        lay.addLayout(bar)

        self._status_sel = None
        self._status_boxes = {}
        cards = QtWidgets.QGridLayout()
        cards.setHorizontalSpacing(8)
        cards.setVerticalSpacing(6)
        self._status_cards = {}
        self._status_types = (("characters", "CHARACTERS", "#4db6ac"), ("props", "PROPS", "#ffb74d"), ("locations", "LOCATIONS", "#ba68c8"))
        heads = (("total", "ASSETS"), ("model", "MODEL"), ("rig", "RIG"), ("ok", "UP TO DATE"),
                 ("old", "RIG OLDER THAN MODEL"), ("missing", "MISSING MODEL / RIG"))
        for r_i, (tkey, tname, tcol) in enumerate(self._status_types):
            tl = _ClickLabel(tname, lambda t=tkey: self._status_pick(t, "total"))
            tl.setFixedWidth(96)
            tl.setAlignment(QtCore.Qt.AlignCenter)
            tl.setStyleSheet("QLabel{color:%s;font-size:11px;font-weight:bold;background:#2b2b2b;border:1px solid %s;border-radius:4px;padding:6px;}"
                             "QLabel:hover{background:#383838;}" % (tcol, tcol))
            tl.setToolTip("Click: show only %s" % tname.lower())
            cards.addWidget(tl, r_i, 0)
            for c_i, (key, cap) in enumerate(heads):
                kind = {"model": "model_done", "rig": "rig_done"}.get(key, key)
                box = _ClickFrame(lambda t=tkey, k=kind: self._status_pick(t, k))
                box.setObjectName("kb")
                bl = QtWidgets.QVBoxLayout(box)
                bl.setContentsMargins(12, 4, 12, 4)
                bl.setSpacing(0)
                c = QtWidgets.QLabel(cap)
                c.setStyleSheet("color:#8a8a8a;font-size:10px;font-weight:bold;border:none;background:transparent;")
                bl.addWidget(c)
                if key in ("model", "rig"):
                    hl = QtWidgets.QHBoxLayout()
                    hl.setSpacing(10)
                    for suffix in ("done", "left"):
                        v = _ClickLabel("-", lambda t=tkey, k=key + "_" + suffix: self._status_pick(t, k))
                        v.setTextFormat(QtCore.Qt.RichText)
                        v.setStyleSheet("color:#dddddd;font-size:13px;border:none;background:transparent;")
                        hl.addWidget(v)
                        self._status_cards[(tkey, key + "_" + suffix)] = v
                    bl.addLayout(hl)
                else:
                    v = QtWidgets.QLabel("-")
                    v.setTextFormat(QtCore.Qt.RichText)
                    v.setStyleSheet("color:#dddddd;font-size:13px;border:none;background:transparent;")
                    bl.addWidget(v)
                    self._status_cards[(tkey, key)] = v
                box.setToolTip("Click: show only these assets in the list.  Click empty space: show all.")
                self._status_boxes[(tkey, key)] = box
                cards.addWidget(box, r_i, c_i + 1)
        self._status_style_boxes()
        cards.setColumnStretch(len(heads) + 1, 1)
        lay.addLayout(cards)

        cols = ["Asset", "Type", "Model version", "Model saved", "CC version", "CC saved", "Rig version", "Rig saved", "Status"]
        self.status_table = QtWidgets.QTableWidget(0, len(cols))
        self.status_table.setHorizontalHeaderLabels(cols)
        self.status_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.status_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.status_table.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)     # Ctrl / Shift: several assets
        self.status_table.verticalHeader().setVisible(False)
        self.status_table.setAlternatingRowColors(False)
        self.status_table.setSortingEnabled(True)
        hh = self.status_table.horizontalHeader()
        hh.setStretchLastSection(True)
        self.status_table.setStyleSheet(
            "QTableWidget { background: #1e1e1e; color: #dddddd; gridline-color: #2d2d2d; border: 1px solid #333; }"
            "QHeaderView::section { background: #2a2a2a; color: #bbbbbb; padding: 6px; border: none;"
            " border-bottom: 1px solid #3a3a3a; }")
        lay.addWidget(self.status_table, 1)

        self.status_table.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.status_table.customContextMenuRequested.connect(self._status_menu)
        self._status_rows = []
        self._status_fill_projects()
        self.status_project.currentIndexChanged.connect(lambda *_: self.status_refresh())
        self.status_search.textChanged.connect(lambda *_: self._status_render())
        self.status_table.cellDoubleClicked.connect(self._status_cell_copy)
        self.status_skip_nomodel.toggled.connect(lambda *_: self._status_render())
        self.status_when.currentIndexChanged.connect(self._status_when_changed)
        self.status_from.dateChanged.connect(lambda *_: self._status_render())
        self.status_to.dateChanged.connect(lambda *_: self._status_render())
        btn_refresh.clicked.connect(lambda *_: self.status_refresh())
        btn_copy.clicked.connect(self._status_copy_all)
        btn_check.clicked.connect(self._status_check_comments)
        btn_iso.clicked.connect(self._status_isolate_selected)
        btn_sheet.clicked.connect(self._status_google_sheet)
        self.status_asof.toggled.connect(self._status_asof_changed)
        self.status_asof_date.dateChanged.connect(lambda *_: self._status_render())
        return w

    # Ã¢â€â‚¬Ã¢â€â‚¬ data Ã¢â€â‚¬Ã¢â€â‚¬
    def _status_fill_projects(self):
        """Project = kl_assets. The dropdown filters by asset TYPE, taken from the folder under assets
        (characters, props, locations ...). 'All types' scans everything."""
        self.status_project.blockSignals(True)
        self.status_project.clear()
        self.status_project.addItem("kl_assets - all types", "")
        try:
            for n in sorted(os.listdir(DEFAULT_STATUS_ROOT), key=str.lower):
                if not n.startswith(".") and os.path.isdir(os.path.join(DEFAULT_STATUS_ROOT, n)):
                    self.status_project.addItem("kl_assets - " + n, n)
        except OSError:
            pass
        self.status_project.blockSignals(False)

    def _status_check_comments(self):
        from ..utils import status_check
        status_check.run_check(self, list(getattr(self, "_status_shown", []) or []), _ver)

    def _status_asof_changed(self, *_):
        self.status_asof_date.setVisible(self.status_asof.isChecked())
        self._status_render()          # no re-scan: the data is already loaded, only the filter changes

    def _status_google_sheet(self):
        """Build the production-tracker sheet (.xlsx) from the rows shown, then open the folder and Google Sheets:
        drag the file onto the Google Sheets page (or File > Import) - the drop-downs and colours come along."""
        from . import status_sheet
        rows = list(getattr(self, "_status_shown", None) or self._status_rows)
        if not rows:
            cmds.warning("[KRT] Nothing to export - the table is empty.")
            return
        proj = re.sub(r"[^A-Za-z0-9_\-]+", "_", self.status_project.currentText()).strip("_") or "project"
        folder = os.path.join(os.path.expanduser("~"), "Documents", "KRT_Status")
        path = os.path.join(folder, "rig_model_status_%s_%s.xlsx" % (proj, time.strftime("%Y%m%d_%H%M")))
        try:
            status_sheet.write_xlsx(path, rows)
        except Exception as e:
            cmds.warning("[KRT] Could not write the sheet: %s" % e)
            return
        try:
            subprocess.Popen('explorer /select,"%s"' % path.replace("/", "\\"))
        except Exception:
            pass
        QtGui.QDesktopServices.openUrl(QtCore.QUrl("https://docs.google.com/spreadsheets/u/0/"))
        try:
            import maya.cmds as _c
            _c.inViewMessage(amg="Sheet saved (%d assets). Drag the file onto Google Sheets, or File > Import > Upload" % len(rows),
                             pos="midCenter", fade=True)
        except Exception:
            pass

    def _status_when_changed(self, *_):
        custom = self.status_when.currentData() == "custom"
        self.status_from.setVisible(custom)
        self.status_to.setVisible(custom)
        self._status_render()

    def _status_period(self):
        """-> (start_ts, end_ts) of the chosen period, or None for any date. Local time, end exclusive."""
        if self.status_asof.isChecked():          # one exact day: files created on that date only
            d = self.status_asof_date.date()
            t0 = time.mktime((d.year(), d.month(), d.day(), 0, 0, 0, 0, 0, -1))
            d2 = d.addDays(1)
            return t0, time.mktime((d2.year(), d2.month(), d2.day(), 0, 0, 0, 0, 0, -1))
        key = self.status_when.currentData()
        if key == "all":
            return None
        today = QtCore.QDate.currentDate()

        def ts(d):
            return time.mktime((d.year(), d.month(), d.day(), 0, 0, 0, 0, 0, -1))
        if key == "today":
            a, b = today, today
        elif key == "yesterday":
            a = b = today.addDays(-1)
        elif key == "7d":
            a, b = today.addDays(-6), today
        elif key == "30d":
            a, b = today.addDays(-29), today
        else:
            a, b = self.status_from.date(), self.status_to.date()
            if a > b:
                a, b = b, a
        return ts(a), ts(b.addDays(1))

    def _status_copy_all(self):
        """Copy the table as currently shown (filter + sort applied) as aligned plain text - readable in a .txt file.
        Asset name, type, model / CC / rig version + date and status only; no file paths."""
        t = self.status_table
        heads = [t.horizontalHeaderItem(c).text() for c in range(t.columnCount())]
        rows = []
        for r in range(t.rowCount()):
            rows.append([t.item(r, c).text() if t.item(r, c) else "" for c in range(t.columnCount())])
        widths = [max([len(heads[c])] + [len(x[c]) for x in rows]) for c in range(len(heads))]

        def line(cells):
            return "  ".join(cells[c].ljust(widths[c]) for c in range(len(cells))).rstrip()
        out = ["RIG & MODEL STATUS - %s - %s" % (self.status_project.currentText(), time.strftime("%d-%m-%Y %H:%M")),
               line(heads), "  ".join("-" * w for w in widths)]
        out += [line(x) for x in rows]
        QtWidgets.QApplication.clipboard().setText("\n".join(out))
        try:
            import maya.cmds as _c
            _c.inViewMessage(amg="Copied %d rows" % len(rows), pos="midCenter", fade=True)
        except Exception:
            pass

    def _status_selected_rows(self, pos=None):
        """The row dicts of every selected table row (the clicked row if it is not part of the selection)."""
        t = self.status_table
        rows = sorted({i.row() for i in t.selectionModel().selectedRows()})
        if pos is not None:
            it = t.itemAt(pos)
            if it is not None and it.row() not in rows:
                rows = [it.row()]
                t.selectRow(it.row())
        out = []
        for ro in rows:
            a_it, t_it = t.item(ro, 0), t.item(ro, 1)
            if a_it is None or t_it is None:
                continue
            r = next((x for x in self._status_rows if x["asset"] == a_it.text() and x["type"] == t_it.text()), None)
            if r:
                out.append(r)
        return out

    def _status_menu(self, pos):
        """Right-click: copy the model / CC / rig path or open its folder - for ALL selected assets at once.
        Read only - nothing is changed."""
        t = self.status_table
        if t.itemAt(pos) is None:
            return
        rs = self._status_selected_rows(pos)
        if not rs:
            return
        suffix = " (%d assets)" % len(rs) if len(rs) > 1 else ""
        menu = QtWidgets.QMenu(self)
        acts = {}
        a_iso = menu.addAction("Isolate selected%s" % suffix)
        a_all = None
        if getattr(self, "_status_iso", None):
            a_all = menu.addAction("Show all (clear isolate)")
        menu.addSeparator()
        for key, name in (("model", "model"), ("cc", "CC"), ("rig", "rig")):
            paths = [r[key] for r in rs if r[key]]
            a = menu.addAction("Copy %s path%s" % (name, suffix))
            a.setEnabled(bool(paths))
            acts[a] = ("copy", paths)
        menu.addSeparator()
        for key, name in (("model", "model"), ("cc", "CC"), ("rig", "rig")):
            folders = []
            for r in rs:
                if r[key]:
                    d = os.path.dirname(r[key])
                    if d not in folders:
                        folders.append(d)
            a = menu.addAction("Open %s folder%s" % (name, suffix))
            a.setEnabled(bool(folders))
            acts[a] = ("open", folders)
        col = t.currentColumn()
        key = {2: "model", 3: "model", 4: "cc", 5: "cc", 6: "rig", 7: "rig"}.get(col, "")
        paths = [r.get(key, "") for r in rs if key and r.get(key, "")]
        a = menu.addAction("Copy this cell's path%s" % suffix)
        a.setEnabled(bool(paths))
        acts[a] = ("copy", paths)
        gp = t.viewport().mapToGlobal(pos)
        try:
            ch = menu.exec(gp)
        except AttributeError:
            ch = menu.exec_(gp)
        if ch is not None and ch is a_iso:
            self._status_isolate_selected()
            return
        if ch is not None and a_all is not None and ch is a_all:
            self._status_clear_sel()
            return
        if ch in acts:
            kind, items = acts[ch]
            if not items:
                return
            if kind == "copy":
                QtWidgets.QApplication.clipboard().setText("\n".join(p.replace("\\", "/") for p in items))
            else:
                if len(items) > 8:
                    ok = QtWidgets.QMessageBox.question(
                        self, "Open folders", "Open %d folders?" % len(items),
                        QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No, QtWidgets.QMessageBox.No)
                    if ok != QtWidgets.QMessageBox.Yes:
                        return
                for d in items:
                    try:
                        os.startfile(d)
                    except Exception:
                        pass

    def _status_cell_copy(self, row, col):
        """Double-click any cell: copy its text to the clipboard."""
        it = self.status_table.item(row, col)
        if it is None:
            return
        txt = it.text().strip()
        QtWidgets.QApplication.clipboard().setText(txt)
        QtWidgets.QToolTip.showText(QtGui.QCursor.pos(), "Copied: " + txt, self.status_table)

    def _status_style_boxes(self):
        sel = getattr(self, "_status_sel", None)
        hit = None
        if sel:
            hit = (sel[0], "model" if sel[1].startswith("model") else "rig" if sel[1].startswith("rig") else sel[1])
        for k, box in self._status_boxes.items():
            if k == hit:
                box.setStyleSheet("QFrame#kb{background:#1f3b38;border:1px solid #2bb5a8;border-radius:4px;}")
            else:
                box.setStyleSheet("QFrame#kb{background:#2b2b2b;border:1px solid #444;border-radius:4px;}"
                                  "QFrame#kb:hover{border:1px solid #888;background:#333;}")

    def _status_pick(self, tkey, kind):
        self._status_sel = (tkey, kind)
        self._status_style_boxes()
        self._status_render()

    def _status_isolate_selected(self):
        """Show only the currently selected table rows (right-click > Isolate selected, or the toolbar button)."""
        rs = self._status_selected_rows()
        if not rs:
            return
        self._status_iso = {(r["asset"], r["type"]) for r in rs}
        self._status_render()

    def _status_clear_sel(self):
        if getattr(self, "_status_sel", None) is not None or getattr(self, "_status_iso", None):
            self._status_sel = None
            self._status_iso = None
            self._status_style_boxes()
            self._status_render()

    def _status_match(self, r):
        iso = getattr(self, "_status_iso", None)
        if iso and (r["asset"], r["type"]) not in iso:
            return False
        sel = getattr(self, "_status_sel", None)
        if not sel:
            return True
        t, k = sel
        if r["type"] != t:
            return False
        has_m = bool(r["model"] or r["cc"])
        return {"total": True, "model_done": has_m, "model_left": not has_m,
                "rig_done": bool(r["rig"]), "rig_left": not r["rig"],
                "ok": r["state"] == "ok", "old": r["state"] == "old",
                "missing": r["state"] in ("norig", "nomodel")}.get(k, True)

    def status_refresh(self):
        cat = self.status_project.currentData() or ""
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            rows = scan_project(DEFAULT_STATUS_ROOT)
            self._status_rows = [r for r in rows if not cat or r["type"] == cat]
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self._status_render()

    def _status_render(self):
        QT = QtCore.Qt
        rows = self._status_rows
        per = self._status_period()
        if per:
            rows = [r for r in rows if any(per[0] <= t < per[1] for t in (r["model_t"], r["cc_t"], r["rig_t"]) if t)]
        if self.status_skip_nomodel.isChecked():
            rows = [r for r in rows if r["model"] or r["cc"] or r["rig"]]
        total = len(rows)
        n_model = sum(1 for r in rows if r["model"] or r["cc"])
        n_rig = sum(1 for r in rows if r["rig"])
        n_ok = sum(1 for r in rows if r["state"] == "ok")
        n_old = sum(1 for r in rows if r["state"] == "old")
        n_missing = sum(1 for r in rows if r["state"] in ("norig", "nomodel"))
        def _c(val, col, tail=""):
            return "<span style='color:%s;font-size:16px;font-weight:bold'>%d</span>%s" % (col, val, tail)
        sub = "<span style='color:#8a8a8a'> %s</span>"
        for tkey, _n, _c0 in self._status_types:
            tr = [r for r in rows if r["type"] == tkey]
            tt = len(tr)
            tm = sum(1 for r in tr if r["model"] or r["cc"])
            trg = sum(1 for r in tr if r["rig"])
            cd = self._status_cards
            cd[(tkey, "total")].setText(_c(tt, "#dddddd"))
            cd[(tkey, "model_done")].setText(_c(tm, _GREEN, sub % "done"))
            cd[(tkey, "model_left")].setText(_c(tt - tm, _RED, sub % "left"))
            cd[(tkey, "rig_done")].setText(_c(trg, _GREEN, sub % "done"))
            cd[(tkey, "rig_left")].setText(_c(tt - trg, _RED, sub % "left"))
            cd[(tkey, "ok")].setText(_c(sum(1 for r in tr if r["state"] == "ok"), _GREEN))
            cd[(tkey, "old")].setText(_c(sum(1 for r in tr if r["state"] == "old"), _RED))
            cd[(tkey, "missing")].setText(_c(sum(1 for r in tr if r["state"] in ("norig", "nomodel")), _GREY))
        if not getattr(self, "_status_clr", None):
            self._status_clr = _ClearFilter(self, self.status_table, self._status_clear_sel)
            self.installEventFilter(self._status_clr)
            self.status_table.viewport().installEventFilter(self._status_clr)

        terms = [t.strip().lower() for t in re.split(r"[,;\n]", self.status_search.text()) if t.strip()]
        shown = [r for r in rows if (not terms or any(t in (r["asset"] + " " + r["type"]).lower() for t in terms))]
        shown = [r for r in shown if self._status_match(r)]
        self._status_shown = shown
        t = self.status_table
        t.setSortingEnabled(False)
        t.setRowCount(len(shown))
        label = {"ok": "Up to date", "old": "Rig older than model", "norig": "No rig", "nomodel": "No model"}
        for i, r in enumerate(shown):
            col = {"ok": _GREEN, "old": _RED, "norig": _RED}.get(r["state"], _GREY)
            tint = QtGui.QColor(col)
            tint.setAlpha(34)
            vals = [r["asset"], r["type"], _ver(r["model"]) or ("-" if not r["model"] else "?"), _fmt(r["model_t"]),
                    _ver(r["cc"]) or ("-" if not r["cc"] else "?"), _fmt(r["cc_t"]),
                    _ver(r["rig"]) or ("-" if not r["rig"] else "?"), _fmt(r["rig_t"]), label[r["state"]]]
            if r.get("lod_only"):
                vals[8] += "  (model only in LOD folder)"
            elif r["state"] == "nomodel" and r["rig"]:
                vals[8] += "  (might be old / downloaded rig)"
            tips = ["", "", r["model"], r["model"], r["cc"], r["cc"], r["rig"], r["rig"], ""]
            cc_col = {"ok": _GREEN, "old": _RED}.get(r["cc_state"], _GREY)
            for c, v in enumerate(vals):
                it = QtWidgets.QTableWidgetItem(v)
                it.setToolTip(tips[c])
                it.setBackground(tint)
                if c == 1:
                    tc = QtGui.QColor(_TYPE_COLORS.get(r["type"].lower(), _TYPE_OTHER))
                    bg = QtGui.QColor(tc)
                    bg.setAlpha(70)
                    it.setBackground(bg)
                    it.setForeground(tc)
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                    it.setTextAlignment(QtCore.Qt.AlignCenter)
                elif c in (2, 3) and r.get("lod_only"):
                    it.setForeground(QtGui.QColor("#ffb74d"))
                    it.setToolTip("Model found only in workfileModel_lod (not in workfileMaster_model):\n" + r["model"])
                elif c in (4, 5):
                    it.setForeground(QtGui.QColor(cc_col))
                elif c == 0 or c >= 6:
                    it.setForeground(QtGui.QColor(col))
                t.setItem(i, c, it)
        t.setSortingEnabled(True)
        t.resizeColumnsToContents()
