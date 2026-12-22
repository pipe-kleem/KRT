"""Auto-split from workspace.py."""
from ._shared import *


from .lods import WorkspaceLodsMixin
from .pages import WorkspacePagesMixin
from .panels import WorkspacePanelsMixin
from .build import WorkspaceBuildMixin
from .pipeline_io import WorkspacePipelineIoMixin
from .executors import WorkspaceExecutorsMixin
from .playblast import WorkspacePlayblastMixin
from .root_path import WorkspaceRootPathMixin
from .status_page import WorkspaceStatusMixin
from .logs_page import WorkspaceLogsMixin
from .pc2_check import WorkspacePc2Mixin
from .project_init import WorkspaceProjectInitMixin


class CurrentPageStackedWidget(QtWidgets.QStackedWidget):
    """A QStackedWidget whose size hint reflects only its CURRENTLY VISIBLE
    page, not the largest of every page it holds.

    Qt's default QStackedWidget reports sizeHint()/minimumSizeHint() as the
    max across ALL pages, so it can switch between them without the window
    visibly jumping. The side effect: the whole KRT window's minimum size is
    permanently dictated by whichever tab happens to have the tallest/widest
    natural layout (Rig Workspace, with its LOD panels, tends to be it) -
    EVEN while looking at a different, more compact tab like the Module
    Graph Editor. That's what made the window refuse to shrink much no
    matter what was showing. This subclass fixes that by sizing to only the
    active page; switching tabs calls updateGeometry() so the window's
    effective minimum is recalculated immediately.
    """

    # Stage 41 (Qt sizing fix): the page's *minimum* is deliberately NOT
    # forwarded any more. Forwarding it meant that coming back from a
    # compact page (Graph Editor) to a wide one (Rig Workspace, whose header
    # row alone wants ~1100px) suddenly raised the whole window's minimum
    # size. A floating window then jumps; a window that CAN'T grow (docked,
    # or already at screen edge) ends up with content laid out for a size it
    # doesn't have - the "stuck"/half-drawn look. Pages are scrollable or
    # flexible anyway, so a small floor is the honest minimum.
    _MIN_FLOOR = QtCore.QSize(360, 240)

    def sizeHint(self):
        current = self.currentWidget()
        return current.sizeHint() if current else super(CurrentPageStackedWidget, self).sizeHint()

    def minimumSizeHint(self):
        return self._MIN_FLOOR

    def _after_switch(self):
        self.updateGeometry()
        # Re-run the layout pass once the event loop is idle, so the newly
        # shown page gets a real resize instead of keeping the geometry it
        # had when it was last visible (possibly at a different window size).
        def _relayout(self=self):
            try:
                w = self.currentWidget()
                if w is not None:
                    w.updateGeometry()
                    if w.layout() is not None:
                        w.layout().activate()
                    w.resize(self.size())
                    w.update()
                top = self.window()
                if top is not None and top.layout() is not None:
                    top.layout().activate()
            except Exception:
                pass
        QtCore.QTimer.singleShot(0, _relayout)

    def setCurrentIndex(self, index):
        super(CurrentPageStackedWidget, self).setCurrentIndex(index)
        self._after_switch()

    def setCurrentWidget(self, widget):
        super(CurrentPageStackedWidget, self).setCurrentWidget(widget)
        self._after_switch()
