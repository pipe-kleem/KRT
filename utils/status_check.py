"""Rig & Model Status - 'Check' button.

READ ONLY.  For the assets shown in the status table it reads the Publish Comment of the newest
`rigMain` version in AYON ("Model v06 | CC v004 | Rig Pass 1 - note") and compares the model / CC
versions in it with the Model / CC versions the table shows.  Shown in its own window - the status
table itself is not changed, and nothing is written to AYON or to the server folders.
"""
import re

from ..compat import QtWidgets, QtCore, QtGui

RIG_PRODUCT = "rigMain"
_OK, _BAD, _GREY = "#a5d6a7", "#ef9a9a", "#9e9e9e"


def _num(v):
    m = re.search(r"(\d+)", v or "")
    return int(m.group(1)) if m else None


def parse_comment(comment):
    """'Model v06 | CC v004 | Rig Pass 1 - text' -> (model, cc, rig_pass) as ints / None."""
    comment = comment or ""
    mm = re.search(r"\bModel\s+v(\d+)", comment, re.I)
    cc = re.search(r"\bCC\s+v(\d+)", comment, re.I)
    rp = re.search(r"\bRig\s*Pass\s+(\d+)", comment, re.I)
    return (int(mm.group(1)) if mm else None, int(cc.group(1)) if cc else None,
            int(rp.group(1)) if rp else None)


def _ayon_project():
    import ayon_api
    names = [p["name"] for p in ayon_api.get_projects()]
    for n in names:
        if n.lower() == "kl_assets":
            return n
    for n in names:
        if "kl" in n.lower():
            return n
    raise RuntimeError("No AYON project like 'kl_assets' found. Projects: " + ", ".join(names))


def fetch_comments(rows, ver_fn):
    """-> list of result dicts (one per row that has a rig). Only reads from AYON."""
    import ayon_api
    project = _ayon_project()
    folders = list(ayon_api.get_folders(project, fields=["id", "path", "name"]))
    by_path = {f["path"].lower(): f for f in folders}

    def find_folder(r):
        key = ("/%s/%s" % (r["type"], r["asset"])).lower()
        for p, f in by_path.items():
            if p.endswith(key):
                return f
        leaf = r["asset"].split("/")[-1].lower()
        hits = [f for f in folders if f["name"].lower() == leaf]
        return hits[0] if len(hits) == 1 else None

    todo = []
    for r in rows:
        if r["rig"]:
            todo.append((r, find_folder(r)))
    ids = [f["id"] for _r, f in todo if f]
    prod_of = {}                                    # folder id -> product id
    if ids:
        for p in ayon_api.get_products(project, folder_ids=ids, product_names=[RIG_PRODUCT],
                                       fields=["id", "folderId"]):
            prod_of[p["folderId"]] = p["id"]
    last = {}
    if prod_of:
        try:
            last = ayon_api.get_last_versions(
                project, list(prod_of.values()),
                fields={"id", "version", "productId", "attrib.comment"}) or {}
        except Exception:
            last = ayon_api.get_last_versions(project, list(prod_of.values())) or {}

    out = []
    for r, f in todo:
        d = {"asset": r["asset"], "type": r["type"], "t_model": _num(ver_fn(r["model"])),
             "t_cc": _num(ver_fn(r["cc"])), "c_model": None, "c_cc": None, "pass": None,
             "ayon_ver": None, "comment": "", "result": ""}
        ver = last.get(prod_of.get(f["id"])) if f else None
        if not f or not ver:
            d["result"] = "Not found in AYON"
        else:
            d["ayon_ver"] = ver.get("version")
            d["comment"] = ((ver.get("attrib") or {}).get("comment") or "")
            d["c_model"], d["c_cc"], d["pass"] = parse_comment(d["comment"])
            if d["c_model"] is None and d["c_cc"] is None:
                d["result"] = "No version info in comment"
            else:
                bad = []
                if d["c_model"] is not None and d["t_model"] is not None and d["c_model"] != d["t_model"]:
                    bad.append("Model")
                if (d["c_cc"] or None) != (d["t_cc"] or None) and not (d["c_cc"] is None and d["t_cc"] is None):
                    bad.append("CC")
                d["result"] = "Match" if not bad else (" + ".join(bad) + " differs")
        out.append(d)
    return out


class StatusCheckDialog(QtWidgets.QDialog):
    def __init__(self, results, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Check - rig publish comment vs status table")
        self.resize(1000, 560)
        self._results = results
        lay = QtWidgets.QVBoxLayout(self)
        n_ok = sum(1 for r in results if r["result"] == "Match")
        n_bad = sum(1 for r in results if "differs" in r["result"])
        n_none = len(results) - n_ok - n_bad
        info = QtWidgets.QLabel(
            "Read only. Model / CC version taken from the newest rigMain publish comment in AYON, compared with "
            "what the status table shows.   <b style='color:%s'>%d match</b>   <b style='color:%s'>%d differ</b>"
            "   <b style='color:%s'>%d no info</b>" % (_OK, n_ok, _BAD, n_bad, _GREY, n_none))
        info.setWordWrap(True)
        lay.addWidget(info)
        self.chk = QtWidgets.QCheckBox("Only show differences")
        self.chk.toggled.connect(self._fill)
        lay.addWidget(self.chk)
        cols = ["Asset", "Type", "Table model", "Comment model", "Table CC", "Comment CC", "Rig pass",
                "AYON rig ver", "Result"]
        self.table = QtWidgets.QTableWidget(0, len(cols))
        self.table.setHorizontalHeaderLabels(cols)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setStretchLastSection(True)
        lay.addWidget(self.table, 1)
        self._fill()

    def _fill(self, *_):
        rows = [r for r in self._results if not self.chk.isChecked() or "differs" in r["result"]]
        t = self.table
        t.setSortingEnabled(False)
        t.setRowCount(len(rows))
        v = lambda x: ("v%02d" % x) if x is not None else "-"
        for i, r in enumerate(rows):
            col = _OK if r["result"] == "Match" else (_BAD if "differs" in r["result"] else _GREY)
            vals = [r["asset"], r["type"], v(r["t_model"]), v(r["c_model"]), v(r["t_cc"]), v(r["c_cc"]),
                    str(r["pass"]) if r["pass"] else "-",
                    ("v%02d" % r["ayon_ver"]) if r["ayon_ver"] else "-", r["result"]]
            for c, text in enumerate(vals):
                it = QtWidgets.QTableWidgetItem(text)
                it.setForeground(QtGui.QColor(col))
                it.setToolTip(r["comment"])
                t.setItem(i, c, it)
        t.setSortingEnabled(True)
        t.resizeColumnsToContents()


def run_check(parent, rows, ver_fn):
    """Called by the Check button with the rows currently shown in the status table."""
    QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
    try:
        results = fetch_comments(rows, ver_fn)
    except Exception as e:
        QtWidgets.QApplication.restoreOverrideCursor()
        QtWidgets.QMessageBox.warning(parent, "Check", "Could not read AYON:\n%s" % e)
        return
    QtWidgets.QApplication.restoreOverrideCursor()
    dlg = StatusCheckDialog(results, parent)
    dlg.exec() if hasattr(dlg, "exec") else dlg.exec_()
