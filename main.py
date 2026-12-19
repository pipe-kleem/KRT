"""
KRT (Kleem Rigging Tool) - Procedural Biped/Creature Rig Builder
==================================================================
Owner / Point of Contact:
    Name  : Vishal Nagpal
    Email : vishalnagpal878@gmail.com

Kept here (not in the UI) so anyone who picks up this codebase in the
future knows who owns it and who to reach for context/history/questions.
==================================================================
"""

import maya.cmds as cmds
import os
import re
import time
import traceback
from maya.app.general.mayaMixin import MayaQWidgetBaseMixin
from .compat import QtWidgets, QtCore, QtGui, IS_PYSIDE6
from . import __version__ as KRT_VERSION, __build__ as KRT_BUILD
from .session import SessionManager
from .dialogs import AdvancedSaveDialog
from .workspace import SessionWorkspace, CurrentPageStackedWidget
from .widgets import PBCameraViewWidget
from .utils import log_crash, mark_session_start, mark_session_clean_exit, check_last_session_health
from .utils.file_dialog import file_dialog2   # Stage 65: Qt dialog instead of cmds.fileDialog2

class KRT_Tool(MayaQWidgetBaseMixin, QtWidgets.QDialog):
    def __init__(self, parent=None):
        # Initialize Maya's native workspace mixin layer safely
        super(KRT_Tool, self).__init__(parent=parent)

        # Version in the title: the fastest way to tell whether the copy
        # Maya actually loaded is the one you just installed.
        self.setWindowTitle(f"KRT {KRT_VERSION} | Procedural Builder")
        # Kept low on purpose: with CurrentPageStackedWidget in place, the
        # real practical floor is whichever tab is currently visible (its
        # own layout-computed minimum), not a fixed number here. This is
        # just a sanity floor so the window can never collapse to nothing.
        self.setMinimumSize(700, 500)
        self.resize(1300, 900)
        self.setObjectName("KRT_Window")
        
        self.session = SessionManager()
        self.run_id = time.strftime("%Y%m%d%H%M%S")      # tags every autosave of this run (crash recovery of all open sessions)
        
        self.setup_ui()
        self.apply_style()
        self.create_new_session()

        # Chat (shared file on the pipeline share, notification in the top-left corner)
        try:
            from .utils.krt_chat import KrtChat
            self.chat = KrtChat(self)
        except Exception:
            self.chat = None
            traceback.print_exc()

        # Autosave background heartbeat
        self.autosave_timer = QtCore.QTimer(self)
        self.autosave_timer.timeout.connect(self.trigger_global_autosave)
        self.autosave_timer.start(300000) # 5 minutes

        # Stage 58: log the Python stack whenever the UI freezes > 8 s.
        try:
            from .utils.hang_watch import HangWatch
            self.hang_watch = HangWatch(threshold=8, parent=self)
            self.hang_watch.start()
        except Exception:
            self.hang_watch = None

    def open_changelog(self):
        from .dialogs import ChangelogDialog
        dlg = ChangelogDialog(self)
        dlg.exec() if IS_PYSIDE6 else dlg.exec_()

    def trigger_global_autosave(self):
        for i in range(self.session_stack.count()):
            self.session_stack.widget(i).perform_autosave()

    def on_tab_moved(self, from_index, to_index):
        """Keep session_stack in the same order as the tab bar."""
        ws = self.session_stack.widget(from_index)
        if ws is None:
            return
        self.session_stack.blockSignals(True)
        self.session_stack.removeWidget(ws)
        self.session_stack.insertWidget(to_index, ws)
        self.session_stack.blockSignals(False)
        self.session_stack.setCurrentIndex(self.tab_bar.currentIndex())

    def closeEvent(self, event):
        """Native Qt intercept to kill background timers before C++ deletion."""
        if hasattr(self, 'autosave_timer') and self.autosave_timer.isActive():
            self.autosave_timer.stop()
        if getattr(self, 'hang_watch', None) is not None:
            self.hang_watch.stop()
        if getattr(self, 'chat', None) is not None:
            self.chat.stop()
        try:
            for i in range(self.session_stack.count()):
                bp = getattr(self.session_stack.widget(i), 'browser_page', None)
                if bp is not None:
                    bp.shutdown()
        except Exception:
            pass
        # Maya modelPanels are not Qt children - they outlive this window
        # unless explicitly deleted. See PBCameraViewWidget.stop().
        try:
            PBCameraViewWidget.cleanup_stale_panels()
        except Exception:
            pass
        # Stage 16, request #4: this is what tells the NEXT launch that this
        # one ended normally - see mark_session_start()/check_last_session_health()
        # in utils.py. Only reached on a real close, so a hard crash (Maya
        # itself going down) never gets here to clear the marker.
        mark_session_clean_exit()
        event.accept()

    def setup_ui(self):
        self.layout_main = QtWidgets.QVBoxLayout(self)
        self.layout_main.setContentsMargins(0, 0, 0, 0)
        self.layout_main.setSpacing(0)

        # --- Top Tab Bar ---
        top_bar_widget = QtWidgets.QWidget()
        top_bar_widget.setStyleSheet("background-color: #2d2d30; border-bottom: 1px solid #1e1e1e;")
        top_layout = QtWidgets.QHBoxLayout(top_bar_widget)
        top_layout.setContentsMargins(5, 5, 5, 5)
        
        self.tab_bar = QtWidgets.QTabBar()
        self.tab_bar.setTabsClosable(True)
        self.tab_bar.setExpanding(False)
        # Stage 54: drag tabs to reorder them. The tab bar and the stack of
        # workspaces are separate widgets, so on_tab_moved() moves the
        # matching workspace too - otherwise tab N would show workspace M.
        self.tab_bar.setMovable(True)
        self.tab_bar.tabMoved.connect(self.on_tab_moved)
        self.tab_bar.currentChanged.connect(self.on_tab_changed)
        self.tab_bar.tabCloseRequested.connect(self.close_session)
        
        btn_add = QtWidgets.QPushButton("+")
        btn_add.setFixedSize(25, 25)
        btn_add.setStyleSheet("background-color: transparent; font-weight: bold; color: white;")
        btn_add.clicked.connect(lambda: self.create_new_session())
        
        top_layout.addWidget(self.tab_bar)
        top_layout.addWidget(btn_add)
        top_layout.addStretch() 
        
        # --- Right Aligned Session Controls ---
        self.session_controls_widget = QtWidgets.QWidget()
        sc_layout = QtWidgets.QHBoxLayout(self.session_controls_widget)
        sc_layout.setContentsMargins(0, 0, 0, 0)
        sc_layout.setSpacing(8)
        sc_layout.setAlignment(QtCore.Qt.AlignRight)

        # Stage 54: icon-only buttons (full name in the tooltip) - leaves the
        # top bar's width to the session tabs.
        self.btn_load_json = QtWidgets.QPushButton("📂")
        self.btn_load_json.setToolTip("Load JSON Pipeline (opens the loaded asset's folder; all_Rigs when nothing is loaded)")
        self.btn_load_json.setFixedWidth(34)
        self.btn_load_json.setStyleSheet("background-color: #3e3e42; font-weight: bold; padding: 5px;")
        self.btn_load_json.clicked.connect(self.trigger_browse_pipeline)

        self.btn_reset = QtWidgets.QPushButton("🔄")
        self.btn_reset.setToolTip("Reset Scene & UI")
        self.btn_reset.setFixedWidth(34)
        self.btn_reset.setStyleSheet("background-color: #3e3e42; font-weight: bold; padding: 5px;")
        self.btn_reset.clicked.connect(self.trigger_reset_scene)

        self.btn_save_session = QtWidgets.QPushButton("💾")
        self.btn_save_session.setToolTip("Save Session")
        self.btn_save_session.setFixedWidth(34)
        self.btn_save_session.setStyleSheet("background-color: #2bb5a8; font-weight: bold; color: white; padding: 5px;")
        self.btn_save_session.clicked.connect(self.open_advanced_save_dialog)

        lbl_path = QtWidgets.QLabel(" Current Path:")
        lbl_path.setStyleSheet("color: #ccc; font-weight: bold;")
        self.session_path_field = QtWidgets.QLineEdit()
        self.session_path_field.setToolTip("Edit path and press Enter to Load")
        self.session_path_field.returnPressed.connect(self.load_path_from_field)
        self.session_path_field.setFixedWidth(200)

        self.btn_load_path = QtWidgets.QPushButton("Load")
        self.btn_load_path.setStyleSheet("background-color: #3e3e42; color: white;")
        self.btn_load_path.clicked.connect(self.load_path_from_field)

        self.btn_changelog = QtWidgets.QPushButton("v" + KRT_VERSION)
        self.btn_changelog.setToolTip("Changelog - what changed in each version (build " + KRT_BUILD + ")")
        self.btn_changelog.setStyleSheet("background-color: #3e3e42; color: #2bb5a8; font-weight: bold; padding: 5px;")
        self.btn_changelog.clicked.connect(self.open_changelog)
        sc_layout.addWidget(self.btn_changelog)
        sc_layout.addWidget(self.btn_load_json)
        sc_layout.addWidget(self.btn_reset)
        sc_layout.addWidget(self.btn_save_session)
        sc_layout.addWidget(lbl_path)
        sc_layout.addWidget(self.session_path_field)
        sc_layout.addWidget(self.btn_load_path)

        top_layout.addWidget(self.session_controls_widget)
        self.layout_main.addWidget(top_bar_widget)

        # --- Workspace Stack ---
        self.session_stack = CurrentPageStackedWidget()
        self.layout_main.addWidget(self.session_stack)

    def trigger_browse_pipeline(self):
        curr_ws = self.session_stack.currentWidget()
        if curr_ws: curr_ws.browse_pipeline_json()

    def trigger_reset_scene(self):
        curr_ws = self.session_stack.currentWidget()
        if curr_ws: curr_ws.reset_scene_and_ui()

    def check_startup_health(self):
        """One-shot check run right after the window opens (Stage 16,
        request #4). `self._last_session_health` was captured by run_tool()
        BEFORE this run's own "session active" marker overwrote the
        previous one - see utils.check_last_session_health(). If last time
        looks like it ended badly (an error KRT itself logged, or an
        unclean exit with nothing logged - most likely Maya crashing
        outright), tell the user what's known and offer the most recent
        auto-saved backup to restore from."""
        health = getattr(self, "_last_session_health", None) or {}
        if not health.get("unclean_exit") and not health.get("last_error"):
            return

        lines = []
        if health.get("last_error"):
            # Full traceback always lives in crash_log.txt (well, lived -
            # it's consumed/cleared once read) for anyone who wants the
            # rest of it; the popup itself just needs enough to recognize
            # what happened.
            preview = "\n".join(health["last_error"].splitlines()[:6])
            lines.append("The last time KRT was used, it logged an error:\n\n{}\n".format(preview))
        else:
            lines.append(
                "KRT didn't close normally the last time it was used (no error was "
                "logged before it stopped responding) - this usually means Maya itself "
                "closed unexpectedly, e.g. while building a rig.\n"
            )

        backups, backup_when = self._find_latest_backups()
        backup_path = backups[0] if backups else None
        if backups:
            if len(backups) > 1:
                lines.append("{} sessions were open. Backups from {} are available:\n{}\n\nRestore all {} sessions now?".format(
                    len(backups), backup_when, "\n".join(os.path.basename(p) for p in backups), len(backups)))
            else:
                lines.append("A backup from {} is available:\n{}\n\nRestore it now?".format(backup_when, backups[0]))
            buttons = QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No
        else:
            lines.append("No backup was found to restore.")
            buttons = QtWidgets.QMessageBox.Ok

        box = QtWidgets.QMessageBox(self)
        box.setWindowTitle("KRT - Last Session")
        box.setIcon(QtWidgets.QMessageBox.Warning)
        box.setText("\n".join(lines))
        box.setStandardButtons(buttons)
        result = box.exec() if IS_PYSIDE6 else box.exec_()
        if backups and result == QtWidgets.QMessageBox.Yes:
            first_ws = self.session_stack.currentWidget()
            if first_ws:
                first_ws.load_pipeline_from_file(backups[0])           # the open (empty) tab takes the first session
            for path in backups[1:]:                                    # every other session gets its own tab
                self.create_new_session(load_path=path)
            if len(backups) > 1:
                self.tab_bar.setCurrentIndex(0)

    def _find_latest_backups(self):
        """-> ([paths], when). The newest autosave of EVERY session that was open in the last run, in tab order.
        File names: autosave_<run>_<session>_<tab>_<time>.json. Old-style names (no run id) give just the newest one."""
        rx = re.compile(r"^autosave_(\d{14})_(\d+)_(\d+)_(\d{8}_\d{6})\.json$")
        files = [p for p in self.session.data.get("autosave_files", []) if os.path.isfile(p)]
        if not files:
            return [], None
        newest = files[0]
        m = rx.match(os.path.basename(newest))
        if not m:
            path, when = self._find_latest_backup()
            return ([path] if path else []), when
        run = m.group(1)
        best = {}
        for p in files:                                   # newest first: keep the first per session
            mm = rx.match(os.path.basename(p))
            if mm and mm.group(1) == run and mm.group(2) not in best:
                best[mm.group(2)] = (int(mm.group(3)), p, mm.group(4))
        ordered = sorted(best.values(), key=lambda t: t[0])
        when = "an unknown time"
        try:
            when = time.strftime("%Y-%m-%d %H:%M", time.strptime(max(t[2] for t in ordered), "%Y%m%d_%H%M%S"))
        except Exception:
            pass
        return [t[1] for t in ordered], when

    def _find_latest_backup(self):
        """The most recent auto-saved backup that still exists on disk,
        with a human-readable time for the recovery dialog above.
        Autosaves are written every 5 minutes (session.py's
        SessionManager, via SessionWorkspace.perform_autosave) in the same
        pipeline-JSON format Load JSON Pipeline reads, so restoring one is
        just loading it like any other session file."""
        for path in self.session.data.get("autosave_files", []):
            if os.path.isfile(path):
                m = re.search(r'_(\d{8}_\d{6})\.json$', os.path.basename(path))
                when = "an unknown time"
                if m:
                    try:
                        when = time.strftime("%Y-%m-%d %H:%M", time.strptime(m.group(1), "%Y%m%d_%H%M%S"))
                    except Exception:
                        pass
                return path, when
        return None, None

    def create_new_session(self, load_path=None):
        new_workspace = SessionWorkspace(self)
        self.session_stack.addWidget(new_workspace)
        
        idx = self.tab_bar.addTab("Untitled Session")
        self.tab_bar.setCurrentIndex(idx)
        
        if load_path:
            new_workspace.load_pipeline_from_file(load_path)

    def on_tab_changed(self, index):
        if index >= 0:
            self.session_stack.setCurrentIndex(index)
            ws = self.session_stack.widget(index)
            self.session_path_field.setText(ws.session_path)

            inner_idx = ws.workspace_stack.currentIndex()
            ws.switch_tab(inner_idx) 

    def close_session(self, index):
        if self.tab_bar.count() == 1:
            ws = self.session_stack.widget(0)
            ws.reset_scene_and_ui()
            ws.clear_all_panels()
            ws.create_lod_workspace("LOD0")
            ws.setup_default_panels()
            ws.graph_widget.graph_view.scene.clear()
            ws.set_session_path("", refresh_guide_default=True)
        else:
            ws = self.session_stack.widget(index)
            # Kill this session's embedded Maya viewport before the Qt widget
            # goes - otherwise its modelPanel is orphaned in Maya.
            try:
                view = getattr(ws, "pb_camera_view", None)
                if view is not None:
                    view.stop()
            except Exception:
                pass
            try:
                self.session.remove_autosaves_for(id(ws))
            except Exception:
                pass
            self.session_stack.removeWidget(ws)
            self.tab_bar.removeTab(index)
            ws.deleteLater()

    def browse_session_path(self):
        kwargs = {"fm": 1, "ff": "JSON (*.json)", "caption": "Load Pipeline JSON Session"}
        try:
            ws = self.session_stack.currentWidget()
            start = ws.default_browse_dir() if ws else ""
            if start:
                kwargs["dir"] = start
        except Exception:
            pass
        res = file_dialog2(**kwargs)
        if res:
            self.session_path_field.setText(res[0])
            self.load_path_from_field()

    def load_path_from_field(self):
        path = self.session_path_field.text().strip()
        if os.path.exists(path):
            current_ws = self.session_stack.currentWidget()
            if current_ws:
                current_ws.load_pipeline_from_file(path)
        else:
            cmds.warning("Invalid Path provided.")

    def open_advanced_save_dialog(self):
        current_ws = self.session_stack.currentWidget()
        if not current_ws: return
        dialog = AdvancedSaveDialog(current_ws)
        if IS_PYSIDE6: dialog.exec()
        else: dialog.exec_()

    def refresh_all_session_lists(self):
        for i in range(self.session_stack.count()):
            self.session_stack.widget(i).refresh_session_lists()

    def apply_style(self):
        # Scoped to #KRT_Window and its children so Maya's own theme cannot bleed
        # in and so this sheet never leaks out onto Maya's native UI. Menus,
        # combo boxes, checkboxes and scrollbars are styled explicitly here
        # because those popups otherwise inherit Maya's look and mismatch.
        self.setStyleSheet("""
            QDialog#KRT_Window { background-color: #1e1e1e; color: white; }
            QWidget { color: #e6e6e6; }
            QFrame#SidebarFrame { background-color: #252526; border-right: 1px solid #333; }
            QLineEdit { background: #1e1e1e; border: 1px solid #333; color: white; padding: 6px; font-family: 'Consolas'; }
            QLineEdit:focus { border: 1px solid #2bb5a8; }
            QListWidget { background: #1e1e1e; border: 1px solid #333; padding: 5px; }
            QListWidget::item:selected { background: #14403c; border: 1px solid #2bb5a8; border-radius: 3px; }
            QListWidget#LodList QLineEdit {
                font-family: Arial, Helvetica, sans-serif;
                font-size: 16pt;
                font-weight: normal;
                background: #3e3e42;
                color: white;
                border: 1px solid #2bb5a8;
            }
            QPushButton { background: #333; color: white; padding: 6px; border-radius: 3px; }
            QPushButton:hover { background: #444; }
            QTabBar::tab { background: #333; color: #ccc; padding: 5px 10px; margin-right: 2px; }
            QTabBar::tab:selected { background: #1e1e1e; color: white; border-top: 2px solid #2bb5a8; font-weight: bold; }
            QTabBar::close-button { image: url(); background: transparent; color: #2bb5a8; font-weight: bold; margin: 2px; }
            QTabBar::close-button:hover { background: #555; }
            QMenu { background-color: #252526; color: white; border: 1px solid #2bb5a8; }
            QMenu::item { padding: 5px 22px; }
            QMenu::item:selected { background-color: #2bb5a8; color: #10221f; }
            QMenu::separator { height: 1px; background: #3e3e42; margin: 4px 6px; }
            QComboBox { background: #1e1e1e; border: 1px solid #333; color: white; padding: 4px; }
            QComboBox:hover { border: 1px solid #2bb5a8; }
            QComboBox QAbstractItemView { background: #252526; color: white; selection-background-color: #2bb5a8; }
            QCheckBox { color: #cccccc; }
            QCheckBox::indicator:checked { background-color: #2bb5a8; border: 1px solid #2bb5a8; }
            QScrollBar:vertical { background: #1e1e1e; width: 12px; }
            QScrollBar::handle:vertical { background: #3e3e42; border-radius: 4px; min-height: 24px; }
            QScrollBar::handle:vertical:hover { background: #2bb5a8; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
        """)

