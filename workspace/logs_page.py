"""KRT LOGS sidebar page: live view of what KRT / Maya print, with time gaps, filters, copy-for-support."""
import os
import sys
import time
import html
import platform

from ..compat import QtWidgets, QtCore, QtGui

_COL = {"INFO": "#cfcfcf", "WARN": "#ffcc80", "ERROR": "#ef9a9a"}
_SHOW_MAX = 3000


class WorkspaceLogsMixin(object):
    def page_logs(self):
        from ..utils import krt_log
        krt_log.install()
        page = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(page)
        lay.setContentsMargins(20, 15, 20, 15)
        title = QtWidgets.QLabel("<b>KRT LOGS</b>")
        title.setStyleSheet("font-size: 16px; color: #dddddd;")
        lay.addWidget(title)
        hint = QtWidgets.QLabel("What KRT (and Maya) print in the background, with the time gap to the previous line "
                                "(+x.xs - a big gap = something was slow). Errors are always kept. "
                                "Lines are also saved to Documents/KRT_Logs.")
        hint.setStyleSheet("color: #8a8a8a; font-size: 11px;")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        bar = QtWidgets.QHBoxLayout()
        self.log_search = QtWidgets.QLineEdit()
        self.log_search.setPlaceholderText("Filter text...  (several words separated by comma)")
        self.log_level = QtWidgets.QComboBox()
        self.log_level.addItems(["All levels", "Warnings + errors", "Errors only"])
        self.log_krt_only = QtWidgets.QCheckBox("KRT only")
        self.log_krt_only.setChecked(True)
        self.log_krt_only.setToolTip("On: only KRT lines and errors. Off: everything Maya prints.")
        self.log_scroll = QtWidgets.QCheckBox("Auto-scroll")
        self.log_scroll.setChecked(True)
        self.log_pause = QtWidgets.QCheckBox("Pause")
        for w in (self.log_search,):
            bar.addWidget(w, 1)
        for w in (self.log_level, self.log_krt_only, self.log_scroll, self.log_pause):
            bar.addWidget(w)
        lay.addLayout(bar)

        bar2 = QtWidgets.QHBoxLayout()
        btns = (("Copy shown", "Copy every line currently shown (with times) to the clipboard", self._logs_copy_shown),
                ("Copy report", "Copy a support report: KRT / Maya / system info, the current file, and the last 400 shown lines - paste it to someone to help fix an issue", self._logs_copy_report),
                ("Save...", "Save the shown lines to a text file", self._logs_save),
                ("Open log folder", "Open Documents/KRT_Logs (daily log files, kept for 14 days)", self._logs_open_folder),
                ("Clear", "Clear the view (the daily file on disk is kept)", self._logs_clear))
        for text, tip, fn in btns:
            b = QtWidgets.QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            bar2.addWidget(b)
        bar2.addStretch(1)
        self.log_status = QtWidgets.QLabel("")
        self.log_status.setStyleSheet("color: #8a8a8a; font-size: 11px;")
        bar2.addWidget(self.log_status)
        lay.addLayout(bar2)

        self.log_view = QtWidgets.QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
        self.log_view.setMaximumBlockCount(_SHOW_MAX + 500)
        f = QtGui.QFont("Consolas")
        f.setStyleHint(QtGui.QFont.Monospace)
        f.setPointSize(9)
        self.log_view.setFont(f)
        self.log_view.setStyleSheet("QPlainTextEdit { background: #1a1a1a; border: 1px solid #333; }")
        lay.addWidget(self.log_view, 1)

        self._log_seq = 0
        self.log_search.textChanged.connect(lambda *_: self._logs_redraw())
        self.log_level.currentIndexChanged.connect(lambda *_: self._logs_redraw())
        self.log_krt_only.toggled.connect(lambda *_: self._logs_redraw())
        self._log_timer = QtCore.QTimer(self)
        self._log_timer.setInterval(600)
        self._log_timer.timeout.connect(self._logs_tick)
        self._log_timer.start()
        self._log_page = page
        self._logs_redraw()
        return page

    # -- filtering / formatting ------------------------------------------------
    def _logs_match(self, e):
        _seq, _ts, level, text, is_krt, _dt = e
        if self.log_krt_only.isChecked() and not is_krt:
            return False
        idx = self.log_level.currentIndex()
        if idx == 1 and level == "INFO":
            return False
        if idx == 2 and level != "ERROR":
            return False
        terms = [t.strip().lower() for t in self.log_search.text().replace(";", ",").split(",") if t.strip()]
        if terms and not any(t in text.lower() for t in terms):
            return False
        return True

    @staticmethod
    def _logs_html(e):
        _seq, ts, level, text, _krt, dt = e
        t = time.strftime("%H:%M:%S", time.localtime(ts)) + (".%03d" % int((ts % 1) * 1000))
        slow = dt >= 1.0
        gap = "<span style='color:%s;%s'>+%5.2fs</span>" % ("#ffb74d" if slow else "#6d6d6d", "font-weight:bold;" if slow else "", dt)
        return ("<span style='color:#6d6d6d'>%s</span>&nbsp;&nbsp;%s&nbsp;&nbsp;<span style='color:%s'>%-5s&nbsp;&nbsp;%s</span>"
                % (t, gap.replace(" ", "&nbsp;"), _COL.get(level, "#cfcfcf"), level, html.escape(text).replace(" ", "&nbsp;")))

    def _logs_redraw(self):
        from ..utils import krt_log
        ents = [e for e in krt_log.entries() if self._logs_match(e)]
        shown = ents[-_SHOW_MAX:]
        self.log_view.setUpdatesEnabled(False)
        self.log_view.clear()
        for e in shown:
            self.log_view.appendHtml(self._logs_html(e))
        self.log_view.setUpdatesEnabled(True)
        self._log_seq = krt_log.last_seq()
        self._logs_update_status(len(shown), len(ents))
        self._logs_scroll_end()

    def _logs_tick(self):
        if getattr(self, "_log_page", None) is None or not self._log_page.isVisible() or self.log_pause.isChecked():
            return
        from ..utils import krt_log
        new = [e for e in krt_log.entries(self._log_seq) if self._logs_match(e)]
        self._log_seq = krt_log.last_seq()
        if not new:
            return
        for e in new:
            self.log_view.appendHtml(self._logs_html(e))
        self._logs_update_status(self.log_view.blockCount(), None)
        self._logs_scroll_end()

    def _logs_scroll_end(self):
        if self.log_scroll.isChecked():
            sb = self.log_view.verticalScrollBar()
            sb.setValue(sb.maximum())

    def _logs_update_status(self, shown, total):
        from ..utils import krt_log
        extra = " (showing the last %d)" % _SHOW_MAX if total and total > shown else ""
        self.log_status.setText("%d lines shown%s  |  %d in memory  |  file: %s" % (
            shown, extra, krt_log.buffer_size(), os.path.basename(krt_log.current_log_file())))

    def _logs_lines(self, limit=None):
        from ..utils import krt_log
        ents = [e for e in krt_log.entries() if self._logs_match(e)]
        if limit:
            ents = ents[-limit:]
        return [krt_log.fmt(e) for e in ents]

    # -- buttons ---------------------------------------------------------------
    def _logs_copy_shown(self):
        lines = self._logs_lines()
        QtWidgets.QApplication.clipboard().setText("\n".join(lines))
        self.log_status.setText("Copied %d lines to the clipboard" % len(lines))

    def _logs_copy_report(self):
        from ..utils import krt_log
        try:
            import maya.cmds as cmds
            maya_v = cmds.about(version=True)
            scene = cmds.file(q=True, sceneName=True) or "(untitled)"
        except Exception:
            maya_v, scene = "?", "?"
        try:
            from .. import __version__ as kv
        except Exception:
            kv = "?"
        head = [
            "KRT SUPPORT REPORT  %s" % time.strftime("%Y-%m-%d %H:%M:%S"),
            "KRT %s | Maya %s | Python %s | %s" % (kv, maya_v, sys.version.split()[0], platform.platform()),
            "Maya scene: %s" % scene,
            "KRT file:   %s" % (getattr(self, "session_path", "") or "(not saved)"),
            "Rig name:   %s" % (self.edit_rig_name.text() if hasattr(self, "edit_rig_name") else "?"),
            "Log filter: %s | level %s | KRT only: %s" % (self.log_search.text() or "-", self.log_level.currentText(), self.log_krt_only.isChecked()),
            "-" * 70,
        ]
        lines = self._logs_lines(limit=400)
        QtWidgets.QApplication.clipboard().setText("\n".join(head + lines))
        self.log_status.setText("Support report copied (%d log lines) - paste it into the chat" % len(lines))

    def _logs_save(self):
        from ..utils import krt_log
        default = os.path.join(krt_log.log_dir(), "krt_log_export_%s.txt" % time.strftime("%Y%m%d_%H%M%S"))
        res = QtWidgets.QFileDialog.getSaveFileName(self, "Save KRT log", default, "Text (*.txt)")
        path = res[0] if isinstance(res, (tuple, list)) else res
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(self._logs_lines()) + "\n")
            self.log_status.setText("Saved: " + path)
        except Exception as e:
            self.log_status.setText("Could not save: %s" % e)

    def _logs_open_folder(self):
        from ..utils import krt_log
        try:
            os.startfile(krt_log.log_dir())
        except Exception:
            pass

    def _logs_clear(self):
        from ..utils import krt_log
        krt_log.clear()
        self._logs_redraw()