class SessionWorkspace(WorkspacePc2Mixin, WorkspaceLogsMixin, WorkspaceStatusMixin, WorkspaceProjectInitMixin, WorkspaceRootPathMixin, WorkspaceLodsMixin, WorkspacePagesMixin, WorkspacePanelsMixin, WorkspaceBuildMixin, WorkspacePipelineIoMixin, WorkspaceExecutorsMixin, WorkspacePlayblastMixin, QtWidgets.QWidget):
    # Stage 51: sidebar widths - expanded, and the thin rail that is all
    # that remains when the LOD Manager is collapsed to the left.
    SIDEBAR_WIDTH = 230
    SIDEBAR_COLLAPSED_WIDTH = 16

    def __init__(self, main_window):
        super(SessionWorkspace, self).__init__()
        self.main_window = main_window
        self.session_manager = main_window.session
        self.session_path = ""
        self.pipeline_comment = ""
        self._rig_root = ""   # Stage 41: rig root folder; see workspace/root_path.py
        self.dragged_panel = None
        self._syncing_selection = False
        # Node uuids in the order the user actually built up the current
        # selection (oldest first) - tracked incrementally in
        # sync_list_to_graph/sync_graph_to_list as selection changes, since
        # neither QListWidget.selectedItems() nor QGraphicsScene.selectedItems()
        # report items in selection order. Lets "Build Guides"/"Build
        # Modules" on multiple selected nodes build in the order they were
        # selected, not scene/list order.
        self.selection_order = []

        # Stage 22, request #1: a small undo stack for panel Delete/Cut -
        # each entry remembers a removed panel's serialized data plus which
        # LOD and position it came from, so "Undo" (in any panel's ...
        # context menu) can put it back. Capped so it can't grow forever.
        self.panel_undo_stack = []

        self.shared_namespace = self.fresh_script_namespace()

        # Playblast QC capture (Stage 36): HUD-visibility/camera-gate state
        # saved by pb_hide_all_huds()/pb_hide_camera_gates() right before a
        # capture, restored by pb_restore_all_huds()/pb_restore_camera_gates()
        # in create_playblast()'s finally block - see that method.
        self.pb_hud_original_visibility = {}
        self.pb_gate_camera = None
        self.pb_gate_original_values = {}

        self.setup_ui()

    def set_session_path(self, path, guide_path=None, refresh_guide_default=False):
        """Sets this session's own save location, and - Stage 35's Graph
        JSON / KRT JSON versioning rules - decides what happens to the
        Module Graph Editor's Guide Path field at the same time:

        - guide_path given (Rule 3: load_pipeline_from_file() passes the
          exact graph_data["guide_path"] this KRT json was saved with):
          point the field at THAT exact graph version, so Load Guides
          restores the same graph state this pipeline JSON was saved with.
        - refresh_guide_default=True (a brand new/empty session, or a
          loaded pipeline JSON with no guide_path of its own to restore):
          recompute the auto-managed default ("guide/<rig>_guide.json"
          next to this session's own path).
        - neither given (every KRT pipeline JSON SAVE -
          _save_pipeline_assets()/AdvancedSaveDialog/the AYON publish flow):
          leave the field exactly as it is. A save doesn't change which
          graph version is "current" - Rule 1 (ModuleGraphWidget.
          save_all_guides(overwrite=False), the "Save Guide (New Version)"
          menu action) is the only thing that bumps the version; Rule 2
          (save_all_guides(overwrite=True), called right after this by
          every KRT save) just re-syncs that same current version to disk.
        """
        self.session_path = path
        try:
            self.refresh_krt_file_status(fresh=True)
        except Exception:
            pass
        tab_index = self.main_window.session_stack.indexOf(self)
        tab_name = os.path.basename(path) if path else "Untitled Session"
        self.main_window.tab_bar.setTabText(tab_index, tab_name)
        # Stage 54: hover a tab to see which JSON it is (names can repeat).
        self.main_window.tab_bar.setTabToolTip(tab_index, path or "Not saved yet")

        if self.main_window.session_stack.currentIndex() == tab_index:
            self.main_window.session_path_field.setText(path)

        # Caches are stored per-JSON, so the current session's cache folder just
        # changed - re-evaluate every step's cached state against the new folder.
        self.refresh_all_cache_ui()

        if hasattr(self, "graph_widget"):
            if guide_path:
                self.graph_widget.path_field.setText(guide_path)
            elif refresh_guide_default:
                self.graph_widget.refresh_default_guide_path()
            # else: leave the Guide Path field untouched - see docstring.

    def fresh_script_namespace(self):
        """A new script-panel namespace: cmds/mel/om only.
        The KRT rig library (UniUtils etc.) is no longer auto-loaded; a rig's own
        scripts import what they need."""
        ns = {}
        ns.update({'__name__': '__main__', 'cmds': cmds, 'mel': mel, 'om': om})
        return ns

    def get_cache_dir(self):
        """The step-cache folder for the currently open pipeline JSON."""
        return self.session_manager.cache_dir_for(self.session_path)

    def setup_ui(self):
        self.layout_main = QtWidgets.QHBoxLayout(self)
        self.layout_main.setContentsMargins(0, 0, 0, 0)
        self.layout_main.setSpacing(0)

        self.activity_bar = QtWidgets.QFrame()
        self.activity_bar.setFixedWidth(60)
        self.activity_bar.setStyleSheet("background-color: #333333;")
        act_layout = QtWidgets.QVBoxLayout(self.activity_bar)
        act_layout.setAlignment(QtCore.Qt.AlignTop)
        
        self.btn_file = self.create_nav_btn("📂", "File Session Options")
        self.btn_rig  = self.create_nav_btn("🛠️", "Rig Build Workspace")
        self.btn_node = self.create_nav_btn("🔌", "Module Graph Editor")
        self.btn_scripts = self.create_nav_btn("🧰", "Rigging Workspace - Script/Tools Library")
        self.btn_playblast = self.create_nav_btn("🎬", "Playblast")
        self.btn_status = self.create_nav_btn("\U0001F4CA", "Rig & Model Status - all assets of a project")
        self.btn_logs = self.create_nav_btn("\U0001F4DC", "KRT Logs - what KRT is doing in the background (errors, delays)")
        self.btn_docs = self.create_nav_btn("📖", "Open Documentation")
        self.btn_web = self.create_nav_btn("\U0001F310", "Web Browser - opens YouTube; tabs, search, like Chrome")
        self.btn_prof = self.create_nav_btn("👤", "User Profile Settings")

        for b in [self.btn_file, self.btn_rig, self.btn_node, self.btn_scripts, self.btn_playblast, self.btn_status, self.btn_logs, self.btn_docs, self.btn_web]: act_layout.addWidget(b)
        act_layout.addStretch(); act_layout.addWidget(self.btn_prof)

        # Stage 51: the sidebar (LOD MANAGER / SESSION GRAPH) collapses to
        # the left.  The frame keeps a permanent thin rail on its right
        # edge; clicking it hides the stacked pages and shrinks the frame
        # to SIDEBAR_COLLAPSED_WIDTH, handing the space to the workspace.
        self.sidebar = QtWidgets.QFrame()
        self.sidebar.setFixedWidth(self.SIDEBAR_WIDTH)
        self.sidebar.setObjectName("SidebarFrame")
        side_layout = QtWidgets.QHBoxLayout(self.sidebar)
        side_layout.setContentsMargins(0,0,0,0)
        side_layout.setSpacing(0)

        self.sidebar_body = QtWidgets.QWidget()
        side_body_layout = QtWidgets.QVBoxLayout(self.sidebar_body)
        side_body_layout.setContentsMargins(0,0,0,0)

        self.sidebar_stack = CurrentPageStackedWidget()
        side_body_layout.addWidget(self.sidebar_stack)
        side_layout.addWidget(self.sidebar_body)

        self.btn_sidebar_collapse = QtWidgets.QToolButton()
        self.btn_sidebar_collapse.setObjectName("SidebarCollapseRail")
        self.btn_sidebar_collapse.setText("\u25c0")
        self.btn_sidebar_collapse.setToolTip("Collapse the LOD Manager sidebar")
        self.btn_sidebar_collapse.setCursor(QtCore.Qt.PointingHandCursor)
        self.btn_sidebar_collapse.setFixedWidth(self.SIDEBAR_COLLAPSED_WIDTH)
        self.btn_sidebar_collapse.setSizePolicy(QtWidgets.QSizePolicy.Fixed,
                                                QtWidgets.QSizePolicy.Expanding)
        self.btn_sidebar_collapse.setStyleSheet(
            "QToolButton{background-color:#2d2d30;border:none;color:#cccccc;"
            "font-size:10px;}QToolButton:hover{background-color:#3e3e42;}")
        self.btn_sidebar_collapse.clicked.connect(self.toggle_sidebar_collapsed)
        side_layout.addWidget(self.btn_sidebar_collapse)
        # Stage 58: collapsed by default. Deferred one event-loop turn so
        # self.sidebar and every page inside it exist first.
        QtCore.QTimer.singleShot(0, lambda: self.set_sidebar_collapsed(True))

        self.sidebar_empty = QtWidgets.QWidget()
        self.sidebar_stack.addWidget(self.sidebar_empty)

        self.sidebar_lods = QtWidgets.QWidget()
        lod_side_layout = QtWidgets.QVBoxLayout(self.sidebar_lods)
        lod_side_layout.addWidget(QtWidgets.QLabel("<b>LOD MANAGER</b>"))
        
        self.lod_list = QtWidgets.QListWidget()
        self.lod_list.setObjectName("LodList")
        self.lod_list.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.lod_list.itemSelectionChanged.connect(self.on_lod_selection_changed)
        
        self.lod_list.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.lod_list.customContextMenuRequested.connect(self.show_lod_context_menu)
        
        if IS_PYSIDE6: self.shortcut_del_lod = QtGui.QShortcut(QtGui.QKeySequence(QtCore.Qt.Key_Delete), self.lod_list)
        else: self.shortcut_del_lod = QtWidgets.QShortcut(QtGui.QKeySequence(QtCore.Qt.Key_Delete), self.lod_list)
        self.shortcut_del_lod.setContext(QtCore.Qt.WidgetShortcut)
        self.shortcut_del_lod.activated.connect(self.delete_current_lod_shortcut)
        
        btn_add_lod = QtWidgets.QPushButton("+ Add LOD")
        btn_add_lod.setStyleSheet("background-color: #3e3e42; font-weight: bold; padding: 5px;")
        btn_add_lod.clicked.connect(lambda: self.create_lod_workspace("New LOD"))
        
        btn_color_lod = QtWidgets.QPushButton("🎨 Color")
        btn_color_lod.setStyleSheet("background-color: #3e3e42; font-weight: bold; padding: 5px;")
        btn_color_lod.clicked.connect(lambda: self.change_selected_lod_color())

        lod_btn_layout = QtWidgets.QHBoxLayout()
        lod_btn_layout.setContentsMargins(0, 0, 0, 0)
        lod_btn_layout.addWidget(btn_add_lod)
        lod_btn_layout.addWidget(btn_color_lod)
        
        lod_side_layout.addWidget(self.lod_list)
        lod_side_layout.addLayout(lod_btn_layout)
        self.sidebar_stack.addWidget(self.sidebar_lods)

        self.sidebar_modules = QtWidgets.QWidget()
        mod_side_layout = QtWidgets.QVBoxLayout(self.sidebar_modules)
        mod_side_layout.addWidget(QtWidgets.QLabel("<b>SESSION GRAPH</b>"))
        
        self.rig_list = QtWidgets.QListWidget()
        self.rig_list.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.rig_list.itemSelectionChanged.connect(self.sync_list_to_graph)
        self.rig_list.itemChanged.connect(self.on_list_item_renamed)
        mod_side_layout.addWidget(self.rig_list)
        self.sidebar_stack.addWidget(self.sidebar_modules)

        self.workspace_stack = CurrentPageStackedWidget()
        self.graph_widget = ModuleGraphWidget(self) 
        
        self.workspace_stack.addWidget(self.page_file())      # 0
        self.workspace_stack.addWidget(self.page_rig())       # 1
        self.workspace_stack.addWidget(self.graph_widget)     # 2
        self.workspace_stack.addWidget(self.page_docs())      # 3
        self.workspace_stack.addWidget(self.page_profile())   # 4
        self.workspace_stack.addWidget(self.page_scripts())   # 5
        self.workspace_stack.addWidget(self.page_playblast()) # 6
        self.workspace_stack.addWidget(self.page_status())    # 7
        self.workspace_stack.addWidget(self.page_logs())      # 8
        from ..utils.krt_browser import KrtBrowser
        self.browser_page = KrtBrowser()
        self.workspace_stack.addWidget(self.browser_page)     # 9

        self.layout_main.addWidget(self.activity_bar)
        self.layout_main.addWidget(self.sidebar)
        self.layout_main.addWidget(self.workspace_stack)

        self.btn_file.clicked.connect(lambda: self.switch_tab(0))
        self.btn_rig.clicked.connect(lambda: self.switch_tab(1))
        self.btn_node.clicked.connect(lambda: self.switch_tab(2))
        self.btn_docs.clicked.connect(lambda: self.switch_tab(3))
        self.btn_prof.clicked.connect(lambda: self.switch_tab(4))
        self.btn_scripts.clicked.connect(lambda: self.switch_tab(5))
        self.btn_playblast.clicked.connect(lambda: self.switch_tab(6))
        self.btn_status.clicked.connect(lambda: self.switch_tab(7))
        self.btn_logs.clicked.connect(lambda: self.switch_tab(8))
        self.btn_web.clicked.connect(lambda: self.switch_tab(9))
        
        self.switch_tab(1)
        self.create_lod_workspace("LOD0")
        self.setup_default_panels()

    def set_rig_pass(self, n):
        """1 = first pass rig (brown), 2 = second pass (dark green), 3 = third pass (dark blue)."""
        try:
            n = int(n)
        except Exception:
            n = 1
        if n not in (1, 2, 3):
            n = 1
        self.rig_pass = n
        col = {1: "#8b5a2b", 2: "#1f6b3a", 3: "#1f4e79"}[n]
        name = {1: "first", 2: "second", 3: "third"}[n]
        self.btn_rig_pass.setText(str(n))
        self.btn_rig_pass.setToolTip("Rig pass: {} ({} pass). Click to switch to {}. Saved in the KRT json and "
                                     "written on every mesh at build and publish.".format(n, name, n % 3 + 1))
        self.btn_rig_pass.setStyleSheet(
            "QPushButton {{ background: {}; color: white; border: 1px solid #2bb5a8; padding: 6px;"
            " border-radius: 3px; font-weight: bold; }} QPushButton:hover {{ border-color: white; }}".format(col))

    def switch_tab(self, index):
        self.workspace_stack.setCurrentIndex(index)
        if index in [0, 1, 2]: self.main_window.session_controls_widget.show()
        else: self.main_window.session_controls_widget.hide()
            
        if index == 1:
            self.sidebar.show(); self.sidebar_stack.setCurrentIndex(1)
        elif index == 2:
            self.sidebar.show(); self.sidebar_stack.setCurrentIndex(2)
        else: self.sidebar.hide()

        if index == 1:
            try:
                self.refresh_krt_file_status(fresh=True)      # someone may have saved a newer version meanwhile
            except Exception:
                pass
        if index == 5:
            self.refresh_scripts_lib_list()
        elif index == 6:
            self.refresh_playblast_list()
        elif index == 7:
            self.status_refresh()
        elif index == 8:
            self._logs_redraw()
        elif index == 9:
            self.browser_page.ensure_started()

    def toggle_autosave(self, state):
        self.session_manager.data["auto_save_enabled"] = state
        self.session_manager.save_session()

    def refresh_session_lists(self):
        self.list_recent.clear(); self.list_autosave.clear(); self.list_published.clear()
        for path in self.session_manager.data["recent_files"]:
            if os.path.exists(path):
                item = QtWidgets.QListWidgetItem(os.path.basename(path))
                item.setToolTip(path); item.setData(QtCore.Qt.UserRole, path); self.list_recent.addItem(item)
                
        for path in self.session_manager.data["autosave_files"]:
            if os.path.exists(path):
                item = QtWidgets.QListWidgetItem(self._autosave_label(path))
                item.setToolTip(path); item.setData(QtCore.Qt.UserRole, path); self.list_autosave.addItem(item)
                
        for path in self.session_manager.data["published_files"]:
            if os.path.exists(path):
                item = QtWidgets.QListWidgetItem(os.path.basename(path))
                item.setToolTip(path); item.setData(QtCore.Qt.UserRole, path); self.list_published.addItem(item)

    _AUTOSAVE_NAMES = {}

    def _autosave_label(self, path):
        """'Soldier_rig   |  tab 2  |  19 Dec 2026  15:48:59' instead of the raw autosave_<numbers>.json name."""
        base = os.path.basename(path)
        m = re.match(r"^autosave_\d{14}_\d+_(\d+)_(\d{8}_\d{6})\.json$", base)
        if not m:
            return base
        name = self._AUTOSAVE_NAMES.get(path)
        if name is None:
            name = ""
            try:
                if os.path.getsize(path) < 20 * 1024 * 1024:
                    with open(path, "r") as f:
                        name = str(json.load(f).get("rig_name", "") or "").strip()
            except Exception:
                name = ""
            self._AUTOSAVE_NAMES[path] = name or "Untitled rig"
            name = self._AUTOSAVE_NAMES[path]
        try:
            when = time.strftime("%d %b %Y  %H:%M:%S", time.strptime(m.group(2), "%Y%m%d_%H%M%S"))
        except Exception:
            when = m.group(2)
        return "{}   |  tab {}  |  {}".format(name, int(m.group(1)) + 1, when)

    def load_from_list(self, item):
        path = item.data(QtCore.Qt.UserRole)
        if not os.path.exists(path):
            cmds.warning("File no longer exists!")
            return
        res = cmds.confirmDialog(
            title='Load Session', message='Where do you want to load this session?',
            button=['Current Session', 'New Tab', 'Cancel'], defaultButton='New Tab', cancelButton='Cancel', dismissString='Cancel'
        )
        if res == 'New Tab': self.main_window.create_new_session(load_path=path)
        elif res == 'Current Session':
            self.load_pipeline_from_file(path)
            self.switch_tab(1) 

    # ------------------------------------------------------------------
    # Instance Object panel: instances a named object at a set of preset
    # transform offsets (ported from the user's own standalone
    # create_and_transform_instances_by_name script), plus an optional
    # custom-script override and a matching "Delete All Instances" that
    # can find and remove everything a given panel has created, even
    # across a save/reload (each created instance is tagged with a
    # hidden 'krtInstancePanel' string attribute holding the owning
    # panel's uuid, rather than relying on an in-memory list that would
    # be lost the moment KRT closes).
    # ------------------------------------------------------------------
    INSTANCE_DEFAULT_TRANSFORMS = [
        {"tx": -2.000, "ty": 0.000, "tz": 0.000, "rx": 0.0, "ry": -45.0, "rz": 0.0},
        {"tx": 2.000, "ty": 0.000, "tz": 0.000, "rx": 0.0, "ry": 90.0, "rz": 0.0},
        {"tx": 0.899, "ty": 2.669, "tz": 0.000, "rx": 90.0, "ry": 0.0, "rz": 0.0},
    ]

    INSTANCE_TAG_ATTR = "krtInstancePanel"

    def _pb_has_loaded_media(self):
        return bool(getattr(self, "_pb_last_loaded_path", ""))

    # ------------------------------------------------------------------
    # Playblast settings dict (Stage 39): the single source of truth for
    # what "all Playblast tab settings" means, shared by JSON save/load
    # (get_current_pipeline_data/load_pipeline_from_file) AND the new
    # Copy/Paste Settings buttons (request #2), so the three stay in sync
    # instead of drifting apart across separate implementations.
    # ------------------------------------------------------------------
    _pb_settings_clipboard = None   # class-level: shared across every open SessionWorkspace/rig

    def create_nav_btn(self, icon, tip):
        btn = QtWidgets.QPushButton(icon); btn.setFixedSize(50, 50); btn.setToolTip(tip); btn.setFlat(True)
        btn.setStyleSheet("font-size: 22px; color: white; border: none;"); return btn