def run_tool():
    """Finds any existing window instances, cleanly closes them to halt background tasks, then runs fresh."""
    for w in QtWidgets.QApplication.topLevelWidgets():
        if w.objectName() == "KRT_Window":
            w.close()
            w.deleteLater()

    # Sweep any embedded-viewport modelPanels left over from a previous run
    # (crash, or a KRT old enough that closing didn't delete them). Each
    # orphan is a live Maya UI object that keeps emitting
    # 'updateModelPanelBar ... Syntax error' for the rest of the session.
    try:
        n_stale = PBCameraViewWidget.cleanup_stale_panels()
        if n_stale:
            cmds.warning(f"[KRT] Removed {n_stale} leftover camera-view panel(s) from a previous run.")
    except Exception:
        pass

    # Stage 16, request #4: read (and consume) whatever the PREVIOUS run
    # left behind - a logged error, and/or an unclean-exit marker - before
    # mark_session_start() below overwrites that marker for this new run.
    try:
        last_health = check_last_session_health()
    except Exception:
        last_health = {}
    mark_session_start()

    global krt_app
    try:
        krt_app = KRT_Tool()
        krt_app._last_session_health = last_health
        krt_app.show()
        krt_app.check_startup_health()
    except Exception as e:
        # KRT's own window failed to even open - log it the same way any
        # other KRT crash gets logged, so it's the first thing the next
        # launch reports, then let Maya's own Script Editor show it too.
        log_crash("KRT launch", e)
        raise

if __name__ == "__main__":
    run_tool()