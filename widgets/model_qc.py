"""Model QC checklist - a read-only list of the things to verify on a model
before starting rig work. Each note has a check box; "Check" confirms that
every note has been ticked."""
from ._shared import *

MODEL_QC_NOTES = [
    "3D Assets Checklist (Rig)",
    "Naming fix (avoid 001, add lod at the end with version)",
    "All CC geo will have value on scale and rotation, but not all custom made geo",
    "Delete these (geo_eyelash_up_lod_2, geo_eyelash_low_lod_2, geo_cc_base_eyeocclusion_lod_2, geo_boxers_lod_2) and ask rigger for updated eye mesh",
    "Never move facial geo",
    "Match mesh count and vertex count from the previous model provided to rig (if any change, tell the rig department)",
    "Always keep the CC rig in \"A\" pose",
    "Keep hide AI mesh in Blender itself",
    "Remove any deformer that multiplies the polycount of a mesh in Blender",
    "Keep eye hair mesh close to the eye, and also the tearline",
    "Keep all AI mesh inside the AI mesh group",
    "Remove \"_v1\" in naming",
    "Run \"Finalise\" to fix all naming",
    "Don't parent one mesh to another mesh",
    "If separating or combining any mesh, tell the rigging department",
    "Top group names correct as per the character name in Ayon",
    "Wrinkle check",
    "Mesh shape name should match the mesh name",
    "Asset name in all meshes",
    "Compare both CC and Blender mesh",
    "PC2 check",
    "Match with concept",
    "Symmetry check",
]
# first entry is the title, the rest are the checkable notes
_TITLE, _NOTES = MODEL_QC_NOTES[0], MODEL_QC_NOTES[1:]


class ModelQCDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Model QC")
        self.setMinimumWidth(560)
        lay = QtWidgets.QVBoxLayout(self)
        title = QtWidgets.QLabel(_TITLE)
        title.setStyleSheet("font-weight: bold; font-size: 14px;")
        lay.addWidget(title)
        hint = QtWidgets.QLabel("Go through every note before starting work on the rig, tick it, then press Check.")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        area = QtWidgets.QScrollArea()
        area.setWidgetResizable(True)
        host = QtWidgets.QWidget()
        form = QtWidgets.QVBoxLayout(host)
        self._boxes = []
        for i, text in enumerate(_NOTES, 1):
            cb = QtWidgets.QCheckBox("{}.  {}".format(i, text))   # read-only text, only the tick changes
            cb.toggled.connect(self._refresh)
            form.addWidget(cb)
            self._boxes.append(cb)
        form.addStretch()
        area.setWidget(host)
        lay.addWidget(area, 1)

        self.lbl = QtWidgets.QLabel()
        lay.addWidget(self.lbl)
        row = QtWidgets.QHBoxLayout()
        row.addStretch()
        self.btn_check = QtWidgets.QPushButton("Check")
        self.btn_check.setStyleSheet("background-color: #3b8f4a; color: white; font-weight: bold; padding: 4px 18px;")
        self.btn_check.clicked.connect(self._on_check)
        row.addWidget(self.btn_check)
        btn_close = QtWidgets.QPushButton("Close")
        btn_close.clicked.connect(self.reject)
        row.addWidget(btn_close)
        lay.addLayout(row)
        self.resize(620, 620)
        self._refresh()

    def _refresh(self, *_):
        done = sum(1 for b in self._boxes if b.isChecked())
        self.lbl.setText("{} / {} checked".format(done, len(self._boxes)))

    def _on_check(self):
        left = [b.text() for b in self._boxes if not b.isChecked()]
        if left:
            QtWidgets.QMessageBox.warning(
                self, "Model QC",
                "{} note(s) not checked yet:\n\n{}".format(len(left), "\n".join(left[:12]) + ("\n..." if len(left) > 12 else "")))
            return
        QtWidgets.QMessageBox.information(self, "Model QC", "All model QC notes checked. Good to start the rig.")
        self.accept()


_OPEN = []      # keeps the window alive; it is NOT modal, so Maya / KRT stay usable while it is open


def show_model_qc(parent=None):
    for d in list(_OPEN):
        try:
            if d.isVisible():
                d.raise_(); d.activateWindow()
                return d
        except Exception:
            pass
        _OPEN.remove(d)
    dlg = ModelQCDialog(parent)
    dlg.setModal(False)
    dlg.setAttribute(QtCore.Qt.WA_DeleteOnClose, True)
    dlg.destroyed.connect(lambda *_: _OPEN.remove(dlg) if dlg in _OPEN else None)
    _OPEN.append(dlg)
    dlg.show()
    return dlg
