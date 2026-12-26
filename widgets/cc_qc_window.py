"""Small QC window for the temporary Character Creator face videos (like the Blender wrinkle review).
OK -> the FBX is exported;  Reject / close -> nothing is exported.  The videos are deleted afterwards by the exporter."""
import os

from ..compat import QtWidgets, QtCore, QtGui, HAS_MULTIMEDIA, QMediaPlayer, QVideoWidget, QAudioOutput

_LABELS = {"M": "Male expressions", "F": "Female expressions"}


class CcQcWindow(QtWidgets.QDialog):
    def __init__(self, videos, parent=None):
        super(CcQcWindow, self).__init__(parent)
        self.setWindowTitle("CC face QC - temporary render")
        self.setWindowFlags(self.windowFlags() | QtCore.Qt.WindowStaysOnTopHint)
        self.resize(820, 700)
        self.decision = None
        self.videos = list(videos)
        self._player = None
        lay = QtWidgets.QVBoxLayout(self)
        self.lbl = QtWidgets.QLabel("Check the face animation. OK exports the FBX, Reject exports nothing. "
                                    "These videos are temporary and are deleted afterwards.")
        self.lbl.setWordWrap(True)
        lay.addWidget(self.lbl)
        row = QtWidgets.QHBoxLayout()
        self._btns = []
        for i, v in enumerate(self.videos):
            key = os.path.splitext(os.path.basename(v))[0].rsplit("_", 1)[-1]
            b = QtWidgets.QPushButton(_LABELS.get(key, os.path.basename(v)))
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, n=i: self._play(n))
            row.addWidget(b)
            self._btns.append(b)
        row.addStretch()
        lay.addLayout(row)
        if HAS_MULTIMEDIA and QMediaPlayer is not None and QVideoWidget is not None:
            self.video = QVideoWidget()
            self.video.setMinimumSize(640, 480)
            lay.addWidget(self.video, 1)
            self._player = QMediaPlayer(self)
            if QAudioOutput is not None:
                self._audio = QAudioOutput(self)
                self._player.setAudioOutput(self._audio)
            self._player.setVideoOutput(self.video)
            try:
                self._player.setLoops(QMediaPlayer.Loops.Infinite)
            except Exception:
                pass
        else:
            lay.addWidget(QtWidgets.QLabel("This Maya has no video player - use 'Open in player'."), 1)
        bot = QtWidgets.QHBoxLayout()
        self.btn_ext = QtWidgets.QPushButton("Open in player")
        self.btn_ext.clicked.connect(self._open_ext)
        bot.addWidget(self.btn_ext)
        bot.addStretch()
        self.btn_rej = QtWidgets.QPushButton("Reject - close CC")
        self.btn_rej.setStyleSheet("background-color: #a33; color: white; font-weight: bold; padding: 8px 16px;")
        self.btn_rej.clicked.connect(lambda: self._finish("reject"))
        self.btn_ok = QtWidgets.QPushButton("QC OK - Export FBX")
        self.btn_ok.setStyleSheet("background-color: #2e7d32; color: white; font-weight: bold; padding: 8px 16px;")
        self.btn_ok.clicked.connect(lambda: self._finish("ok"))
        bot.addWidget(self.btn_rej)
        bot.addWidget(self.btn_ok)
        lay.addLayout(bot)
        self._cur = 0
        if self.videos:
            self._play(0)

    def _play(self, n):
        self._cur = n
        for i, b in enumerate(self._btns):
            b.setChecked(i == n)
        if self._player is not None:
            self._player.setSource(QtCore.QUrl.fromLocalFile(self.videos[n]))
            self._player.play()

    def _open_ext(self):
        if self.videos:
            try:
                os.startfile(self.videos[self._cur])
            except Exception:
                pass

    def _release(self):
        if self._player is not None:
            try:
                self._player.stop()
                self._player.setSource(QtCore.QUrl())      # let go of the file so it can be deleted
            except Exception:
                pass

    def _finish(self, decision):
        if self.decision is None:
            self.decision = decision
            self._release()
            self.accept() if decision == "ok" else self.reject()

    def closeEvent(self, e):
        self._finish("reject")                              # closing the window = not approved
        super(CcQcWindow, self).closeEvent(e)
