"""Auto-split from widgets.py."""
from ._shared import *
from .collapse import CollapseMixin
from .selection import SelectableMixin
from .cache_mixin import CacheMixin
from .dialogs import ErrorDialog
from .style import is_script_file_ref, panel_run_label, prompt_skincluster_naming_check, style_readonly_path_field, type_accent, type_bg_tint, type_icon
from .tweaker_group import TweakerVertexGroup, _NoteVerticalResizeHandle
from ..utils.file_dialog import file_dialog2   # Stage 65: Qt dialog instead of cmds.fileDialog2


class SortablePanel(CollapseMixin, SelectableMixin, CacheMixin, QtWidgets.QFrame):
    def __init__(self, title, p_type, default_val, workspace):
        super(SortablePanel, self).__init__()
        self.p_type = p_type
        self.workspace = workspace
        self.is_active = True
        self.last_error_msg = ""
        self.bg_color = type_bg_tint(p_type)
        self.accent = type_accent(p_type)
        self.uuid = uuid.uuid4().hex

        self.update_style()
        main_layout = QtWidgets.QVBoxLayout(self)
        main_layout.setContentsMargins(10, 10, 10, 10)

        header_layout = QtWidgets.QHBoxLayout()
        self.checkbox = QtWidgets.QCheckBox()
        self.checkbox.setChecked(True)
        self.checkbox.setToolTip("Toggle to include or exclude this panel from the main build")
        self.checkbox.toggled.connect(self.toggle_active)

        # Stage 17: a per-type icon, separate from the (renamable) title text
        # itself, so panel type reads at a glance even after a custom title.
        self.icon_label = QtWidgets.QLabel(type_icon(p_type))
        self.icon_label.setStyleSheet("font-size: 14px;")
        self.icon_label.setToolTip(p_type.replace("_", " ").title())

        self.title_edit = QtWidgets.QLineEdit(title)
        self.title_edit.setToolTip("Double-click to rename (Click and Drag here to reorder)")
        # Stage 50: panel titles are WHITE, not the panel-type accent.
        # The accent colours (green/purple/orange...) sit at 40-60% contrast
        # against the dark card and are hard to read at 13px; the type is
        # still signalled by the icon and the left border stripe, so the
        # title itself does not need to carry it.
        self.title_edit.setStyleSheet("background: transparent; border: none; font-weight: bold; color: white; font-size: 15px;")
        self.title_edit.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
        self.title_edit.editingFinished.connect(self.finish_editing_title)

        header_layout.addWidget(self.checkbox)
        header_layout.addWidget(self.icon_label)
        header_layout.addWidget(self.title_edit)
        header_layout.addStretch()
        main_layout.addLayout(header_layout)

        # Stage 52: the step's action buttons (cache 🗑 💾 ⏩, RUN/LOAD, ↺,
        # Cache tick) live in the HEADER row, right-aligned, instead of the
        # body row - so they stay usable while the panel is collapsed.
        action_layout = QtWidgets.QHBoxLayout()
        action_layout.setSpacing(4)

        body_layout = QtWidgets.QHBoxLayout()
        ctrl_layout = QtWidgets.QVBoxLayout()
        ctrl_layout.setSpacing(0)
        self.btn_del = QtWidgets.QPushButton("×"); self.btn_del.setFixedSize(20, 20)
        self.btn_del.setStyleSheet("color: #2bb5a8; font-weight: bold;")
        self.btn_del.setToolTip("Delete this panel completely")
        ctrl_layout.addWidget(self.btn_del)

        self.field = QtWidgets.QLineEdit(default_val)
        self.field.setToolTip("Path to the file, directory, or direct Python code")
        if p_type in READONLY_FIELD_TYPES:
            style_readonly_path_field(self.field, self.accent)
        elif p_type in ("SCRIPT", "GLOBAL_SCRIPT", "INSTANCE_OBJ"):
            # Stage 19: this field locks itself the moment it holds a real
            # .py/.mel file path (same "set automatically, not typed by
            # hand" reasoning as the other read-only fields) but stays
            # editable for raw pasted code - see is_script_file_ref() and
            # _update_script_field_lock() below. INSTANCE_OBJ (Stage 40)
            # reuses this same field as its OPTIONAL custom transform
            # script - see the p_type == "INSTANCE_OBJ" block further down
            # for its own target_field/Delete All Instances UI.
            self.field.textChanged.connect(self._update_script_field_lock)
            self._update_script_field_lock()
        btn_dots = QtWidgets.QPushButton("...")
        btn_dots.setFixedWidth(30)
        btn_dots.setToolTip("More Options, Adds, Copy & Paste")

        btn_txt = panel_run_label(p_type)
        self.btn_run = QtWidgets.QPushButton(btn_txt)
        self.btn_run.setFixedWidth(130)
        self.btn_run.setStyleSheet("background-color: #2bb5a8; color: white; font-weight: bold;")

        if p_type in ("NOTE", "DELETE_OBJ", "ZERO_OUT", "PARENT_OBJ", "BREATHING", "FACIAL_EXTRACT", "FAN_STRETCHY"):
            # None of these types show the generic path/code field (see
            # below - it's hidden for all of them, they each have their
            # own dedicated name field instead), so Delete/More-Options go
            # up into the header row instead of sitting in a body row with
            # no field to anchor them - same top-right corner every other
            # card-style UI puts them in, and it's what keeps the cache/
            # RUN row below from looking lopsided with no field widget to
            # give it its usual shape.
            header_layout.addLayout(ctrl_layout)
        else:
            body_layout.addLayout(ctrl_layout)
            body_layout.addWidget(self.field)
            if p_type in self.VERSIONED_FIELD_TYPES:
                self.btn_versions = QtWidgets.QPushButton("Versions")
                self.btn_versions.setFixedWidth(70)
                self.btn_versions.setToolTip("Switch to another version of this file (with its saved date).\n"
                                             "The path turns dark red when a newer version exists, green when it is the latest.")
                self.btn_versions.clicked.connect(self._field_versions_menu)
                body_layout.addWidget(self.btn_versions)
                self._field_base_tip = self.field.toolTip()
                self._ver_timer = QtCore.QTimer(self)
                self._ver_timer.setSingleShot(True)
                self._ver_timer.setInterval(500)
                self._ver_timer.timeout.connect(self._field_version_check)
                self.field.textChanged.connect(lambda *_: self._ver_timer.start())
                self._ver_timer.start()

        if self.p_type in ("SCRIPT", "GLOBAL_SCRIPT", "INSTANCE_OBJ"):
            self.func_field = QtWidgets.QLineEdit()
            self.func_field.setPlaceholderText("Function (e.g. utils())")
            self.func_field.setFixedWidth(130)
            if self.p_type == "INSTANCE_OBJ":
                self.func_field.setToolTip(
                    "Optional - exec'd after the custom script above; leave "
                    "a 'transforms' list behind (same variable the script "
                    "itself can also set directly).")
            body_layout.addWidget(self.func_field)

            if self.p_type == "SCRIPT":
                # A SCRIPT panel runs inside KRT's own namespace, so anything
                # it defines/imports is invisible to Maya's Script Editor.
                # Tick this on a helper-library panel (utils.py) to copy the
                # names into Maya's global namespace after it runs.
                self.chk_share_global = QtWidgets.QCheckBox("🌐")
                self.chk_share_global.setToolTip(
                    "Share with Maya's global namespace.\n\n"
                    "A script panel normally runs in KRT's own namespace, so what it\n"
                    "defines or imports (UniUtils, helper functions...) cannot be seen\n"
                    "from Maya's Script Editor. Tick this on a helper-library panel and\n"
                    "everything it sets up becomes available there too, exactly as if\n"
                    "you had run the file in the Script Editor yourself.")
                body_layout.addWidget(self.chk_share_global)

        self._build_cache_controls(action_layout)
        action_layout.addWidget(self.btn_run)

        # Small reset button shown only when the panel is in the SHOW ERROR state.
        # Clicking it restores the run button to normal WITHOUT re-running.
        self.btn_reset_err = QtWidgets.QPushButton("↺")
        self.btn_reset_err.setFixedWidth(28)
        self.btn_reset_err.setToolTip("Reset error - restore this button to normal (does not re-run).")
        self.btn_reset_err.setStyleSheet("background-color: #3e3e42; color: #ffcc66; font-weight: bold;")
        self.btn_reset_err.setVisible(False)
        self.btn_reset_err.clicked.connect(self.reset_run_button)
        action_layout.addWidget(self.btn_reset_err)

        # Per-panel "Popup" tick: only JSON/Tweaker panels ever trigger the
        # SkinCluster-naming confirmation (prompt_skincluster_naming_check),
        # on both Save and Load - this lives right on the panel itself
        # (same row as the Cache tick) instead of a single workspace-wide
        # setting, so a rig with a lot of pre-existing mismatched names can
        # be silenced panel-by-panel without turning the popup off
        # everywhere. Unticking it does NOT skip the check itself - any
        # mismatch found is still renamed automatically, just without the
        # confirmation window (see naming_popup_enabled()).
        if p_type in ("JSON", "TWEAKER"):
            self.chk_naming_popup = QtWidgets.QCheckBox("Popup")
            self.chk_naming_popup.setChecked(True)
            self.chk_naming_popup.setToolTip(
                "When on, saving or loading a skin on this panel that finds "
                "skinCluster(s)\nnamed off KRT's '<mesh>_SkinCluster' convention pops up "
                "a confirmation\nbefore renaming them. Turn off to stop the popup on this "
                "panel - any\nmismatch found is still renamed automatically, just "
                "silently (logged to\nthe script editor instead).")
            self.chk_naming_popup.setStyleSheet("QCheckBox { color: #cccccc; font-size: 12px; margin-left: 6px; }")
            body_layout.addWidget(self.chk_naming_popup)

        self._build_cache_tick(action_layout)
        # Stage 53: "..." sits at the far right of the title row so the menu
        # (copy/paste, build till here...) works while collapsed too.
        action_layout.addWidget(btn_dots)
        header_layout.addLayout(action_layout)
        main_layout.addLayout(body_layout)

        if p_type == "JSON":
            skin_ext_layout = QtWidgets.QHBoxLayout()
            skin_ext_layout.setContentsMargins(25, 0, 0, 0)
            skin_ext_layout.addWidget(QtWidgets.QLabel("Meshes:"))
            self.mesh_field = QtWidgets.QLineEdit()
            self.mesh_field.setPlaceholderText("Leave empty for selection...")
            btn_get_sel = QtWidgets.QPushButton("Get Selected")
            btn_get_sel.setToolTip("Store the currently selected meshes into this field.")
            btn_get_sel.clicked.connect(self.get_selection_for_skin)
            btn_select_meshes = QtWidgets.QPushButton("🎯 Select")
            btn_select_meshes.setToolTip("Select the meshes listed in this field in the viewport.")
            btn_select_meshes.clicked.connect(self.select_skin_meshes)
            skin_ext_layout.addWidget(self.mesh_field)
            skin_ext_layout.addWidget(btn_get_sel)
            skin_ext_layout.addWidget(btn_select_meshes)
            main_layout.addLayout(skin_ext_layout)

            joints_layout = QtWidgets.QHBoxLayout()
            joints_layout.setContentsMargins(25, 0, 0, 0)
            joints_layout.addWidget(QtWidgets.QLabel("Joints:"))
            self.joints_field = QtWidgets.QLineEdit()
            self.joints_field.setPlaceholderText("Influences for Bind All - auto-filled from the current skin on Save if left empty...")
            btn_get_sel_j = QtWidgets.QPushButton("Get Selected")
            btn_get_sel_j.setToolTip("Store the currently selected joints into this field.")
            btn_get_sel_j.clicked.connect(self.get_selection_for_joints)
            btn_select_joints = QtWidgets.QPushButton("🎯 Select")
            btn_select_joints.setToolTip("Select the joints listed in this field in the viewport.")
            btn_select_joints.clicked.connect(self.select_skin_joints)
            joints_layout.addWidget(self.joints_field)
            joints_layout.addWidget(btn_get_sel_j)
            joints_layout.addWidget(btn_select_joints)
            main_layout.addLayout(joints_layout)

            # Stage 31 / 32 / 33: the studio's own re-skin (unbind keeping
            # weights, clear the stale bind pose, rebind to the same
            # influences - straight from the shipped RGreSkin MEL tool),
            # optionally performed with one or more controls temporarily
            # scaled up so the rebind's rest pose is computed at that scale.
            #
            # Stage 33: Scale Control(s) is now the gate for the whole
            # feature, not a separate checkbox - if it's empty, re-skin does
            # NOT run at all (Load Skin behaves exactly as before). Fill it
            # in (one or more controls, comma-separated) and re-skin runs
            # automatically after every successful load: every listed
            # control is scaled to Scale, the mesh(es) are re-bound, then
            # every control is restored - all with no button to press.
            reskin_row = QtWidgets.QHBoxLayout()
            reskin_row.setContentsMargins(25, 0, 0, 0)
            reskin_row.addWidget(QtWidgets.QLabel("Scale Control(s) during Load:"))
            self.reskin_ctl_field = QtWidgets.QLineEdit()
            self.reskin_ctl_field.setPlaceholderText(
                "Control(s) to scale while the skin loads, comma-separated - leave empty to skip scaling...")
            self.reskin_ctl_field.setToolTip(
                "One or more controls (comma-separated).\nOrder on every load: scale them to Scale -> "
                "unbind the mesh(es) -> load the skin -> restore the original scale.\n\n"
                "Leave it EMPTY to load the skin with no scaling.")
            reskin_row.addWidget(self.reskin_ctl_field)
            btn_get_reskin_ctl = QtWidgets.QPushButton("Get Selected")
            btn_get_reskin_ctl.setToolTip("Store all currently selected controls into this field.")
            btn_get_reskin_ctl.clicked.connect(self.get_selection_for_reskin_control)
            reskin_row.addWidget(btn_get_reskin_ctl)

            reskin_row.addWidget(QtWidgets.QLabel("Scale:"))
            self.reskin_scale_field = QtWidgets.QLineEdit("1.0")
            self.reskin_scale_field.setFixedWidth(55)
            self.reskin_scale_field.setToolTip(
                "The scale every listed control is set to (uniformly) for the duration "
                "of the rebind, then restored from. This is a TARGET value, not a "
                "multiplier - and it only does anything for a control if it's DIFFERENT "
                "from that control's current scale. Entering a control's current scale "
                "here changes nothing for it (it never visibly moves), which looks "
                "exactly like 'nothing happened'.")
            reskin_row.addWidget(self.reskin_scale_field)
            main_layout.addLayout(reskin_row)

            bind_layout = QtWidgets.QHBoxLayout()
            bind_layout.setContentsMargins(25, 0, 0, 0)
            btn_bind_all = QtWidgets.QPushButton("🦴 Bind All (Meshes -> Joints)")
            btn_bind_all.setToolTip(
                "Default-bind every mesh in the Meshes field (or the current "
                "selection if that field is empty) to every joint in the "
                "Joints field. Meshes that already have a skinCluster are "
                "skipped, not overwritten.")
            btn_bind_all.clicked.connect(self.bind_all_meshes)
            bind_layout.addWidget(btn_bind_all)
            bind_layout.addStretch()
            main_layout.addLayout(bind_layout)

        if p_type == "TWEAKER":
            # Stage 21, request #1: a Tweaker panel can hold several
            # independent vertex groups - each with its own vertex names
            # (from a different source mesh if needed), its own additional
            # meshes, and its own bind-scale/influence-radius/full-weight-
            # radius/falloff settings. Every group runs as its own tweaker
            # setup when the panel's CREATE button is clicked. See
            # TweakerVertexGroup, add_tweaker_group()/remove_tweaker_group().
            groups_label = QtWidgets.QLabel("Vertex Groups (each targets its own vertices/mesh + settings):")
            groups_label.setStyleSheet("color: #888; font-size: 10px; margin-left: 25px;")
            main_layout.addWidget(groups_label)

            self.tweaker_groups_widget = QtWidgets.QWidget()
            self.tweaker_groups_box = QtWidgets.QVBoxLayout(self.tweaker_groups_widget)
            self.tweaker_groups_box.setContentsMargins(25, 0, 0, 0)
            self.tweaker_groups_box.setSpacing(4)
            self.tweaker_groups = []
            main_layout.addWidget(self.tweaker_groups_widget)

            add_row = QtWidgets.QHBoxLayout()
            add_row.setContentsMargins(25, 0, 0, 0)
            btn_add_group = QtWidgets.QPushButton("+ Add Vertex Group")
            btn_add_group.setToolTip(
                "Add another independent vertex group - different vertices "
                "(from a different mesh if needed), its own additional "
                "meshes, and its own bind-scale/influence/falloff settings.")
            btn_add_group.clicked.connect(lambda: self.add_tweaker_group())
            add_row.addWidget(btn_add_group)
            add_row.addStretch()
            main_layout.addLayout(add_row)

            # Same Meshes/Joints rows as the JSON skinCluster panel (reuses
            # get_selection_for_skin/select_skin_meshes/
            # get_selection_for_joints/select_skin_joints as-is - all four
            # are already generic over self.mesh_field/self.joints_field,
            # not skin-panel-specific). Meshes is auto-filled with the
            # Tweaker-created mesh(es) when CREATE succeeds (_execute_
            # tweaker), and Save Skin uses it as the authoritative target
            # list instead of recomputing from the vertex groups every time.
            # Joints is auto-filled with every joint actually influencing
            # those meshes' skinClusters the moment Save Skin succeeds -
            # same "auto-filled ... on Save if left empty" behavior as JSON.
            tw_mesh_layout = QtWidgets.QHBoxLayout()
            tw_mesh_layout.setContentsMargins(25, 0, 0, 0)
            tw_mesh_layout.addWidget(QtWidgets.QLabel("Meshes:"))
            self.mesh_field = QtWidgets.QLineEdit()
            self.mesh_field.setPlaceholderText(
                "Auto-filled with the Tweaker mesh(es) when CREATE succeeds...")
            btn_get_sel_tw = QtWidgets.QPushButton("Get Selected")
            btn_get_sel_tw.setToolTip("Store the currently selected meshes into this field.")
            btn_get_sel_tw.clicked.connect(self.get_selection_for_skin)
            btn_select_meshes_tw = QtWidgets.QPushButton("🎯 Select")
            btn_select_meshes_tw.setToolTip("Select the meshes listed in this field in the viewport.")
            btn_select_meshes_tw.clicked.connect(self.select_skin_meshes)
            tw_mesh_layout.addWidget(self.mesh_field)
            tw_mesh_layout.addWidget(btn_get_sel_tw)
            tw_mesh_layout.addWidget(btn_select_meshes_tw)
            main_layout.addLayout(tw_mesh_layout)

            tw_joints_layout = QtWidgets.QHBoxLayout()
            tw_joints_layout.setContentsMargins(25, 0, 0, 0)
            tw_joints_layout.addWidget(QtWidgets.QLabel("Joints:"))
            self.joints_field = QtWidgets.QLineEdit()
            self.joints_field.setPlaceholderText(
                "Auto-filled with the influencing joints when Save Skin succeeds...")
            btn_get_sel_j_tw = QtWidgets.QPushButton("Get Selected")
            btn_get_sel_j_tw.setToolTip("Store the currently selected joints into this field.")
            btn_get_sel_j_tw.clicked.connect(self.get_selection_for_joints)
            btn_select_joints_tw = QtWidgets.QPushButton("🎯 Select")
            btn_select_joints_tw.setToolTip("Select the joints listed in this field in the viewport.")
            btn_select_joints_tw.clicked.connect(self.select_skin_joints)
            tw_joints_layout.addWidget(self.joints_field)
            tw_joints_layout.addWidget(btn_get_sel_j_tw)
            tw_joints_layout.addWidget(btn_select_joints_tw)
            main_layout.addLayout(tw_joints_layout)

            self.add_tweaker_group()

        if p_type == "SHAPES":
            shape_ext_layout = QtWidgets.QHBoxLayout()
            shape_ext_layout.setContentsMargins(25, 0, 0, 0)
            shape_ext_layout.addWidget(QtWidgets.QLabel("Pattern:"))
            self.pattern_field = QtWidgets.QLineEdit("*ctl")
            self.pattern_field.setPlaceholderText("*ctl, *ctrl, *shape ...")
            self.pattern_field.setToolTip("Which nodes are saved. Several patterns allowed, separated by comma, "
                                          "semicolon or space: *ctl, *ctrl, *shape   (saved in the JSON as typed)")
            shape_ext_layout.addWidget(self.pattern_field)
            btn_select_shapes = QtWidgets.QPushButton("🎯 Select")
            btn_select_shapes.setToolTip("Select in the viewport the controls matching the pattern(s) in this field.")
            btn_select_shapes.clicked.connect(self.select_shape_controls)
            shape_ext_layout.addWidget(btn_select_shapes)
            main_layout.addLayout(shape_ext_layout)

        if p_type == "MATERIAL":
            # Same "Meshes" row as JSON's skinCluster panel (reuses
            # get_selection_for_skin/select_skin_meshes as-is - both are
            # already generic over self.mesh_field, not skin-specific).
            mat_mesh_layout = QtWidgets.QHBoxLayout()
            mat_mesh_layout.setContentsMargins(25, 0, 0, 0)
            mat_mesh_layout.addWidget(QtWidgets.QLabel("Meshes:"))
            self.mesh_field = QtWidgets.QLineEdit()
            self.mesh_field.setPlaceholderText("Leave empty for selection...")
            btn_get_sel_mat = QtWidgets.QPushButton("Get Selected")
            btn_get_sel_mat.setToolTip("Store the currently selected meshes into this field.")
            btn_get_sel_mat.clicked.connect(self.get_selection_for_skin)
            btn_select_meshes_mat = QtWidgets.QPushButton("🎯 Select")
            btn_select_meshes_mat.setToolTip("Select the meshes listed in this field in the viewport.")
            btn_select_meshes_mat.clicked.connect(self.select_skin_meshes)
            mat_mesh_layout.addWidget(self.mesh_field)
            mat_mesh_layout.addWidget(btn_get_sel_mat)
            mat_mesh_layout.addWidget(btn_select_meshes_mat)
            main_layout.addLayout(mat_mesh_layout)

        if p_type == "IMPORT_3D":
            ai_row = QtWidgets.QHBoxLayout()
            ai_row.setContentsMargins(25, 0, 0, 0)
            self.chk_delete_ai = QtWidgets.QCheckBox("Delete AI models (*ai_lod*)")
            self.chk_delete_ai.setChecked(True)
            self.chk_delete_ai.setToolTip(
                "ON (default): objects with 'ai_lod' in their name are deleted after the import.\n"
                "OFF: they are kept.")
            ai_row.addWidget(self.chk_delete_ai)
            ai_row.addStretch()
            main_layout.addLayout(ai_row)

        if p_type == "IMPORT_LOD":
            # Same file field/Browse/Import as IMPORT_3D (reuses self.field,
            # browse_file(), workspace.import_3d_logic - see execute()
            # below), plus the one extra input organize_lod_logic() needs:
            # the asset's name, used to build <AssetName>/<AssetName>_geo/
            # <AssetName>_lod_<N> groups. *_ai_lod-named objects are always
            # deleted (delete_ai_lod=True, matching the original script's
            # own default) rather than offering a checkbox for it.
            lod_asset_layout = QtWidgets.QHBoxLayout()
            lod_asset_layout.setContentsMargins(25, 0, 0, 0)
            lod_asset_layout.addWidget(QtWidgets.QLabel("Asset Name:"))
            self.asset_name_field = QtWidgets.QLineEdit()
            self.asset_name_field.setPlaceholderText("e.g. char_gurudattatreya_a")
            self.asset_name_field.setToolTip(
                "Used to build <AssetName>/<AssetName>_geo/<AssetName>_lod_<N> "
                "groups after import - organizes whatever meshes are "
                "currently in the scene, not just this import.")
            lod_asset_layout.addWidget(self.asset_name_field)
            main_layout.addLayout(lod_asset_layout)
            ai_row = QtWidgets.QHBoxLayout()
            ai_row.setContentsMargins(25, 0, 0, 0)
            self.chk_delete_ai = QtWidgets.QCheckBox("Delete AI models (*ai_lod*)")
            self.chk_delete_ai.setChecked(True)
            self.chk_delete_ai.setToolTip(
                "ON (default): objects with 'ai_lod' in their name are deleted after the import.\n"
                "OFF: they are kept.")
            ai_row.addWidget(self.chk_delete_ai)
            ai_row.addStretch()
            main_layout.addLayout(ai_row)

        if p_type == "IMPORT_BLEND":
            # Same Asset Name field as IMPORT_LOD (own copy here), plus the
            # Blender source. The main path field above is the ABC the BUILD
            # imports; the one-time button below makes that ABC from a .blend
            # (tool lives in KRT/PanelScripts/blend_abc_tool - removable folder, see
            # _blend_to_abc_run). It is NOT part of the build sequence.
            lod_asset_layout = QtWidgets.QHBoxLayout()
            lod_asset_layout.setContentsMargins(25, 0, 0, 0)
            lod_asset_layout.addWidget(QtWidgets.QLabel("Asset Name:"))
            self.asset_name_field = QtWidgets.QLineEdit()
            self.asset_name_field.setPlaceholderText("filled automatically from the Blender / ABC file name")
            self.asset_name_field.setToolTip(
                "Used to build <AssetName>/<AssetName>_geo/<AssetName>_lod_<N> "
                "groups after the import. Filled automatically from the file name\n"
                "(KL_kvaspidershape_a_workfileModel_lod_v01 -> kvaspidershape_a); you can still edit it.")
            lod_asset_layout.addWidget(self.asset_name_field)
            main_layout.addLayout(lod_asset_layout)

            blend_row = QtWidgets.QHBoxLayout()
            blend_row.setContentsMargins(25, 0, 0, 0)
            blend_row.addWidget(QtWidgets.QLabel("Blender File:"))
            self.blend_field = QtWidgets.QLineEdit()
            self.blend_field.setPlaceholderText("Path to the .blend file (used only by the one-time button)")
            self.blend_field.editingFinished.connect(self._autofill_asset_name)
            self.blend_field.editingFinished.connect(self._check_blend_version)
            blend_row.addWidget(self.blend_field)
            self.btn_blend_refresh = QtWidgets.QPushButton("Refresh")
            self.btn_blend_refresh.setFixedWidth(70)
            self.btn_blend_refresh.setToolTip("Check for a newer version of this Blender file.\n"
                                              "Red = a newer version exists, green = this is the latest.")
            self.btn_blend_refresh.clicked.connect(self._check_blend_version)
            blend_row.addWidget(self.btn_blend_refresh)
            self.btn_blend_versions = QtWidgets.QPushButton("Versions")
            self.btn_blend_versions.setFixedWidth(70)
            self.btn_blend_versions.setToolTip("Switch to another version of this Blender file (with its saved date).")
            self.btn_blend_versions.clicked.connect(self._blend_versions_menu)
            blend_row.addWidget(self.btn_blend_versions)
            btn_blend_browse = QtWidgets.QPushButton("📂")
            btn_blend_browse.setFixedWidth(30)
            btn_blend_browse.setToolTip("Browse for the .blend file")
            btn_blend_browse.clicked.connect(self._browse_blend_file)
            blend_row.addWidget(btn_blend_browse)
            main_layout.addLayout(blend_row)

            blend_run_row = QtWidgets.QHBoxLayout()
            blend_run_row.setContentsMargins(25, 0, 0, 0)
            self.chk_skip_wrinkle = QtWidgets.QCheckBox("Skip wrinkle check")
            self.chk_skip_wrinkle.setToolTip(
                "Ticked: no wrinkle-map render/preview window - just export + import the ABC (fastest).\n"
                "Unticked: render the wrinkle check and show it once before importing.")
            blend_run_row.addWidget(self.chk_skip_wrinkle)
            self.chk_delete_ai = QtWidgets.QCheckBox("Delete AI models (*ai_lod*)")
            self.chk_delete_ai.setChecked(True)
            self.chk_delete_ai.setToolTip(
                "ON (default): objects with 'ai_lod' in their name are deleted after the import.\n"
                "OFF: they are kept.")
            blend_run_row.addWidget(self.chk_delete_ai)
            self.btn_blend_abc = QtWidgets.QPushButton("▶ Blend → ABC (one time)")
            self.btn_blend_abc.setStyleSheet("background-color: #5a7d2b; color: white; font-weight: bold; padding: 4px 10px;")
            self.btn_blend_abc.setToolTip(
                "Runs ONCE, by hand - never during a rig build.\n"
                "Finalises + exports the .blend to an ABC (saved in the folder of the path above,\n"
                "or <Rig Root>/model), imports it into Maya, and puts the new ABC in the path field\n"
                "so the build imports it from then on.")
            self.btn_blend_abc.clicked.connect(self._blend_to_abc_run)
            blend_run_row.addWidget(self.btn_blend_abc)
            self.btn_compare_abc = QtWidgets.QPushButton("🔍 Compare Old vs New ABC")
            self.btn_compare_abc.setStyleSheet("background-color: #3b6ea5; color: white; font-weight: bold; padding: 4px 10px;")
            self.btn_compare_abc.setToolTip(
                "Opens the mesh comparison tool with the NEW ABC (the path above) and the\n"
                "previous ABC found next to it already loaded - not part of the build.")
            self.btn_compare_abc.clicked.connect(self._compare_old_new_abc)
            blend_run_row.addWidget(self.btn_compare_abc)
            self.btn_model_qc = QtWidgets.QPushButton("Model QC")
            self.btn_model_qc.setStyleSheet("background-color: #a5703b; color: white; font-weight: bold; padding: 4px 10px;")
            self.btn_model_qc.setToolTip("Opens the model QC checklist - check it before starting work on the rig.")
            self.btn_model_qc.clicked.connect(lambda: __import__("importlib").import_module(__package__ + ".model_qc").show_model_qc(self))
            blend_run_row.addWidget(self.btn_model_qc)
            blend_run_row.addStretch()
            main_layout.addLayout(blend_run_row)

        if p_type == "CC_IMPORT":
            # Stage 55: the main field is the CC FBX (Browse / "..." menu).
            # Extra inputs: the CC version (names the output file) and the
            # texture folder to repath into. See PanelScripts/cc_import.py for the
            # whole pipeline.
            cc_row = QtWidgets.QHBoxLayout()
            cc_row.setContentsMargins(25, 0, 0, 0)
            cc_row.addWidget(QtWidgets.QLabel("CC Version:"))
            self.cc_version_field = QtWidgets.QLineEdit("v001")
            self.cc_version_field.setFixedWidth(70)
            self.cc_version_field.setToolTip(
                "The Character Creator version of this FBX. Output file:\n"
                "<Rig Root>/cc_rig/cc_built_<version>.ma  ('3' or 'v3' becomes v003)")
            cc_row.addWidget(self.cc_version_field)
            cc_row.addWidget(QtWidgets.QLabel("Textures:"))
            self.cc_tex_field = QtWidgets.QLineEdit()
            self.cc_tex_field.setPlaceholderText("Folder to repath all textures into (searched recursively)")
            cc_row.addWidget(self.cc_tex_field)
            btn_cc_tex = QtWidgets.QPushButton("📂")
            btn_cc_tex.setFixedWidth(30)
            btn_cc_tex.setToolTip("Browse the texture folder")
            btn_cc_tex.clicked.connect(self._browse_cc_tex_dir)
            cc_row.addWidget(btn_cc_tex)
            main_layout.addLayout(cc_row)

            # Stage 56: meshes to delete from the CC character (e.g. extra
            # clothing / eyelash cards). Deleted after the namespaces are
            # removed, so names are stored WITHOUT a namespace.
            cc_del_row = QtWidgets.QHBoxLayout()
            cc_del_row.setContentsMargins(25, 0, 0, 0)
            cc_del_row.addWidget(QtWidgets.QLabel("Delete Meshes:"))
            self.cc_delete_field = QtWidgets.QLineEdit()
            self.cc_delete_field.setPlaceholderText("Comma-separated, wildcards allowed (e.g. CC_Base_Eye*, Boots)")
            self.cc_delete_field.setToolTip(
                "These meshes are deleted after the import. Namespaces are ignored,\n"
                "because every namespace is removed before this step runs.")
            cc_del_row.addWidget(self.cc_delete_field)
            btn_cc_del_sel = QtWidgets.QPushButton("Get Selected")
            btn_cc_del_sel.setToolTip("Put the selected meshes into the field (namespace stripped).")
            btn_cc_del_sel.clicked.connect(self._cc_delete_from_selection)
            cc_del_row.addWidget(btn_cc_del_sel)
            main_layout.addLayout(cc_del_row)

            cc_row2 = QtWidgets.QHBoxLayout()
            cc_row2.setContentsMargins(25, 0, 0, 0)
            self.chk_cc_new_scene = QtWidgets.QCheckBox("New scene first")
            self.chk_cc_new_scene.setChecked(True)
            self.chk_cc_new_scene.setToolTip(
                "Start from an empty scene so cc_built contains ONLY the CC character.\n"
                "Untick if this step runs after other steps whose results you want kept.")
            cc_row2.addWidget(self.chk_cc_new_scene)
            # Stage 57: where CTRL_faceGUI is moved after the import.
            from ..PanelScripts import cc_import as _cc
            cc_row2.addWidget(QtWidgets.QLabel("Face GUI XYZ:"))
            self.cc_face_gui_field = QtWidgets.QLineEdit(_cc.DEFAULT_FACE_GUI_POS)
            self.cc_face_gui_field.setFixedWidth(150)
            self.cc_face_gui_field.setToolTip("Translate for CTRL_faceGUI after the import: x, y, z")
            cc_row2.addWidget(self.cc_face_gui_field)
            self.lbl_cc_out = QtWidgets.QLabel()
            self.lbl_cc_out.setStyleSheet("color: #888; margin-left: 10px;")
            cc_row2.addWidget(self.lbl_cc_out)
            cc_row2.addStretch()
            main_layout.addLayout(cc_row2)

            # CC project -> FBX (+ QC video) through Character Creator, run in the background.
            cc_ex = QtWidgets.QHBoxLayout()
            cc_ex.setContentsMargins(25, 0, 0, 0)
            cc_ex.addWidget(QtWidgets.QLabel("CC Project:"))
            self.cc_project_field = QtWidgets.QLineEdit()
            self.cc_project_field.setPlaceholderText(".ccProject / .ccAvatar to export (only loaded, never saved)")
            cc_ex.addWidget(self.cc_project_field)
            btn_ccp = QtWidgets.QPushButton("...")
            btn_ccp.setFixedWidth(30)
            btn_ccp.clicked.connect(self._cc_export_browse)
            cc_ex.addWidget(btn_ccp)
            cc_ex.addWidget(QtWidgets.QLabel("QC video:"))
            self.cmb_cc_qc = QtWidgets.QComboBox()
            self.cmb_cc_qc.addItems(["Off", "Male", "Female", "Both"])
            self.cmb_cc_qc.setCurrentText("Both")
            self.cmb_cc_qc.setToolTip("Face-only video of CC's expression animation, saved next to the FBX.")
            cc_ex.addWidget(self.cmb_cc_qc)
            cc_ex.addWidget(QtWidgets.QLabel("Mesh level:"))
            self.cmb_cc_level = QtWidgets.QComboBox()
            self.cmb_cc_level.addItems(["0 - base mesh", "1 - subdivided once", "2 - subdivided twice"])
            self.cmb_cc_level.setCurrentIndex(2)
            self.cmb_cc_level.setToolTip("Mesh detail of the exported FBX (CC's export 'SubD' level). 2 = the studio default.")
            cc_ex.addWidget(self.cmb_cc_level)
            self.btn_cc_export = QtWidgets.QPushButton("Export FBX + QC (CC)")
            self.btn_cc_export.setStyleSheet("background-color: #5a7d2b; color: white; font-weight: bold; padding: 4px 10px;")
            self.btn_cc_export.setToolTip("Starts Character Creator in the background, exports the FBX (Maya preset) into\n"
                                          "<Rig Root>/cc_rig/cc_export and puts the FBX path in the field above.")
            self.btn_cc_export.clicked.connect(self._cc_export_start)
            cc_ex.addWidget(self.btn_cc_export)
            main_layout.addLayout(cc_ex)
            self.lbl_cc_export = QtWidgets.QLabel("")
            self.lbl_cc_export.setStyleSheet("color: #9ad0c8; margin-left: 25px;")
            main_layout.addWidget(self.lbl_cc_export)
            self.bar_cc_export = QtWidgets.QProgressBar()
            self.bar_cc_export.setRange(0, 100)
            self.bar_cc_export.setFixedHeight(14)
            self.bar_cc_export.setStyleSheet("QProgressBar{margin-left:25px;margin-right:12px;border:1px solid #444;border-radius:3px;"
                                             "background:#1d1d1d;color:#ddd;font-size:10px;text-align:center;}"
                                             "QProgressBar::chunk{background:#2bb3a6;border-radius:2px;}")
            self.bar_cc_export.hide()
            main_layout.addWidget(self.bar_cc_export)
            self._cc_job = None
            self._cc_qc_win = None
            self._cc_qc_shown = False
            self.cc_version_field.textChanged.connect(self._update_cc_output_label)
            self._update_cc_output_label()

        if p_type in self.STEP_PANEL_TYPES:
            self._build_steps_ui(main_layout)
        if p_type == "JOINT_POS":
            self._build_joint_pos_ui(main_layout)
        if p_type == "BREATHING":
            self._build_breathing_ui(main_layout)
        if p_type == "FAN_STRETCHY":
            self._build_fan_stretchy_ui(main_layout)
        if p_type == "FAN_STRETCHY_SAVE":
            self.field.setPlaceholderText("Fan + Stretchy data file (empty = newest in the Script folder). LOAD FAN DATA applies it; save from the '...' menu.")
        if p_type == "FACIAL_EXTRACT":
            self._build_facial_extract_ui(main_layout)

        if p_type in ("DELETE_OBJ", "ZERO_OUT"):
            # One name field, reused for both types - Delete removes
            # whatever's listed, Zero Out builds an offset group above
            # each one and resets its own transform - see execute() below.
            # self.field (the generic path/code field built above) means
            # nothing for either type, so it's hidden.
            self.field.setVisible(False)
            target_layout = QtWidgets.QHBoxLayout()
            target_layout.setContentsMargins(25, 0, 0, 0)
            label_txt = "Object(s) to Delete:" if p_type == "DELETE_OBJ" else "Object(s)/Control(s) to Zero:"
            target_layout.addWidget(QtWidgets.QLabel(label_txt))
            self.target_field = QtWidgets.QLineEdit()
            self.target_field.setPlaceholderText("Comma-separated object/control names...")
            if p_type == "ZERO_OUT":
                self.target_field.setToolTip(
                    "For each object: creates an offset group ('<name>_offset') "
                    "that holds its current position/rotation/scale, parents "
                    "the object under it, then resets the object's own "
                    "translate/rotate/scale to 0/0/0, 0/0/0, 1/1/1 - the "
                    "object doesn't move, but its channels read clean "
                    "defaults again, same as a freshly-built control.")
            btn_get_sel_tgt = QtWidgets.QPushButton("Get Selected")
            btn_get_sel_tgt.setToolTip("Store the currently selected object(s) into this field.")
            btn_get_sel_tgt.clicked.connect(lambda: self._get_selection_into(self.target_field))
            btn_select_tgt = QtWidgets.QPushButton("🎯 Select")
            btn_select_tgt.setToolTip("Select the object(s) listed in this field in the viewport.")
            btn_select_tgt.clicked.connect(lambda: self._select_field_objects(self.target_field))
            target_layout.addWidget(self.target_field)
            target_layout.addWidget(btn_get_sel_tgt)
            target_layout.addWidget(btn_select_tgt)
            main_layout.addLayout(target_layout)

        if p_type == "PARENT_OBJ":
            # Two name fields - self.field (the generic path/code field
            # built above) means nothing here either, so it's hidden too.
            self.field.setVisible(False)
            child_layout = QtWidgets.QHBoxLayout()
            child_layout.setContentsMargins(25, 0, 0, 0)
            child_layout.addWidget(QtWidgets.QLabel("Child(ren):"))
            self.child_field = QtWidgets.QLineEdit()
            self.child_field.setPlaceholderText("Comma-separated object name(s) to parent...")
            btn_get_sel_child = QtWidgets.QPushButton("Get Selected")
            btn_get_sel_child.setToolTip("Store the currently selected object(s) into this field.")
            btn_get_sel_child.clicked.connect(lambda: self._get_selection_into(self.child_field))
            btn_select_child = QtWidgets.QPushButton("🎯 Select")
            btn_select_child.setToolTip("Select the object(s) listed in this field in the viewport.")
            btn_select_child.clicked.connect(lambda: self._select_field_objects(self.child_field))
            child_layout.addWidget(self.child_field)
            child_layout.addWidget(btn_get_sel_child)
            child_layout.addWidget(btn_select_child)
            main_layout.addLayout(child_layout)

            parent_layout = QtWidgets.QHBoxLayout()
            parent_layout.setContentsMargins(25, 0, 0, 0)
            parent_layout.addWidget(QtWidgets.QLabel("Parent:"))
            self.parent_field = QtWidgets.QLineEdit()
            self.parent_field.setPlaceholderText("Object to parent the child(ren) under...")
            btn_get_sel_parent = QtWidgets.QPushButton("Get Selected")
            btn_get_sel_parent.setToolTip("Store the currently selected object into this field.")
            btn_get_sel_parent.clicked.connect(lambda: self._get_selection_into(self.parent_field))
            btn_select_parent = QtWidgets.QPushButton("🎯 Select")
            btn_select_parent.setToolTip("Select the object listed in this field in the viewport.")
            btn_select_parent.clicked.connect(lambda: self._select_field_objects(self.parent_field))
            parent_layout.addWidget(self.parent_field)
            parent_layout.addWidget(btn_get_sel_parent)
            parent_layout.addWidget(btn_select_parent)
            main_layout.addLayout(parent_layout)

        if p_type == "INSTANCE_OBJ":
            # Instances the object below at a set of preset transform
            # offsets (see workspace.create_instances_logic -
            # INSTANCE_DEFAULT_TRANSFORMS - ported from the user's own
            # create_and_transform_instances_by_name script). self.field/
            # func_field above (shown - NOT hidden, unlike DELETE_OBJ/
            # ZERO_OUT/PARENT_OBJ) double as an OPTIONAL custom script
            # override, same convention as a SCRIPT panel.
            self.field.setPlaceholderText(
                "Optional: custom script/path that sets a 'transforms' list "
                "- leave empty for the built-in 3-instance preset...")
            self.field.setToolTip(
                "Optional custom Python script (a .py path, or raw pasted "
                "code) that leaves a 'transforms' variable behind - a list "
                "of {'tx','ty','tz','rx','ry','rz'} dicts, one per instance "
                "to create - used instead of the built-in 3-instance preset "
                "when given. Leave empty to just use the preset.")

            inst_target_layout = QtWidgets.QHBoxLayout()
            inst_target_layout.setContentsMargins(25, 0, 0, 0)
            inst_target_layout.addWidget(QtWidgets.QLabel("Object to Instance:"))
            self.target_field = QtWidgets.QLineEdit()
            self.target_field.setPlaceholderText("Object name to instance (e.g. parshuram_a_geo)...")
            btn_get_sel_inst = QtWidgets.QPushButton("Get Selected")
            btn_get_sel_inst.setToolTip("Store the currently selected object into this field.")
            btn_get_sel_inst.clicked.connect(lambda: self._get_selection_into(self.target_field))
            btn_select_inst = QtWidgets.QPushButton("🎯 Select")
            btn_select_inst.setToolTip("Select the object listed in this field in the viewport.")
            btn_select_inst.clicked.connect(lambda: self._select_field_objects(self.target_field))
            inst_target_layout.addWidget(self.target_field)
            inst_target_layout.addWidget(btn_get_sel_inst)
            inst_target_layout.addWidget(btn_select_inst)
            main_layout.addLayout(inst_target_layout)

            inst_del_layout = QtWidgets.QHBoxLayout()
            inst_del_layout.setContentsMargins(25, 0, 0, 0)
            self.btn_delete_instances = QtWidgets.QPushButton("🗑 Delete All Instances")
            self.btn_delete_instances.setToolTip(
                "Deletes every instance THIS panel has created, however many "
                "times it's been run - each instance is tagged with a "
                "hidden attribute when created, so this finds them all even "
                "after a save/reload, not just the most recent Run.")
            self.btn_delete_instances.setStyleSheet("background-color: #452a29; color: white;")
            self.btn_delete_instances.clicked.connect(self.delete_created_instances)
            inst_del_layout.addWidget(self.btn_delete_instances)
            inst_del_layout.addStretch()
            main_layout.addLayout(inst_del_layout)

        if p_type == "NOTE":
            # Purely informational - not a build step at all (execute()
            # below no-ops for NOTE). The common file/run/cache widgets
            # built above stay alive (never removed) so every other method
            # on this class, and every generic per-panel save/load/copy/
            # paste call elsewhere (workspace.py's get_current_pipeline_data/
            # load_pipeline_from_file, copy_panel/paste_panel below), still
            # finds real objects to work with instead of needing its own
            # NOTE special-case for them - they're just hidden here, since
            # none of them mean anything for a note.
            self.field.setVisible(False)
            self.btn_run.setVisible(False)
            self.btn_reset_err.setVisible(False)
            self.btn_cache_rem.setVisible(False)
            self.btn_cache_save.setVisible(False)
            self.btn_cache_run.setVisible(False)
            self.chk_cache.setVisible(False)

            # Defaults ("in default also you can decide") - text/background
            # color and text size are all still fully user-adjustable per
            # note, just from the "..." (More Options) menu now rather
            # than a dedicated toolbar row - see show_context_menu below.
            self.note_text_color = "#ffffff"
            self.note_bg_color = "#1a1a2e"
            self.note_font_size = 20
            self.note_height = 90

            self.note_edit = QtWidgets.QPlainTextEdit()
            self.note_edit.setPlaceholderText(
                "Write a note here for anyone reading this Rig Build Workspace - "
                "what's happening, what's left, anything worth flagging...")
            self.note_edit.setFixedHeight(self.note_height)
            self.note_edit.setToolTip(
                "Free-text note - purely informational, never part of the build.")
            main_layout.addWidget(self.note_edit)

            # Drag to resize this note's height - vertical only, never the
            # panel's width (that's always fixed to the workspace column).
            self.note_resize_handle = _NoteVerticalResizeHandle(self.note_edit, on_resize=self._set_note_height)
            main_layout.addWidget(self.note_resize_handle)

            self._apply_note_style()

        btn_dots.clicked.connect(self.show_context_menu)
        self.btn_run.clicked.connect(self.on_btn_run_clicked)
        self.btn_del.clicked.connect(lambda: self.workspace.delete_panel(self))

        # Stage 49: collapse toggle - must run last, once every row
        # this panel type adds has been put into main_layout.
        self._init_collapse(main_layout, header_layout)

    def update_style(self):
        accent = getattr(self, 'accent', '#2bb5a8')
        self.setStyleSheet(
            f"SortablePanel {{ background: {self.bg_color}; border: {self._border_css()};"
            f" border-left: 4px solid {accent}; border-radius: 5px; margin-top: 5px; }}"
            f" SortablePanel:hover {{ border: {self._border_css('#555')}; border-left: 4px solid {accent}; }}")

    def change_color(self):
        current_color = QtGui.QColor(self.bg_color)
        color = QtWidgets.QColorDialog.getColor(current_color, self.workspace.main_window, "Choose Panel Color")
        if color.isValid():
            self.bg_color = color.name()
            self.update_style()

    def _apply_note_style(self):
        """NOTE panels only: (re)style the note's own text box from
        self.note_text_color/note_bg_color/note_font_size - separate from
        update_style() above, which only ever touches the panel's outer
        QFrame chrome (background/border), not anything inside it."""
        if not hasattr(self, "note_edit"):
            return
        self.note_edit.setStyleSheet(
            f"QPlainTextEdit {{ background: {self.note_bg_color}; color: {self.note_text_color};"
            f" border: 1px solid #333; border-radius: 3px; padding: 6px;"
            f" font-size: {self.note_font_size}px; }}")

    def change_note_text_color(self):
        current_color = QtGui.QColor(self.note_text_color)
        color = QtWidgets.QColorDialog.getColor(current_color, self.workspace.main_window, "Choose Note Text Color")
        if color.isValid():
            self.note_text_color = color.name()
            self._apply_note_style()

    def change_note_bg_color(self):
        current_color = QtGui.QColor(self.note_bg_color)
        color = QtWidgets.QColorDialog.getColor(current_color, self.workspace.main_window, "Choose Note Background Color")
        if color.isValid():
            self.note_bg_color = color.name()
            self._apply_note_style()

    def change_note_font_size(self, value):
        self.note_font_size = value
        self._apply_note_style()

    def _set_note_height(self, height):
        self.note_height = height

    def populate_versions_menu(self, switch_menu):
        v_actions = {}
        base_path = self.path().strip()
        if not base_path:
            switch_menu.setEnabled(False)
            return v_actions
            
        dir_name = os.path.dirname(base_path)
        if not os.path.exists(dir_name):
            switch_menu.setEnabled(False)
            return v_actions
            
        # Every file of the same kind in this folder (newest first, with its saved date) - the name does not have to
        # match or carry a version number.
        from ..utils import version_check, version_label
        versions = [f.replace('\\', '/') for _t, f in version_check.folder_files(base_path, fresh=True)]
        if not versions:
            switch_menu.setEnabled(False)
        else:
            cur = base_path.replace('\\', '/')
            for v in versions:
                v_actions[switch_menu.addAction(version_label(v, mark=(v == cur)))] = v

        return v_actions

    def save_versioned_data(self, overwrite=False):
        current_path = self.path().strip()
        if not current_path:
            # First save on this panel (Stage 16, request #3): ask where,
            # instead of just erroring - and make sure whatever's picked
            # ends up with the right extension for this panel's data.
            current_path = self.prompt_first_save_path()
            if not current_path:
                return  # user cancelled the Save As dialog
            self.field.setText(self.workspace.relativize_path(current_path))

        if self.p_type in ("JSON", "TWEAKER"):
            # mgear.core.skin.exportSkin() hard-rejects any extension other
            # than .gSkin/.jSkin (it will warn "Not valid file extension for:
            # ..." and silently not write the file). Panels saved/typed with
            # a plain .json - which the Save dialog's own filter offers as a
            # choice - would otherwise pass that check and fail on export, and
            # keep failing on every subsequent versioned save. Normalize here,
            # before computing the versioned path, so the corrected extension
            # is what get_versioned_path() and the field both use from now on.
            root, ext = os.path.splitext(current_path)
            if ext.lower() not in (".jskin", ".gskin"):
                current_path = root + ".jSkin"
                self.field.setText(self.workspace.relativize_path(current_path))

        save_path = current_path
        if not overwrite:
            save_path = get_versioned_path(current_path, get_latest=False)

        if self.p_type == "JSON":
            try:
                from ..utils import find_mesh_skincluster, fast_export_skin
                meshes = [m.strip() for m in self.mesh_field.text().split(",") if m.strip()]
                sel = meshes if meshes else cmds.ls(sl=True)
                if not sel:
                    om.MGlobal.displayError("Select a skinned mesh (or fill the Meshes field) before saving skin.")
                    return
                # Use cmds.select (not pm.select): pymel's select can trigger a
                # spurious "Cannot find Maya documentation" error on installs
                # without the docs package.
                missing = [m for m in sel if not cmds.objExists(m)]
                if missing:
                    om.MGlobal.displayError("These objects don't exist in the scene: {}".format(", ".join(missing)))
                    return
                cmds.select(sel, replace=True)

                # Stage 16, request #1: the naming-convention check used to
                # run once at KRT launch, scanning the whole scene. It's
                # scoped here to just the mesh(es) this export is actually
                # about to touch instead.
                prompt_skincluster_naming_check(
                    self.workspace.main_window, sel,
                    show_popup=self.naming_popup_enabled())

                # If Joints was left empty, capture the influences that are
                # actually bound right now, so this panel remembers the
                # intended influence set for future Bind All / re-import.
                if hasattr(self, 'joints_field') and not self.joints_field.text().strip():
                    captured = []
                    seen = set()
                    for m in sel:
                        skc = find_mesh_skincluster(m)
                        if not skc:
                            continue
                        for j in (cmds.skinCluster(skc, query=True, influence=True) or []):
                            if j not in seen:
                                seen.add(j); captured.append(j)
                    if captured:
                        self.joints_field.setText(",".join(captured))

                try:
                    # fast_export_skin() (utils.py) - same .jSkin file mgear's
                    # own exportSkin() would write, just fast on heavy meshes
                    # (see the "Fast SkinCluster save/import" section there);
                    # falls back to mgear's exporter itself on any error.
                    fast_export_skin(save_path)
                except Exception as ex:
                    # The "Cannot find Maya documentation" message is non-fatal;
                    # if the skin file was actually written, accept the export.
                    if "documentation" not in str(ex).lower() or not os.path.isfile(save_path):
                        raise
                    cmds.warning("[KRT] Ignored a non-fatal Maya docs warning during skin export.")
                if not os.path.isfile(save_path):
                    raise RuntimeError(
                        "Skin file was not written. Make sure the selected mesh(es) actually have a skinCluster.")
                self.field.setText(self.workspace.relativize_path(save_path))
                cmds.warning(f"Skin exported successfully to: {save_path}")
            except Exception as e:
                om.MGlobal.displayError(f"Failed to export skin: {e}")

        elif self.p_type == "FAN_STRETCHY_SAVE":
            from ..PanelScripts.fan_stretchy import tool as _fs
            try:
                n_fan, n_str = _fs.save(save_path, merge_from=self.path().strip())
                self.field.setText(self.workspace.relativize_path(save_path))
                cmds.warning("Fan + Stretchy data saved (%d fan, %d stretchy values): %s" % (n_fan, n_str, save_path))
            except Exception as e:
                om.MGlobal.displayError("Failed to save Fan + Stretchy data: {}".format(e))

        elif self.p_type == "JOINT_POS":
            from ..PanelScripts import joint_positions as jp
            try:
                jp.save(save_path, self.jp_root_field.text().strip() or jp.DEFAULT_ROOT)
                self.field.setText(self.workspace.relativize_path(save_path))
                cmds.warning("Joint positions saved to: " + save_path)
            except Exception as e:
                om.MGlobal.displayError("Failed to save joint positions: {}".format(e))

        elif self.p_type == "SHAPES":
            pattern = self.pattern_field.text()
            try:
                # Use the path the exporter reports it wrote, not the one we
                # asked for - they are the same now, but the field must never
                # drift from the file on disk again.
                written = export_control_shapes(save_path, search_pattern=pattern)
                if not written:
                    om.MGlobal.displayError(
                        f"Failed to export shapes - nothing matched the pattern '{pattern}'.")
                    return
                self.field.setText(self.workspace.relativize_path(written))
                cmds.warning(f"Shapes exported successfully to: {written}")
            except Exception as e:
                om.MGlobal.displayError(f"Failed to export shapes: {e}")

        elif self.p_type == "MATERIAL":
            meshes = [m.strip() for m in self.mesh_field.text().split(",") if m.strip()]
            try:
                result = export_material_data(save_path, meshes=meshes if meshes else None)
                if result:
                    written = result if isinstance(result, str) else save_path
                    self.field.setText(self.workspace.relativize_path(written))
                    cmds.warning(f"Material exported successfully to: {written}")
                else:
                    om.MGlobal.displayError("Failed to export material - nothing to save (select mesh(es) or fill the Meshes field first).")
            except Exception as e:
                om.MGlobal.displayError(f"Failed to export material: {e}")

        elif self.p_type == "TWEAKER":
            try:
                from ..utils import find_mesh_skincluster, fast_export_skin
                # The panel-level Meshes field is the authoritative target
                # list once it's filled (auto-filled by _execute_tweaker on
                # a successful Create, or set by hand / Get Selected). Only
                # fall back to re-deriving it from the vertex groups when
                # it's empty, e.g. an older session/panel that never ran
                # Create through this version of the panel yet.
                meshes = [m.strip() for m in self.mesh_field.text().split(",") if m.strip()]
                if meshes:
                    targets = meshes
                else:
                    # Stage 21: aggregate vertex names/additional meshes across
                    # EVERY vertex group on this panel, so Save Skin covers
                    # every group's tweaker meshes in one export, not just the
                    # first group.
                    vertex_names = []
                    additional_meshes = []
                    for group in self.tweaker_groups:
                        vertex_names.extend(v.strip() for v in group.vertex_field.text().split(",") if v.strip())
                        additional_meshes.extend(m.strip() for m in group.mesh_field.text().split(",") if m.strip())
                    targets = self.workspace.get_tweaker_target_meshes(vertex_names, additional_meshes)
                if not targets:
                    om.MGlobal.displayError(
                        "No Tweaker mesh(es) found for the current Vertices/Additional Meshes "
                        "- run Create first.")
                    return
                missing = [t for t in targets if not cmds.objExists(t)]
                if missing:
                    om.MGlobal.displayError("These Tweaker meshes don't exist: {}".format(", ".join(missing)))
                    return
                cmds.select(targets, replace=True)
                prompt_skincluster_naming_check(
                    self.workspace.main_window, targets,
                    show_popup=self.naming_popup_enabled())
                try:
                    fast_export_skin(save_path)
                except Exception as ex:
                    if "documentation" not in str(ex).lower() or not os.path.isfile(save_path):
                        raise
                    cmds.warning("[KRT] Ignored a non-fatal Maya docs warning during skin export.")
                if not os.path.isfile(save_path):
                    raise RuntimeError("Skin file was not written.")
                self.field.setText(self.workspace.relativize_path(save_path))
                if not meshes:
                    # Keep the Meshes field in sync with whatever was
                    # actually exported, same as the auto-fill on Create.
                    self.mesh_field.setText(",".join(targets))
                # Joints is auto-filled with every joint actually influencing
                # the exported meshes' skinClusters, same "auto-filled ... on
                # Save if left empty" behavior as the JSON panel.
                if not self.joints_field.text().strip():
                    captured = []
                    seen = set()
                    for m in targets:
                        skc = find_mesh_skincluster(m)
                        if not skc:
                            continue
                        for j in (cmds.skinCluster(skc, query=True, influence=True) or []):
                            if j not in seen:
                                seen.add(j); captured.append(j)
                    if captured:
                        self.joints_field.setText(",".join(captured))
                cmds.warning(f"Tweaker skin exported successfully to: {save_path}")
            except Exception as e:
                om.MGlobal.displayError(f"Failed to export Tweaker skin: {e}")

    def prompt_first_save_path(self):
        """Stage 16, request #3: the first time a skinCluster/Tweaker/
        Control-Shapes panel is saved and it has no path yet, ask where to
        save instead of just erroring - and make sure the chosen path ends
        up with the right extension for what's being saved, appending one
        if the user typed a bare name without it. Returns the chosen path,
        or "" if the dialog was cancelled."""
        if self.p_type in ("JSON", "TWEAKER"):
            default_ext = ".jSkin"
            ff = "Skin (*.jSkin *.gSkin *.json);;All Files (*.*)"
            caption = "Save Skin As"
            default_name = "skinCluster" + default_ext
        elif self.p_type == "JOINT_POS":
            default_ext = ".json"
            ff = "Joint Positions (*.json);;All Files (*.*)"
            caption = "Save Joint Positions As"
            default_name = "joint_positions_v001" + default_ext
        elif self.p_type in ("FAN_STRETCHY", "FAN_STRETCHY_SAVE"):
            default_ext = ".json"
            ff = "Fan + Stretchy data (*.json);;All Files (*.*)"
            caption = "Save Fan + Stretchy Data As"
            default_name = "fanStretchy_v001" + default_ext
        elif self.p_type == "SHAPES":
            default_ext = ".json"
            ff = "Control Shapes (*.json);;All Files (*.*)"
            caption = "Save Control Shapes As"
            default_name = "controlShapes" + default_ext
        elif self.p_type == "MATERIAL":
            default_ext = ".json"
            ff = "Material (*.json);;All Files (*.*)"
            caption = "Save Material As"
            default_name = "material" + default_ext
        else:
            return ""

        start_dir = self.get_start_dir()
        if not start_dir:
            # Nothing typed in the field yet to derive a folder from -
            # default next to wherever this session's own KRT json lives,
            # same convenience the auto-managed Guide Path already gets.
            session_path = getattr(self.workspace, "session_path", "") or ""
            if session_path:
                start_dir = os.path.dirname(session_path)
        if not start_dir or not os.path.exists(start_dir):
            start_dir = os.path.expanduser("~")

        res = file_dialog2(
            fileFilter=ff, dialogStyle=2, fileMode=0, caption=caption,
            startingDirectory=os.path.join(start_dir, default_name).replace("\\", "/"))
        if not res:
            return ""
        path = res[0]
        if not os.path.splitext(path)[1]:
            path += default_ext
        elif self.p_type in ("JSON", "TWEAKER") and os.path.splitext(path)[1].lower() not in (".jskin", ".gskin"):
            # The Save dialog's own filter offers ".json" as a pickable
            # option for skin panels, but mgear.core.skin.exportSkin() only
            # accepts .gSkin/.jSkin - swap it here too so a fresh pick never
            # needs the save_versioned_data() fallback to catch it.
            path = os.path.splitext(path)[0] + default_ext
        return path

    def _add_new_panel(self, title, p_type, default_val, offset):
        container = self.workspace.get_current_lod_container()
        if not container: return
        idx = container.layout.indexOf(self) + offset
        if p_type == "MODULE":
            self.workspace.add_module_panel(title, index=idx)
        elif p_type == "LOD_LOADER":
            self.workspace.add_lod_loader_panel(title, index=idx)
        else:
            self.workspace.add_panel(title, p_type, default_val, index=idx)

    # ── Stage 55: CC Import panel helpers ─────────────────────────────
    def _cc_output_path(self):
        from ..PanelScripts import cc_import
        root = self.workspace.rig_root() if hasattr(self.workspace, "rig_root") else ""
        return cc_import.output_path(root or "<Rig Root>", self.cc_version_field.text())

    def _update_cc_output_label(self, *_):
        if hasattr(self, "lbl_cc_out"):
            self.lbl_cc_out.setText("→ " + self._cc_output_path())

    # -- CC project -> QC video review -> FBX (background thread, see PanelScripts/cc_fbx_export.py) --
    def _cc_export_browse(self):
        res = file_dialog2(fm=1, caption="Select CC project", ff="CC files (*.ccProject *.ccAvatar);;All files (*.*)")
        if res:
            self.cc_project_field.setText(res[0])

    @staticmethod
    def _is_shared_path(path):
        """True for a UNC path or a network drive (another PC can see it)."""
        try:
            import ctypes
            if path.startswith("\\\\") or path.startswith("//"):
                return True
            drive = os.path.splitdrive(os.path.abspath(path))[0] + "\\"
            return ctypes.windll.kernel32.GetDriveTypeW(drive) == 4
        except Exception:
            return False

    def _cc_pick_remote_user(self):
        """No Character Creator here: list the online KRT users who have it and ask who should do it."""
        chat = getattr(self.workspace.main_window, "chat", None)
        if chat is None or not chat.store.available():
            QtWidgets.QMessageBox.warning(self, "Character Creator", "Character Creator is not installed on this PC and the KRT chat "
                                          "(needed to find other users) is not reachable.")
            return None
        allp = chat.store.people_cc()
        people = [(u, ) for u, (online, cc) in sorted(allp.items()) if online and cc]
        if not people:
            old = sorted(u for u, (online, cc) in allp.items() if online and cc is None)
            msg = "Character Creator is not installed on this PC, and no online KRT user with Character Creator was found right now."
            if old:
                msg += ("\n\nOnline but cannot report Character Creator (their KRT is old - they need to update KRT and restart Maya):\n  "
                        + ", ".join(old))
            QtWidgets.QMessageBox.information(self, "Character Creator", msg)
            return None
        names = [u for (u, ) in people]
        user, ok = QtWidgets.QInputDialog.getItem(self, "Request Character Creator export",
                                                  "Character Creator is not installed on this PC.\nWho should run it? (online users with CC)",
                                                  names, 0, False)
        return (user, chat.store.me) if ok and user else None

    def _cc_export_start(self):
        from ..PanelScripts import cc_fbx_export
        if self._cc_job is not None and not self._cc_job.done:
            cmds.warning("[KRT CC] An export is already running.")
            return
        root = self.workspace.rig_root() if hasattr(self.workspace, "rig_root") else ""
        if not root:
            cmds.warning("[KRT CC] Rig Root is not set - the FBX is saved under <Rig Root>/cc_rig/cc_export.")
            return
        proj = self.workspace.resolve_path(self.cc_project_field.text()) if self.cc_project_field.text() else ""
        name = os.path.splitext(os.path.basename(proj))[0] or "cc_character"
        out_dir = os.path.join(root, "cc_rig", "cc_export")
        qc = self.cmb_cc_qc.currentText()
        lvl = self.cmb_cc_level.currentIndex()
        try:
            if cc_fbx_export.local_available():
                self._cc_job = cc_fbx_export.start(proj, out_dir, name, qc, lvl)
            else:
                pick = self._cc_pick_remote_user()
                if not pick:
                    return
                if not self._is_shared_path(out_dir):
                    QtWidgets.QMessageBox.warning(self, "Character Creator", "The output folder is not on a shared drive, so the other "
                                                  "user's PC cannot write the FBX there:\n" + out_dir)
                    return
                self._cc_job = cc_fbx_export.start_remote(pick[0], pick[1], proj, out_dir, name, qc, lvl)
        except Exception as e:
            self.lbl_cc_export.setText("<span style='color:#e57373'>%s</span>" % e)
            cmds.warning("[KRT CC] " + str(e))
            return
        self._cc_qc_shown = False
        self._cc_qc_win = None
        self.btn_cc_export.setEnabled(False)
        self._cc_timer = QtCore.QTimer(self)
        self._cc_timer.setInterval(1000)
        self._cc_timer.timeout.connect(self._cc_export_poll)
        self._cc_timer.start()
        self._cc_export_poll()

    def _cc_show_qc(self, job):
        try:
            from .cc_qc_window import CcQcWindow
            win = CcQcWindow(job.videos, self.window())
            self._cc_qc_win = win
            win.finished.connect(lambda *_: self._cc_qc_done(job, win))
            win.show()
            win.raise_()
            win.activateWindow()
            cmds.warning("[KRT CC] QC window opened (%d video(s))." % len(job.videos))
        except Exception:
            import traceback
            traceback.print_exc()
            cmds.warning("[KRT CC] QC window failed - using the simple question box instead.")
            # fallback so the CC PC is never left waiting: play in the system player and ask
            try:
                for v in job.videos:
                    os.startfile(v)
            except Exception:
                pass
            box = QtWidgets.QMessageBox(self.window())
            box.setWindowTitle("CC face QC")
            box.setText("Check the face videos (opened in your video player):\n\n" + "\n".join(job.videos) +
                        "\n\nOK exports the FBX. Reject exports nothing.")
            ok = box.addButton("QC OK - Export FBX", QtWidgets.QMessageBox.AcceptRole)
            box.addButton("Reject", QtWidgets.QMessageBox.RejectRole)
            box.setModal(False)
            box.buttonClicked.connect(lambda b: setattr(job, "decision", "ok" if b is ok else "reject"))
            self._cc_qc_box = box
            box.show()

    def _cc_qc_done(self, job, win):
        job.decision = win.decision or "reject"
        self._cc_qc_win = None

    def _cc_export_poll(self):
        from ..PanelScripts import cc_fbx_export
        job = self._cc_job
        if job is None:
            return
        el = int(time.time() - job.t0)
        if job.phase == "qc_ready" and not self._cc_qc_shown and job.decision is None:
            self._cc_qc_shown = True
            self._cc_show_qc(job)
        if not job.done:
            txt = "%s   (%d:%02d)" % (job.status, el // 60, el % 60)
            self.lbl_cc_export.setText(txt)
            self.bar_cc_export.setValue(int(cc_fbx_export.progress(job)))
            self.bar_cc_export.show()
            return
        self._cc_timer.stop()
        self.bar_cc_export.setValue(100)
        QtCore.QTimer.singleShot(2500, self.bar_cc_export.hide)
        self.btn_cc_export.setEnabled(True)
        if job.error:
            self.lbl_cc_export.setText("<span style='color:#e57373'>CC export failed: %s</span>" % job.error)
            cmds.warning("[KRT CC] CC export failed: " + job.error)
            return
        if job.phase == "rejected" or not job.fbx:
            self.lbl_cc_export.setText("QC rejected - nothing was exported.")
            return
        self.field.setText(self.workspace.relativize_path(job.fbx.replace("\\", "/")))
        msg = "Done: FBX %ds" % job.t_fbx
        if job.t_video:
            msg += " (QC render %ds, temporary videos deleted)" % job.t_video
        self.lbl_cc_export.setText(msg + "  -  " + job.fbx)
        cmds.warning("[KRT CC] " + msg + " -> " + job.fbx)

    def _cc_delete_from_selection(self):
        """'soldier1:grp|soldier1:Boots' -> 'Boots': take the leaf of the DAG
        path, then drop the namespace, since namespaces are gone by the
        time the delete step runs."""
        sel = cmds.ls(selection=True, long=True) or []
        names = []
        for n in sel:
            short = n.split("|")[-1].split(":")[-1]
            if short not in names:
                names.append(short)
        if not names:
            cmds.warning("[KRT CC] Select the meshes to delete first.")
            return
        self.cc_delete_field.setText(", ".join(names))

    def _cc_save_overwrite(self):
        """... menu: write the CURRENT scene to cc_built_<version>.ma, e.g.
        after fixing something by hand - no import/cleanup is re-run."""
        from ..PanelScripts import cc_import
        root = self.workspace.rig_root()
        if not root:
            cmds.warning("[KRT CC] Rig Root is not set.")
            return
        path = cc_import.output_path(root, self.cc_version_field.text())
        cc_import.export_ma(path)
        cmds.warning("[KRT CC] Saved current scene -> " + path)

    def _browse_cc_tex_dir(self):
        kwargs = {"fm": 3, "caption": "Select Texture Folder"}
        start = self.workspace.resolve_path(self.cc_tex_field.text()) or self.get_start_dir()
        if start and os.path.isdir(start):
            kwargs["dir"] = start
        res = file_dialog2(**kwargs)
        if res:
            self.cc_tex_field.setText(self.workspace.relativize_path(res[0]))

    # ── STEPS panels: JOINT TRANSFER (Stage 60), FINGER FIX (Stage 61) ────
    # One row per step of the panel's module (its STEPS list): tick = part of
    # RUN / the build, > = run just that step now, then a status mark. The
    # steps share state inside the module, so you can run a few, adjust the
    # scene by hand, and carry on. A new steps panel type = one entry in
    # STEP_PANEL_TYPES + its option widgets in _build_steps_options().
    STEP_PANEL_TYPES = ("JOINT_TRANSFER", "FINGER_FIX")
    # Panels whose main path field holds a real file: they get the red/green latest-version colour and the
    # left-click "Versions" button.
    VERSIONED_FIELD_TYPES = ("SCRIPT", "GLOBAL_SCRIPT", "IMPORT_3D", "IMPORT_LOD", "IMPORT_BLEND", "CC_IMPORT",
                             "JSON", "TWEAKER", "SHAPES", "MATERIAL", "JOINT_POS", "JOINT_TRANSFER", "FAN_STRETCHY_SAVE")
    _STEP_STATE_STYLE = {"": ("", "#888"), "running": ("...", "#ffca28"),
                         "ok": ("\u2714", "#4CAF50"), "error": ("\u2718", "#f44336")}

    def _steps_module(self):
        if self.p_type == "JOINT_TRANSFER":
            from ..PanelScripts import joint_transfer as mod
        else:
            from ..PanelScripts import finger_fix as mod
        return mod

    def _build_steps_ui(self, main_layout):
        mod = self._steps_module()
        self._build_steps_options(main_layout, mod)
        grid = QtWidgets.QGridLayout()
        grid.setContentsMargins(25, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(2)
        self.step_checks, self.step_status = {}, {}
        per_col = (len(mod.STEPS) + 1) // 2           # two columns
        for i, (key, label) in enumerate(mod.STEPS):
            chk = QtWidgets.QCheckBox(label)
            chk.setChecked(True)
            chk.setToolTip("Included when the panel runs (RUN / full build).")
            btn = QtWidgets.QPushButton("\u25B6")
            btn.setFixedSize(26, 22)
            btn.setToolTip("Run only this step now")
            btn.clicked.connect(lambda _=False, k=key: self._steps_run_single(k))
            status = QtWidgets.QLabel()
            status.setFixedWidth(18)
            hbox = QtWidgets.QHBoxLayout()
            hbox.setSpacing(4)
            hbox.addWidget(btn)
            hbox.addWidget(status)
            hbox.addWidget(chk)
            hbox.addStretch()
            grid.addLayout(hbox, i % per_col, (i // per_col) * 3)
            self.step_checks[key], self.step_status[key] = chk, status
        main_layout.addLayout(grid)

    def _build_steps_options(self, main_layout, mod):
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(25, 0, 0, 0)
        if self.p_type == "JOINT_TRANSFER":
            # main field = sphere JSON; extra field = the reference .ma
            self.field.setPlaceholderText("Sphere JSON (empty = " + mod.SPHERE_JSON + ")")
            row.addWidget(QtWidgets.QLabel("Reference:"))
            self.step_ref_field = QtWidgets.QLineEdit()
            self.step_ref_field.setPlaceholderText("empty = " + mod.REFERENCE_FILE)
            self.step_ref_field.setToolTip("The FullBodyJntTransfer .ma to reference (namespace %s)" % mod.NAMESPACE)
            row.addWidget(self.step_ref_field)
            btn_ref = QtWidgets.QPushButton("\U0001F4C2")
            btn_ref.setFixedWidth(30)
            btn_ref.setToolTip("Browse the reference .ma")
            btn_ref.clicked.connect(self._browse_step_reference)
            row.addWidget(btn_ref)
        else:
            # main field = the hand rig .ma; extras = namespace + side
            self.field.setPlaceholderText("Hand rig .ma (empty = " + mod.HAND_RIG_FILE + ")")
            row.addWidget(QtWidgets.QLabel("Namespace:"))
            self.step_ns_field = QtWidgets.QLineEdit(mod.NAMESPACE)
            self.step_ns_field.setFixedWidth(130)
            self.step_ns_field.setToolTip("Namespace the hand rig is referenced under")
            row.addWidget(self.step_ns_field)
            row.addWidget(QtWidgets.QLabel("Side:"))
            self.step_side_combo = QtWidgets.QComboBox()
            for text, data in (("Both", "LR"), ("Left only", "L"), ("Right only", "R")):
                self.step_side_combo.addItem(text, data)
            row.addWidget(self.step_side_combo)
            row.addStretch()
        main_layout.addLayout(row)

    def _browse_step_reference(self):
        res = file_dialog2(fm=1, ff="Maya Files (*.ma *.mb);;All Files (*.*)",
                               caption="Select Joint Transfer Reference")
        if res:
            self.step_ref_field.setText(res[0])

    def _steps_options(self):
        main = self.path().strip() or None
        if self.p_type == "JOINT_TRANSFER":
            return {"json_path": main, "ref_path": self.step_ref_field.text().strip() or None}
        return {"ref_path": main, "ns": self.step_ns_field.text().strip(),
                "sides": self.step_side_combo.currentData()}

    def _steps_set_status(self, key, state):
        text, color = self._STEP_STATE_STYLE.get(state, ("", "#888"))
        lbl = self.step_status.get(key)
        if lbl:
            lbl.setText(text)
            lbl.setStyleSheet("color: %s; font-weight: bold;" % color)
        QtWidgets.QApplication.processEvents()

    def _steps_run(self, keys):
        return self._steps_module().run_steps(keys, on_step=self._steps_set_status,
                                              **self._steps_options())

    def _steps_run_single(self, key):
        """One step by hand. A failure uses the panel's normal SHOW ERROR button."""
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            ok, err = self._steps_run([key])
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        if ok:
            self.reset_run_button()
        else:
            self.btn_run.setStyleSheet("background-color: #f44336; color: white; font-weight: bold;")
            self.btn_run.setText("SHOW ERROR")
            self.last_error_msg = err
            self.btn_reset_err.setVisible(True)

    # ── JOINT POSITIONS (Stage 66) ───────────────────────────────────────
    # Field = the joint position file (cc_rig/joint_positions_v###.json).
    # RUN loads it - UNLESS a JOINT TRANSFER or FINGER FIX panel above it is
    # switched on: then the fixes just ran, so RUN saves a NEW version
    # instead. Normal builds: fixes off -> fast load. Model update: tick the
    # fixes on, run everything, the new positions are recorded.
    FIX_PANEL_TYPES = ("JOINT_TRANSFER", "FINGER_FIX")

    def _build_joint_pos_ui(self, main_layout):
        from ..PanelScripts import joint_positions as jp
        self.field.setPlaceholderText("Joint position file - '...' > Save Joint Positions")
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(25, 0, 0, 0)
        row.addWidget(QtWidgets.QLabel("Root joint:"))
        self.jp_root_field = QtWidgets.QLineEdit(jp.DEFAULT_ROOT)
        self.jp_root_field.setFixedWidth(160)
        self.jp_root_field.setToolTip("Every joint under (and including) this one is saved.")
        row.addWidget(self.jp_root_field)
        self.lbl_jp_mode = QtWidgets.QLabel()
        self.lbl_jp_mode.setStyleSheet("color: #888; margin-left: 10px;")
        row.addWidget(self.lbl_jp_mode)
        row.addStretch()
        main_layout.addLayout(row)
        self.lbl_jp_mode.setText("RUN = load (or save a new version when a fix panel above is ON)")

    def _fixes_active_above(self):
        container = self.parentWidget()
        lay = getattr(container, "layout", None)
        lay = lay() if callable(lay) else lay
        if lay is None:
            return []
        on = []
        for i in range(lay.count()):
            w = lay.itemAt(i).widget()
            if w is self:
                break
            if getattr(w, "p_type", None) in self.FIX_PANEL_TYPES and getattr(w, "is_active", False):
                on.append(w.title_edit.text())
        return on

    def _joint_pos_path(self):
        path = self.path().strip()
        if not path:
            root = self.workspace.rig_root() or ""
            path = os.path.join(root, "cc_rig", "joint_positions_v001.json").replace("\\", "/")
        return path

    def _joint_pos_run(self):
        from ..PanelScripts import joint_positions as jp
        try:
            fixes = self._fixes_active_above()
            path = self._joint_pos_path()
            if fixes:
                save_path = get_versioned_path(path, get_latest=False)
                jp.save(save_path, self.jp_root_field.text().strip() or jp.DEFAULT_ROOT)
                self.field.setText(self.workspace.relativize_path(save_path))
                self.lbl_jp_mode.setText("saved new version (fixes ON: {})".format(", ".join(fixes)))
            else:
                if not os.path.isfile(path):
                    path = get_versioned_path(path, get_latest=True)
                jp.load(path)
                self.lbl_jp_mode.setText("loaded " + os.path.basename(path))
            return True, ""
        except Exception:
            return False, traceback.format_exc()

    # -- FAN + STRETCHY (PanelScripts/fan_stretchy) ------------------------------------------------
    def _build_fan_stretchy_ui(self, main_layout):
        # No data-file field here: the build always uses the LATEST data file saved by the
        # "SAVE FAN + STRETCHY DATA" panel (rig Script folder), or the built-in default data if there is none.
        self.field.setVisible(False)
        if hasattr(self, "btn_versions"):
            self.btn_versions.setVisible(False)
        self.field.setPlaceholderText("Data file in the Script folder (saved with a 'Save Fan + Stretchy Data' panel). Empty = default data")
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(25, 0, 0, 0)
        self.fs_checks = {}
        for key, label, tip in (("body", "Body fan", "Fan joints on arms, legs, neck and face (mirrored L -> R)"),
                                ("hand", "Hand fan", "Fan joints on all fingers"),
                                ("stretchy", "Stretchy joints", "Muscle joints: trapezius, deltoid, biceps, triceps")):
            c = QtWidgets.QCheckBox(label)
            c.setChecked(True)
            c.setToolTip(tip)
            row.addWidget(c)
            self.fs_checks[key] = c
        row.addStretch()
        main_layout.addLayout(row)

    def _fan_stretchy_path(self):
        """The data file: the default name inside the rig's Script folder (any spelling); _fan_stretchy_run then takes its newest version."""
        from ..PanelScripts.fan_stretchy import tool as _fs
        return _fs.default_data_path(self.workspace.rig_root() or "")

    def _fan_stretchy_run(self):
        try:
            from ..PanelScripts.fan_stretchy import tool as _fs
            path = self._fan_stretchy_path()
            if path:
                newest = get_versioned_path(path, get_latest=True)      # always the newest saved version
                if newest and os.path.isfile(newest):
                    path = newest
            ok, err = _fs.run(self.fs_checks["body"].isChecked(), self.fs_checks["hand"].isChecked(),
                              self.fs_checks["stretchy"].isChecked(), path if path and os.path.isfile(path) else "")
            return ok, err
        except Exception:
            return False, traceback.format_exc()

    def _fan_stretchy_save_run(self):
        """LOAD FAN DATA (run button of the data panel): apply the saved values of the data file to the fan / stretchy
        joints that already exist in the scene. Saving is done from the panel's '...' menu (Save Fan + Stretchy Data)."""
        try:
            from ..PanelScripts.fan_stretchy import tool as _fs
            path = self.path().strip() or _fs.default_data_path(self.workspace.rig_root() or "")
            if path:
                newest = get_versioned_path(path, get_latest=True)        # the newest saved version
                if newest and os.path.isfile(newest):
                    path = newest
            if not path or not os.path.isfile(path):
                return False, "LOAD FAN DATA: no saved data file found - save one first ('...' menu > Save Fan + Stretchy Data)."
            n = _fs.apply_data(path, True, True, True)
            if n:
                cmds.warning("[KRT] Fan + Stretchy: %d saved values loaded from %s" % (n, os.path.basename(path)))
            else:
                cmds.warning("[KRT] Fan + Stretchy: nothing was loaded from %s - build the fan / stretchy joints first." % os.path.basename(path))
            return True, ""
        except Exception:
            return False, traceback.format_exc()

    # -- FACIAL SHAPE EXTRACT --------------------------------------------------
    def _build_facial_extract_ui(self, main_layout):
        self.field.setVisible(False)
        default_src = self.field.text().strip()
        self.field.setText("")
        for label, attr, tip, ph in (
                ("Source Mesh:", "fe_source_field",
                 "The mesh that carries the facial blendShape (one mesh).", "e.g. geo_x_cc_base_body_lod_0"),
                ("Target Meshes:", "fe_targets_field",
                 "Meshes that receive the extracted shapes, comma-separated. Select them and press Get Selected.",
                 "e.g. geo_x_beard_lod_0, geo_x_hair_lod_0, geo_x_eyebrows_lod_0")):
            row = QtWidgets.QHBoxLayout()
            row.setContentsMargins(25, 0, 0, 0)
            lbl = QtWidgets.QLabel(label)
            lbl.setFixedWidth(95)
            row.addWidget(lbl)
            edit = QtWidgets.QLineEdit()
            edit.setToolTip(tip)
            edit.setPlaceholderText(ph)
            setattr(self, attr, edit)
            row.addWidget(edit)
            btn = QtWidgets.QPushButton("Get Selected")
            btn.clicked.connect(lambda _=False, e=edit: self._get_selection_into(e))
            row.addWidget(btn)
            btn_sel = QtWidgets.QPushButton("Select")
            btn_sel.setToolTip("Select the mesh(es) listed in this field in the viewport (to check what is added).")
            btn_sel.clicked.connect(lambda _=False, e=edit: self._select_field_objects(e))
            row.addWidget(btn_sel)
            main_layout.addLayout(row)
        self.fe_source_field.setText(default_src)

    def _facial_extract_run(self):
        from ..PanelScripts import facial_shape_extract as fse
        src = self.fe_source_field.text().strip()
        if not src:
            return False, "FACIAL SHAPE EXTRACT: fill in the Source Mesh."
        targets = [t.strip() for t in self.fe_targets_field.text().replace(";", ",").split(",") if t.strip()]
        if not targets:
            return False, "FACIAL SHAPE EXTRACT: fill in at least one Target Mesh."
        targets = [t for t in targets if t != src]
        missing = [m for m in [src] + targets if not cmds.objExists(m)]
        if missing:
            return False, "FACIAL SHAPE EXTRACT: these meshes are not in the scene: " + ", ".join(missing)
        try:
            made = fse.wrapToBs(src, targets)
            return True, "" if made else "FACIAL SHAPE EXTRACT: no blendShape was created."
        except Exception:
            return False, traceback.format_exc()

    # ── BREATHING (Stage 66) ─────────────────────────────────────────────
    def _build_breathing_ui(self, main_layout):
        self.field.setVisible(False)
        default_body = self.field.text().strip()      # template default lands here
        self.field.setText("")
        for label, attr, tip in (
                ("Main Mesh:", "br_body_field", "The body mesh the breathing is built on"),
                ("Extra Meshes:", "br_meshes_field", "Costume/groom meshes that breathe with the body, comma-separated")):
            row = QtWidgets.QHBoxLayout()
            row.setContentsMargins(25, 0, 0, 0)
            lbl = QtWidgets.QLabel(label)
            lbl.setFixedWidth(85)
            row.addWidget(lbl)
            edit = QtWidgets.QLineEdit()
            edit.setToolTip(tip)
            setattr(self, attr, edit)
            row.addWidget(edit)
            btn = QtWidgets.QPushButton("Get Selected")
            btn.clicked.connect(lambda _=False, e=edit: self._get_selection_into(e))
            row.addWidget(btn)
            main_layout.addLayout(row)
        self.br_body_field.setText(default_body)
        self.br_meshes_field.setPlaceholderText("optional - e.g. geo_x_upper_cloth_lod_0, geo_x_chest_armor_lod_0")
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(25, 0, 0, 0)
        self.chk_br_001 = QtWidgets.QCheckBox("0.01 scaling (use_001_scaling)")
        row.addWidget(self.chk_br_001)
        row.addStretch()
        main_layout.addLayout(row)

    def _breathing_run(self):
        from ..PanelScripts import breathing
        body = self.br_body_field.text().strip()
        if not body:
            return False, "BREATHING: fill in the Main Mesh."
        meshes = [m.strip() for m in self.br_meshes_field.text().split(",") if m.strip()]
        missing = [m for m in [body] + meshes if not cmds.objExists(m)]
        if missing:
            return False, "BREATHING: these meshes are not in the scene: " + ", ".join(missing)
        try:
            breathing.run_breathing(Body_Mesh=body, mesh_list=meshes,
                                    use_001_scaling=self.chk_br_001.isChecked())
            return True, ""
        except Exception:
            return False, traceback.format_exc()

    # Generic "extra fields" hook (Stage 55): every save/load/copy/paste/
    # duplicate/undo path calls these two instead of growing another
    # per-type if-branch. A new panel type only has to fill them in here.
    def extra_data(self):
        if self.p_type == "CC_IMPORT":
            return {"cc_version": self.cc_version_field.text(),
                    "cc_tex_dir": self.workspace.relativize_path(self.cc_tex_field.text()),
                    "cc_new_scene": self.chk_cc_new_scene.isChecked(),
                    "cc_delete_meshes": self.cc_delete_field.text(),
                    "cc_face_gui_pos": self.cc_face_gui_field.text(),
                    "cc_project": self.workspace.relativize_path(self.cc_project_field.text()),
                    "cc_qc": self.cmb_cc_qc.currentText(), "cc_level": self.cmb_cc_level.currentIndex()}
        if self.p_type == "IMPORT_BLEND":
            return {"asset_name": self.asset_name_field.text(),
                    "blend_path": self.workspace.relativize_path(self.blend_field.text()),
                    "skip_wrinkle": self.chk_skip_wrinkle.isChecked(),
                    "delete_ai": self.chk_delete_ai.isChecked()}
        if self.p_type in ("IMPORT_3D", "IMPORT_LOD"):
            return {"delete_ai": self.chk_delete_ai.isChecked()}
        if self.p_type == "FACIAL_EXTRACT":
            return {"fe_source": self.fe_source_field.text(), "fe_targets": self.fe_targets_field.text()}
        if self.p_type == "JOINT_POS":
            return {"jp_root": self.jp_root_field.text()}
        if self.p_type == "FAN_STRETCHY":
            return {"fs_checks": {k: c.isChecked() for k, c in self.fs_checks.items()}}
        if self.p_type == "BREATHING":
            return {"br_body": self.br_body_field.text(), "br_meshes": self.br_meshes_field.text(),
                    "br_001": self.chk_br_001.isChecked()}
        if self.p_type in self.STEP_PANEL_TYPES:
            data = {"steps": [k for k, c in self.step_checks.items() if c.isChecked()]}
            if self.p_type == "JOINT_TRANSFER":
                data["jt_ref"] = self.step_ref_field.text()
            else:
                data["ff_ns"] = self.step_ns_field.text()
                data["ff_sides"] = self.step_side_combo.currentData()
            return data
        return {}

    def apply_extra_data(self, data):
        if self.p_type == "SHAPES" and data.get("pattern"):
            self.pattern_field.setText(data["pattern"])      # was saved but never restored on load
        if self.p_type == "CC_IMPORT":
            if data.get("cc_version"): self.cc_version_field.setText(data["cc_version"])
            if data.get("cc_tex_dir"): self.cc_tex_field.setText(self.workspace.relativize_path(data["cc_tex_dir"]))
            if "cc_new_scene" in data: self.chk_cc_new_scene.setChecked(bool(data["cc_new_scene"]))
            if data.get("cc_delete_meshes"): self.cc_delete_field.setText(data["cc_delete_meshes"])
            if data.get("cc_face_gui_pos"): self.cc_face_gui_field.setText(data["cc_face_gui_pos"])
            if data.get("cc_project"): self.cc_project_field.setText(data["cc_project"])
            if data.get("cc_qc"): self.cmb_cc_qc.setCurrentText(data["cc_qc"])
        if data.get("cc_level") is not None: self.cmb_cc_level.setCurrentIndex(int(data["cc_level"]))
        if self.p_type in ("IMPORT_3D", "IMPORT_LOD", "IMPORT_BLEND") and "delete_ai" in data:
            self.chk_delete_ai.setChecked(bool(data["delete_ai"]))
        if self.p_type == "IMPORT_BLEND":
            if data.get("asset_name"): self.asset_name_field.setText(data["asset_name"])
            if data.get("blend_path"): self.blend_field.setText(self.workspace.relativize_path(data["blend_path"]))
            self._check_blend_version()
            if "skip_wrinkle" in data: self.chk_skip_wrinkle.setChecked(bool(data["skip_wrinkle"]))
        if self.p_type == "FACIAL_EXTRACT":
            if "fe_source" in data: self.fe_source_field.setText(data["fe_source"])
            if "fe_targets" in data: self.fe_targets_field.setText(data["fe_targets"])
        if self.p_type == "JOINT_POS" and data.get("jp_root"):
            self.jp_root_field.setText(data["jp_root"])
        if self.p_type == "FAN_STRETCHY":
            for k, v in (data.get("fs_checks") or {}).items():
                if k in self.fs_checks:
                    self.fs_checks[k].setChecked(bool(v))
        if self.p_type == "BREATHING":
            if "br_body" in data: self.br_body_field.setText(data["br_body"])
            if "br_meshes" in data: self.br_meshes_field.setText(data["br_meshes"])
            if "br_001" in data: self.chk_br_001.setChecked(bool(data["br_001"]))
        if self.p_type in self.STEP_PANEL_TYPES:
            steps = data.get("steps", data.get("jt_steps"))     # jt_steps = v45.4 files
            if steps is not None:
                for k, c in self.step_checks.items():
                    c.setChecked(k in steps)
            if self.p_type == "JOINT_TRANSFER":
                if data.get("jt_ref"): self.step_ref_field.setText(data["jt_ref"])
            else:
                if data.get("ff_ns"): self.step_ns_field.setText(data["ff_ns"])
                idx = self.step_side_combo.findData(data.get("ff_sides", "LR"))
                if idx >= 0: self.step_side_combo.setCurrentIndex(idx)

    def clipboard_data(self):
        """This panel as a clipboard dict (paths ABSOLUTE - see copy note)."""
        data = {"type": self.p_type, "title": self.title_edit.text(), "active": self.is_active, "bg_color": self.bg_color}
        # The clipboard is shared by every session tab, and each tab has its
        # own Rig Root - so a relative path copied out of rig A would silently
        # point at rig B's folder when pasted there. Store ABSOLUTE; paste
        # shortens it again only if it happens to sit under the target's root.
        if self.p_type == "MODULE":
            mods = [{"path": self.workspace.resolve_path(self.bubble_layout.itemAt(b).widget().full_path), "active": self.bubble_layout.itemAt(b).widget().is_active} for b in range(self.bubble_layout.count())]
            data["modules"] = mods
        else:
            data["path"] = self.path()
            if self.p_type == "SHAPES": data["pattern"] = self.pattern_field.text()
            if self.p_type == "JSON":
                data["meshes"] = self.mesh_field.text()
                data["joints"] = self.joints_field.text()
                data["reskin_control"] = self.reskin_ctl_field.text()
                data["reskin_scale"] = self.reskin_scale_field.text()
                data["naming_popup"] = self.naming_popup_enabled()
            if self.p_type == "MATERIAL":
                data["meshes"] = self.mesh_field.text()
            if self.p_type in ("SCRIPT", "GLOBAL_SCRIPT", "INSTANCE_OBJ"): data["func_call"] = self.func_field.text()
            if hasattr(self, 'chk_share_global'): data["share_global"] = self.chk_share_global.isChecked()
            if self.p_type == "TWEAKER":
                data["groups"] = self.get_tweaker_groups_data()
                data["meshes"] = self.mesh_field.text()
                data["joints"] = self.joints_field.text()
                data["naming_popup"] = self.naming_popup_enabled()
            if self.p_type == "NOTE":
                data["note_text"] = self.note_edit.toPlainText()
                data["note_text_color"] = self.note_text_color
                data["note_bg_color"] = self.note_bg_color
                data["note_font_size"] = self.note_font_size
                data["note_height"] = self.note_height
            if self.p_type == "IMPORT_LOD":
                data["asset_name"] = self.asset_name_field.text()
            if self.p_type in ("DELETE_OBJ", "ZERO_OUT", "INSTANCE_OBJ"):
                data["target"] = self.target_field.text()
            if self.p_type == "PARENT_OBJ":
                data["child"] = self.child_field.text()
                data["parent"] = self.parent_field.text()
        data["collapsed"] = self.is_collapsed()
        extra = self.extra_data()
        if "cc_tex_dir" in extra:       # absolute on the clipboard, like every path
            extra["cc_tex_dir"] = self.workspace.resolve_path(extra["cc_tex_dir"])
        data.update(extra)
        return data

    # Stage 53: copy/cut/paste go through the workspace, which knows the
    # multi-panel selection. clipboard_data() above only describes THIS panel.
    def copy_panel(self):
        self.workspace.copy_panels(self)

    def cut_panel(self):
        self.workspace.cut_panels(self)

    def paste_panel(self, offset):
        self.workspace.paste_panels_at(self, offset)

    def on_btn_run_clicked(self):
        if self.btn_run.text() == "SHOW ERROR":
            self.show_error_popup()
        else:
            # Manual click: run regardless of the active checkbox.
            self.execute(None, force=True)

    def _normal_run_text(self):
        return panel_run_label(self.p_type)

    def reset_run_button(self):
        """Restore the run button to its normal state after an error, without
        re-executing the panel. Triggered by the small ↺ button."""
        self.btn_run.setText(self._normal_run_text())
        self.btn_run.setStyleSheet("background-color: #2bb5a8; color: white; font-weight: bold;")
        self.last_error_msg = ""
        if hasattr(self, 'btn_reset_err'):
            self.btn_reset_err.setVisible(False)

    def show_error_popup(self):
        msg = f"Panel: {self.title_edit.text()}"
        dialog = ErrorDialog("Execution Error", msg, self.last_error_msg,
                             self.workspace.main_window, allow_retry=True)
        if IS_PYSIDE6: dialog.exec()
        else: dialog.exec_()
        if getattr(dialog, "retry", False):
            self.execute(None)

    def mouseDoubleClickEvent(self, event):
        if self.title_edit.geometry().contains(event.pos()):
            self.title_edit.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, False)
            self.title_edit.setStyleSheet("background: #1e1e1e; border: 1px solid #2bb5a8; font-weight: bold; color: white; font-size: 15px; padding: 2px;")
            self.title_edit.setFocus()
            self.title_edit.selectAll()
        super(SortablePanel, self).mouseDoubleClickEvent(event)

    def finish_editing_title(self):
        self.title_edit.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
        self.title_edit.setStyleSheet("background: transparent; border: none; font-weight: bold; color: white; font-size: 15px;")
        self.title_edit.clearFocus()

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self.drag_start_pos = event.pos()
        super(SortablePanel, self).mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if not (event.buttons() & QtCore.Qt.LeftButton): 
            return super(SortablePanel, self).mouseMoveEvent(event)
        if not hasattr(self, 'drag_start_pos'):
            return super(SortablePanel, self).mouseMoveEvent(event)
            
        if (event.pos() - self.drag_start_pos).manhattanLength() < QtWidgets.QApplication.startDragDistance(): 
            return super(SortablePanel, self).mouseMoveEvent(event)

        self.workspace.dragged_panel = self
        drag = QtGui.QDrag(self)
        mime_data = QtCore.QMimeData()
        mime_data.setText("panel_drag")
        drag.setMimeData(mime_data)
        
        pixmap = QtGui.QPixmap(self.size())
        self.render(pixmap)
        drag.setPixmap(pixmap)
        drag.setHotSpot(event.pos())
        
        if IS_PYSIDE6: drag.exec(QtCore.Qt.MoveAction)
        else: drag.exec_(QtCore.Qt.MoveAction)
            
        self.workspace.dragged_panel = None
        super(SortablePanel, self).mouseMoveEvent(event)

    def toggle_active(self, state):
        self.is_active = state
        opacity = 1.0 if state else 0.4
        op_effect = QtWidgets.QGraphicsOpacityEffect(self)
        op_effect.setOpacity(opacity)
        self.setGraphicsEffect(op_effect)
        # The RUN button stays clickable while the panel is off - see
        # execute(force=True). Only the tooltip changes, so it is obvious
        # that clicking runs a step the full build will skip.
        if hasattr(self, 'btn_run'):
            self.btn_run.setToolTip(
                "" if state else
                "This panel is OFF - the full build skips it.\nClicking RUN still executes it, once, by hand.")

    def _get_selection_into(self, field):
        """Generic 'Get Selected' for the Delete/Zero Out/Parent panels'
        name field(s) - same idea as get_selection_for_skin()/
        get_selection_for_joints() below, just not hardcoded to one
        specific field, since these panel types have more than one."""
        sel = cmds.ls(sl=True)
        if sel: field.setText(",".join(sel))
        else: cmds.warning("Nothing selected.")

    def _select_field_objects(self, field):
        """Generic '🎯 Select' for the Delete/Zero Out/Parent panels' name
        field(s) - same idea as select_skin_meshes()/select_skin_joints()
        below, just not hardcoded to one specific field."""
        names = [n.strip() for n in field.text().split(",") if n.strip()]
        if not names:
            cmds.warning("Nothing listed - use 'Get Selected' first, or type object names.")
            return
        existing = [n for n in names if cmds.objExists(n)]
        missing = [n for n in names if not cmds.objExists(n)]
        if not existing:
            cmds.warning("None of these objects exist in the scene: {}".format(", ".join(names)))
            return
        cmds.select(existing, replace=True)
        if missing:
            cmds.warning("Selected {} object(s); not found, skipped: {}".format(len(existing), ", ".join(missing)))

    def delete_created_instances(self):
        """Instance Object panel's Delete All Instances button - removes
        every instance this specific panel has created (tracked by the
        krtInstancePanel tag - see workspace.delete_instances_by_panel_logic),
        not just the ones from the last Run."""
        success, error_msg = self.workspace.delete_instances_by_panel_logic(self.uuid)
        if not success:
            cmds.warning("[KRT] {}".format(error_msg))

    def get_selection_for_skin(self):
        sel = cmds.ls(sl=True)
        if sel: self.mesh_field.setText(",".join(sel))
        else: cmds.warning("Nothing selected.")

    def select_shape_controls(self):
        """Control Shapes panel: select the controls the Pattern field matches (what Save would export)."""
        from ..utils.control_shapes import find_controls_by_patterns
        found = find_controls_by_patterns(self.pattern_field.text())
        if not found:
            cmds.warning("[KRT] No controls match the pattern: {}".format(self.pattern_field.text()))
            return
        cmds.select(found, replace=True)
        cmds.warning("[KRT] Selected {} control(s) matching: {}".format(len(found), self.pattern_field.text()))

    def select_skin_meshes(self):
        """Select the meshes listed in the Meshes field in the viewport."""
        meshes = [m.strip() for m in self.mesh_field.text().split(",") if m.strip()]
        if not meshes:
            cmds.warning("No meshes listed - use 'Get Selected' first, or type mesh names.")
            return
        existing = [m for m in meshes if cmds.objExists(m)]
        missing = [m for m in meshes if not cmds.objExists(m)]
        if not existing:
            cmds.warning("None of the listed meshes exist in the scene: {}".format(", ".join(meshes)))
            return
        cmds.select(existing, replace=True)
        if missing:
            cmds.warning("Selected {} mesh(es). Not found: {}".format(len(existing), ", ".join(missing)))
        else:
            cmds.warning("Selected {} mesh(es).".format(len(existing)))

    def get_selection_for_reskin_control(self):
        """Stores every currently selected object into the Scale Control(s)
        field, comma-separated - Stage 33 supports scaling more than one
        control during the re-bind."""
        sel = cmds.ls(sl=True) or []
        if not sel:
            cmds.warning("Nothing selected.")
            return
        cmds.warning("Using {} selected object(s) as the Re-Skin scale control(s).".format(len(sel)))
        self.reskin_ctl_field.setText(", ".join(sel))

    def reskin_settings(self):
        """(controls, scale) as entered on this panel - `controls` is a list
        (possibly empty; an empty list means "no re-skin should run at all",
        checked by the caller). A scale that isn't a number falls back to
        1.0 (no scaling) rather than failing the run."""
        raw = self.reskin_ctl_field.text() if hasattr(self, 'reskin_ctl_field') else ""
        controls = [c.strip() for c in raw.split(",") if c.strip()]
        try:
            scale = float(self.reskin_scale_field.text().strip())
        except (ValueError, AttributeError):
            if hasattr(self, 'reskin_scale_field') and self.reskin_scale_field.text().strip():
                cmds.warning("Re-Skin Scale '{}' isn't a number - using 1.0 (no scaling).".format(
                    self.reskin_scale_field.text().strip()))
            scale = 1.0
        return controls, scale

    def get_selection_for_joints(self):
        sel = cmds.ls(sl=True, type="joint") or cmds.ls(sl=True)
        if sel: self.joints_field.setText(",".join(sel))
        else: cmds.warning("Nothing selected.")

    def select_skin_joints(self):
        """Select the joints listed in the Joints field in the viewport."""
        joints = [j.strip() for j in self.joints_field.text().split(",") if j.strip()]
        if not joints:
            cmds.warning("No joints listed - use 'Get Selected' first, or type joint names.")
            return
        existing = [j for j in joints if cmds.objExists(j)]
        missing = [j for j in joints if not cmds.objExists(j)]
        if not existing:
            cmds.warning("None of the listed joints exist in the scene: {}".format(", ".join(joints)))
            return
        cmds.select(existing, replace=True)
        if missing:
            cmds.warning("Selected {} joint(s). Not found: {}".format(len(existing), ", ".join(missing)))
        else:
            cmds.warning("Selected {} joint(s).".format(len(existing)))

    def bind_all_meshes(self):
        """Default-bind every mesh in the Meshes field (or the current
        selection) to every joint in the Joints field. A mesh that already
        has a skinCluster is left alone - this only ever creates new binds,
        it never overwrites an existing one."""
        meshes = [m.strip() for m in self.mesh_field.text().split(",") if m.strip()]
        if not meshes:
            meshes = cmds.ls(sl=True, type="transform") or []
        joints = [j.strip() for j in self.joints_field.text().split(",") if j.strip()]

        if not meshes:
            om.MGlobal.displayError("List meshes in the Meshes field (or select some) before Bind All.")
            return
        if not joints:
            om.MGlobal.displayError("List joints in the Joints field (or use 'Get Selected') before Bind All.")
            return

        from ..utils import find_mesh_skincluster, canonical_skincluster_name
        bound, skipped, failed = [], [], []
        for mesh in meshes:
            if not cmds.objExists(mesh):
                failed.append(mesh)
                continue
            if find_mesh_skincluster(mesh):
                skipped.append(mesh)
                continue
            existing_joints = [j for j in joints if cmds.objExists(j)]
            if not existing_joints:
                failed.append(mesh)
                continue
            try:
                cmds.skinCluster(
                    existing_joints, mesh, toSelectedBones=True,
                    name=canonical_skincluster_name(mesh),
                    bindMethod=0, skinMethod=0, normalizeWeights=1,
                    maximumInfluences=max(1, min(8, len(existing_joints))),
                    obeyMaxInfluences=False)
                bound.append(mesh)
            except Exception:
                traceback.print_exc()
                failed.append(mesh)

        msg = "Bind All: {} bound".format(len(bound))
        if skipped: msg += ", {} skipped (already skinned)".format(len(skipped))
        if failed: msg += ", {} failed".format(len(failed))
        cmds.warning(msg)

    # -- Tweaker vertex groups (Stage 21, request #1) -----------------------
    def add_tweaker_group(self, data=None):
        """Add one more independent TweakerVertexGroup row to this panel -
        the "+ Add Vertex Group" button. `data`, if given, seeds it (used
        when loading/pasting/duplicating a panel)."""
        group = TweakerVertexGroup(self.tweaker_groups_widget)
        group.removed.connect(self.remove_tweaker_group)
        self.tweaker_groups_box.addWidget(group)
        self.tweaker_groups.append(group)
        if data:
            group.from_dict(data)
        return group

    def remove_tweaker_group(self, group):
        if len(self.tweaker_groups) <= 1:
            cmds.warning("A Tweaker panel needs at least one vertex group.")
            return
        if group in self.tweaker_groups:
            self.tweaker_groups.remove(group)
        self.tweaker_groups_box.removeWidget(group)
        group.deleteLater()

    def get_tweaker_groups_data(self):
        return [g.to_dict() for g in self.tweaker_groups]

    def load_tweaker_groups_data(self, groups, legacy_item=None):
        """Restore this panel's vertex groups from saved/copied data.
        `groups` is the Stage 21 list-of-dicts form. `legacy_item`, if
        given, is a pre-Stage-21 flat dict (single vertices/meshes/
        use_bind_scale/influence_radius/full_weight_radius/falloff set) -
        used as a one-group fallback when `groups` isn't present, so an
        older pipeline JSON or clipboard copy still loads correctly."""
        if not groups and legacy_item:
            legacy = {
                "vertices": legacy_item.get("vertices", ""),
                "meshes": legacy_item.get("meshes", ""),
                "use_bind_scale": legacy_item.get("use_bind_scale", True),
                "bind_scale": legacy_item.get("bind_scale", "0.01"),
                "influence_radius": legacy_item.get("influence_radius", "0.08"),
                "full_weight_radius": legacy_item.get("full_weight_radius", "0.0001"),
                "falloff": legacy_item.get("falloff", "2.0"),
            }
            if legacy["vertices"] or legacy["meshes"]:
                groups = [legacy]
        if not groups:
            return
        # First saved group goes onto the default group this panel was
        # created with; any additional ones get their own new row.
        first, rest = groups[0], groups[1:]
        if self.tweaker_groups:
            self.tweaker_groups[0].from_dict(first)
        else:
            self.add_tweaker_group(first)
        for g_data in rest:
            self.add_tweaker_group(g_data)

    def _execute_tweaker(self):
        """Run the Tweaker setup (create_tweaker_setup + add_additional_
        tweaker_meshes, from PanelScripts/Tweaker.py) once per vertex group
        on this panel. Called from execute(). Stops at the first group that
        fails and reports which one."""
        if not self.tweaker_groups:
            return False, "No vertex groups on this panel."

        for i, group in enumerate(self.tweaker_groups):
            vertex_names = [v.strip() for v in group.vertex_field.text().split(",") if v.strip()]
            if not vertex_names and len(self.tweaker_groups) == 1:
                # Single-group panels keep the old "fall back to the current
                # viewport selection" convenience - ambiguous with more than
                # one group, so it's only offered when there's just one.
                sel = cmds.ls(sl=True, flatten=True) or []
                vertex_names = [v for v in sel if ".vtx[" in v]
            if not vertex_names:
                return False, "Vertex Group {}: no vertices provided - fill its Vertices field (or select some in the viewport first, single-group panels only).".format(i + 1)

            additional_meshes = [m.strip() for m in group.mesh_field.text().split(",") if m.strip()]
            try:
                bind_scale = float(group.field_bind_scale.text())
                influence_radius = float(group.field_influence_radius.text())
                full_weight_radius = float(group.field_full_weight_radius.text())
                falloff = float(group.field_falloff.text())
            except ValueError:
                return False, "Vertex Group {}: Bind Scale / Influence Radius / Full Weight Radius / Falloff must be numbers.".format(i + 1)

            ok, err = self.workspace.run_tweaker_logic(
                vertex_names, additional_meshes,
                use_bind_scale=group.chk_use_bind_scale.isChecked(),
                bind_scale=bind_scale,
                influence_radius=influence_radius,
                full_weight_radius=full_weight_radius,
                falloff=falloff)
            if not ok:
                return False, "Vertex Group {}:\n{}".format(i + 1, err)

        # All groups created successfully - auto-fill the panel-level Meshes
        # field with the real Tweaker-created mesh name(s) so Save Skin has
        # an authoritative target list without re-deriving it from the
        # vertex groups every time.
        try:
            all_vertex_names = []
            all_additional_meshes = []
            for group in self.tweaker_groups:
                all_vertex_names.extend(
                    v.strip() for v in group.vertex_field.text().split(",") if v.strip())
                all_additional_meshes.extend(
                    m.strip() for m in group.mesh_field.text().split(",") if m.strip())
            targets = self.workspace.get_tweaker_target_meshes(all_vertex_names, all_additional_meshes)
            if targets:
                self.mesh_field.setText(",".join(targets))
        except Exception:
            # Non-fatal - the panel still works with Meshes left blank;
            # Save Skin falls back to recomputing the targets itself.
            pass

        # A freshly (re)created Tweaker mesh has no weights of its own yet -
        # if this panel's path field already points at a previously saved
        # skin (Save Skin writes it there), load it back onto the new
        # mesh(es) right away instead of leaving them unskinned until the
        # user remembers to hit Load separately. Same lookup the JSON
        # panel's Load action already uses; a missing/blank path or a
        # load failure is silently non-fatal - Create itself still
        # succeeded either way.
        try:
            skin_path = self.path().strip()
            if skin_path and os.path.exists(skin_path) and self.mesh_field.text().strip():
                load_ok, load_err = self.workspace.load_skin_cluster_logic(
                    skin_path, self.mesh_field.text(),
                    show_popup=self.naming_popup_enabled())
                if load_ok:
                    cmds.warning(f"[KRT] Tweaker created and previously saved skin re-applied from: {skin_path}")
                else:
                    cmds.warning(f"[KRT] Tweaker created, but auto-loading the saved skin failed: {load_err}")
        except Exception:
            pass

        return True, ""

    def naming_popup_enabled(self):
        """Whether this panel's own 'Popup' tick (JSON/Tweaker only) wants
        the SkinCluster-naming confirmation shown. True for any panel type
        that doesn't have the tick at all, so callers can use this
        unconditionally without an extra hasattr check."""
        chk = getattr(self, 'chk_naming_popup', None)
        return chk.isChecked() if chk is not None else True

    def path(self):
        """Stage 41: the field's text resolved against the Rig Root - use
        THIS whenever the text is about to be opened/run/checked on disk.
        Inline code and empty text come back unchanged. self.field.text()
        stays the raw (possibly relative) value for display and saving.

        NOTE: this method must read self.field.text() directly - calling
        self.path() here would recurse forever (it did, once).
        """
        return self.workspace.resolve_path(self.field.text())

    # Which project folder each panel type reads from / writes to. Used to
    # open a file browser in the right place instead of at the top of the
    # rigs share (see get_start_dir).
    TYPE_SUBDIR = {
        "SCRIPT": "scripts",
        "GLOBAL_SCRIPT": "scripts",
        "IMPORT_3D": "model",
        "IMPORT_LOD": "model",
        "IMPORT_BLEND": "model",
        "CC_IMPORT": "model",
        "JSON": "skinCluster",
        "TWEAKER": "skinCluster",
        "SHAPES": "controlShape",
        "MATERIAL": "controlShape",
        "PUBLISH": "rig",
        "MODULE": "guides",
        "JOINT_POS": "cc_rig",
        "FAN_STRETCHY": "scripts",
        "FAN_STRETCHY_SAVE": "scripts",
    }

    # ── IMPORT_BLEND: one-time Blender .blend -> ABC (KRT/PanelScripts/blend_abc_tool) ──
    def _set_version_style(self, widget, state):
        """Light red = a newer version exists, light green = latest, nothing = unknown. Appends to whatever style the
        field already has and removes only its own previous addition."""
        cur = widget.styleSheet() or ""
        old = widget.property("verSuffix") or ""
        if old and cur.endswith(old):
            cur = cur[:-len(old)]
        if state == "old":
            suffix = " QLineEdit, QLineEdit:read-only, QLineEdit:hover, QLineEdit:focus { color: #ef9a9a; border: 1px solid #e57373; }"
        elif state == "latest":
            suffix = " QLineEdit, QLineEdit:read-only, QLineEdit:hover, QLineEdit:focus { color: #a5d6a7; border: 1px solid #81c784; }"
        else:
            suffix = ""
        if suffix and cur.strip() and "{" not in cur:
            cur = "QLineEdit { " + cur + " }"
        widget.setStyleSheet(cur + suffix)
        widget.setProperty("verSuffix", suffix)

    def _field_version_check(self, fresh=False):
        """Colour this panel's main path field by whether the file is the latest version."""
        if not hasattr(self, "btn_versions"):
            return "unknown"
        raw = self.field.text().strip()
        state, latest = "unknown", ""
        if raw and "\n" not in raw and len(raw) < 260:
            try:
                from ..utils import version_check
                path = (self.workspace.resolve_path(raw) or "").strip()
                state, latest = version_check.latest_info(path, fresh=fresh, loose=self.p_type in ("SCRIPT", "GLOBAL_SCRIPT"))
            except Exception:
                state, latest = "unknown", ""
        self._set_version_style(self.field, state)
        base_tip = getattr(self, "_field_base_tip", "")
        if state == "old":
            self.field.setToolTip("A NEWER version exists:\n" + latest)
        elif state == "latest":
            self.field.setToolTip((base_tip + "\n\n" if base_tip else "") + "This is the latest version.")
        else:
            self.field.setToolTip(base_tip)
        return state

    def version_report(self, fresh=False):
        """-> list of (label, widget, current_path, newer_path) for every version-aware path field of this panel
        that is NOT on the latest version. Read only."""
        out = []
        title = self.title_edit.text() if hasattr(self, "title_edit") else self.p_type
        try:
            from ..utils import version_check
        except Exception:
            return out
        if hasattr(self, "btn_versions") and hasattr(self, "field"):
            raw = self.field.text().strip()
            if raw and "\n" not in raw and len(raw) < 260:
                try:
                    path = (self.workspace.resolve_path(raw) or "").strip()
                    state, newer = version_check.latest_info(path, fresh=fresh, loose=self.p_type in ("SCRIPT", "GLOBAL_SCRIPT"))
                    if state == "old" and newer:
                        out.append((title, self.field, path, newer))
                except Exception:
                    pass
        if hasattr(self, "blend_field"):
            raw = self.blend_field.text()
            if raw.strip():
                try:
                    path = (self.workspace.resolve_path(raw) or "").strip()
                    state, newer = self._blend_latest_info(path)
                    if state == "old" and newer:
                        out.append((title + " (Blender file)", self.blend_field, path, newer))
                except Exception:
                    pass
        return out

    def update_to_latest(self):
        """Point every outdated path field of this panel at its newest version. Returns how many were changed."""
        n = 0
        for _label, widget, _cur, newer in self.version_report(fresh=True):
            widget.setText(self.workspace.relativize_path(newer.replace("\\", "/")))
            n += 1
        if n:
            if hasattr(self, "btn_versions"):
                self._field_version_check(fresh=True)
            if hasattr(self, "blend_field"):
                self._autofill_asset_name()
                self._check_blend_version()
        return n

    def _field_versions_menu(self):
        """Left-click menu on the Versions button: every version with its saved date; pick one to switch."""
        from ..utils import version_check, version_label
        raw = self.field.text().strip()
        path = (self.workspace.resolve_path(raw) or "").strip() if raw and "\n" not in raw and len(raw) < 260 else ""
        versions = [(0, f) for _t, f in version_check.folder_files(path, fresh=True)]
        menu = QtWidgets.QMenu(self)
        menu.setStyleSheet("background-color: #252526; color: white; border: 1px solid #2bb5a8;")
        a_refresh = menu.addAction("Refresh check")
        a_latest = menu.addAction("Update to latest")
        a_latest.setEnabled(bool(self.version_report(fresh=True)))
        menu.addSeparator()
        if not versions:
            a = menu.addAction("No files found (the file is missing)")
            a.setEnabled(False)
        actions = {}
        cur = os.path.normcase(os.path.abspath(path)) if path else ""
        for _n, vp in versions:
            key = os.path.normcase(os.path.abspath(vp))
            actions[menu.addAction(version_label(vp.replace("\\", "/"), mark=(key == cur)))] = vp
        pos = self.btn_versions.mapToGlobal(self.btn_versions.rect().bottomLeft())
        try:
            chosen = menu.exec(pos)
        except AttributeError:
            chosen = menu.exec_(pos)
        if chosen is a_refresh:
            self._field_version_check(fresh=True)
        elif chosen is a_latest:
            self.update_to_latest()
        elif chosen in actions:
            self.field.setText(self.workspace.relativize_path(actions[chosen].replace("\\", "/")))
            self._field_version_check(fresh=True)

    def _blend_latest_info(self, path):
        from ..utils import version_check
        return version_check.latest_info(path)

    def _blend_all_versions(self, path):
        from ..utils import version_check
        return version_check.all_versions(path, fresh=True)

    def _blend_versions_menu(self):
        """Left-click menu on the Blender File row: every version with its date; pick one to switch."""
        from ..utils import version_label
        raw = self.blend_field.text()
        path = (self.workspace.resolve_path(raw) or "").strip() if raw.strip() else ""
        versions = self._blend_all_versions(path)
        menu = QtWidgets.QMenu(self)
        menu.setStyleSheet("background-color: #252526; color: white; border: 1px solid #2bb5a8;")
        a_latest = menu.addAction("Update to latest")
        a_latest.setEnabled(bool(self.version_report(fresh=True)))
        menu.addSeparator()
        if not versions:
            a = menu.addAction("No versions found (is the Blender File path valid?)")
            a.setEnabled(False)
        actions = {}
        cur = os.path.normcase(os.path.abspath(path)) if path else ""
        seen = set()
        for _n, vp in versions:
            key = os.path.normcase(os.path.abspath(vp))
            if key in seen:
                continue
            seen.add(key)
            actions[menu.addAction(version_label(vp.replace("\\", "/"), mark=(key == cur)))] = vp
        pos = self.btn_blend_versions.mapToGlobal(self.btn_blend_versions.rect().bottomLeft())
        try:
            chosen = menu.exec(pos)
        except AttributeError:
            chosen = menu.exec_(pos)
        if chosen is a_latest:
            self.update_to_latest()
        elif chosen in actions:
            self.blend_field.setText(self.workspace.relativize_path(actions[chosen].replace("\\", "/")))
            self._autofill_asset_name()
            self._check_blend_version()

    def _check_blend_version(self):
        """Colour the Blender File field: red = a newer version exists, green = latest, plain = unknown."""
        if not hasattr(self, "blend_field"):
            return
        raw = self.blend_field.text()
        path = (self.workspace.resolve_path(raw) or "").strip() if raw.strip() else ""
        try:
            state, latest = self._blend_latest_info(path)
        except Exception:
            state, latest = "unknown", ""
        if state == "old":
            color, tip = "#ff5252", "A NEWER version exists:\n" + latest
            cmds.warning("[KRT] Blender file is not the latest version. Newer: {}".format(latest))
        elif state == "latest":
            color, tip = "#66bb6a", "This is the latest version."
        else:
            color, tip = "", "Path to the .blend file (used only by the one-time button)"
        self._set_version_style(self.blend_field, state)
        self.blend_field.setToolTip(tip)
        self._blend_state = state
        return state

    def _browse_blend_file(self):
        start = self.workspace.resolve_path(self.blend_field.text()) or ""
        kwargs = {"fm": 1, "ff": "Blender (*.blend);;All Files (*.*)"}
        if start and os.path.exists(os.path.dirname(start)):
            kwargs["dir"] = os.path.dirname(start)
        res = file_dialog2(**kwargs)
        if res:
            self.blend_field.setText(self.workspace.relativize_path(res[0]))
            self._autofill_asset_name()
            self._check_blend_version()

    def _blend_to_abc_run(self):
        """One-time, manual: .blend -> finalise -> ABC -> import into Maya.
        The new ABC path replaces the panel's path field."""
        import sys
        blend = (self.workspace.resolve_path(self.blend_field.text()) or "").strip()
        if not blend or not os.path.isfile(blend):
            cmds.warning("[KRT] Blender File not found: '{}'".format(blend))
            return
        tool_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "PanelScripts", "blend_abc_tool")
        if not os.path.isdir(tool_dir):
            cmds.warning("[KRT] blend_abc_tool folder is missing: " + tool_dir)
            return
        cur = (self.workspace.resolve_path(self.path()) or "").strip()
        root = (self.workspace.rig_root() or "").strip()
        # Folder rule: an existing model folder ("model" / "Model" / "MODEL", any spelling) is always used - first next to the
        # rig folder (asset level), then inside the rig root. Only if there is none, a new folder named "Model" is created.
        cands = []
        if root:
            if os.path.basename(root.replace("\\", "/").rstrip("/")).lower() in ("rig", "rigs"):
                cands.append(os.path.dirname(root.replace("\\", "/").rstrip("/")))
            cands.append(root)
        out_dir = ""
        for base in cands:
            try:
                for _n in os.listdir(base):
                    if _n.lower() == "model" and os.path.isdir(os.path.join(base, _n)):
                        out_dir = os.path.join(base, _n)
                        break
            except OSError:
                pass
            if out_dir:
                break
        if not out_dir and cur and os.path.basename(os.path.dirname(cur)).lower() == "model":
            out_dir = os.path.dirname(cur)
        if not out_dir and cands:
            out_dir = os.path.join(cands[0], "Model")
        if not out_dir and cur:
            out_dir = os.path.dirname(cur)
        if not out_dir:
            cmds.warning("[KRT] Set the ABC path (or the Rig Root) so the ABC has a folder to be saved in.")
            return
        out_dir = out_dir.replace("\\", "/")
        try:
            os.makedirs(out_dir, exist_ok=True)
        except OSError as e:
            cmds.warning("[KRT] Cannot create {}: {}".format(out_dir, e))
            return
        if tool_dir not in sys.path:
            sys.path.insert(0, tool_dir)
        self._autofill_asset_name()
        self.btn_blend_abc.setEnabled(False)

        def _import_via_panel(abc):
            """Import with this panel's own IMPORT ORGANIZE logic (proper folder structure from the Asset Name),
            instead of the plain ABC import of the Blend -> ABC tool."""
            old_cur = (self.workspace.resolve_path(self.field.text()) or "").strip()
            if old_cur and os.path.normcase(old_cur) != os.path.normcase(abc):
                self._prev_abc = old_cur        # becomes the 'old' ABC of the comparison
            self.field.setText(self.workspace.relativize_path(abc.replace("\\", "/")))
            QtWidgets.QApplication.processEvents()
            self.execute(force=True)
            return []

        def _on_imported(abc, _nodes):
            cmds.warning("[KRT] Blend -> ABC imported (Import Organize): " + abc)

        def _on_rejected(_abc):
            cmds.warning("[KRT] Wrinkles not OK - ABC was not imported and has been deleted.")

        try:
            import importlib
            import blend_to_abc_api
            importlib.reload(blend_to_abc_api)
            blend_to_abc_api.blend_to_abc(
                blend_path=blend, output_dir=out_dir, blender_exe="",
                wrinkle_playblast=not self.chk_skip_wrinkle.isChecked(),
                import_into_maya=True, forbidden_roots=["P:/kl_assets"],
                import_func=_import_via_panel, on_imported=_on_imported, on_rejected=_on_rejected)
        except Exception:
            import traceback
            traceback.print_exc()
            cmds.warning("[KRT] Blend -> ABC failed - see the Script Editor.")
        finally:
            self.btn_blend_abc.setEnabled(True)

    def _find_old_abc(self, new_abc):
        """The ABC to compare against: the one this panel pointed at before the
        last Blend->ABC run, else the highest lower _vNNN of the same family in
        the folder, else the newest older .abc there."""
        import re
        prev = getattr(self, "_prev_abc", "")
        if prev and os.path.isfile(prev) and os.path.normcase(prev) != os.path.normcase(new_abc):
            return prev
        folder = os.path.dirname(new_abc)
        if not os.path.isdir(folder):
            return ""
        rx = re.compile(r"^(?P<base>.+)_v(?P<n>\d+)\.abc$", re.I)
        m = rx.match(os.path.basename(new_abc))
        best = None
        if m:
            cur_n = int(m.group("n"))
            for f in os.listdir(folder):
                mm = rx.match(f)
                if mm and mm.group("base") == m.group("base") and int(mm.group("n")) < cur_n:
                    if best is None or int(mm.group("n")) > best[0]:
                        best = (int(mm.group("n")), f)
        if best:
            return os.path.join(folder, best[1]).replace("\\", "/")
        new_t = os.path.getmtime(new_abc)
        older = [(os.path.getmtime(os.path.join(folder, f)), f) for f in os.listdir(folder)
                 if f.lower().endswith(".abc") and os.path.join(folder, f) != new_abc
                 and os.path.getmtime(os.path.join(folder, f)) < new_t]
        return os.path.join(folder, max(older)[1]).replace("\\", "/") if older else ""

    def _compare_old_new_abc(self):
        """Open KRT/PanelScripts/blend_abc_tool/mesh_compare with old + new ABC preloaded."""
        import sys
        new_abc = (self.workspace.resolve_path(self.field.text()) or "").strip()
        if not new_abc or not os.path.isfile(new_abc):
            cmds.warning("[KRT] The ABC path above is empty or the file does not exist: '{}'".format(new_abc))
            return
        tool_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "PanelScripts", "blend_abc_tool")
        if not os.path.isdir(tool_dir):
            cmds.warning("[KRT] blend_abc_tool folder is missing: " + tool_dir)
            return
        if tool_dir not in sys.path:
            sys.path.insert(0, tool_dir)
        try:
            import importlib
            import mesh_compare
            importlib.reload(mesh_compare)
            old_abc = self._find_old_abc(new_abc)
            mesh_compare.show(old_abc, new_abc)
        except Exception:
            import traceback
            traceback.print_exc()
            cmds.warning("[KRT] Could not open the comparison tool - see the Script Editor.")

    @staticmethod
    def asset_name_from_file(path):
        """'KL_kvaspidershape_a_workfileModel_lod_v01.blend' -> 'kvaspidershape_a'
        (drops the 'KL_' style prefix and everything from '_workfile' / '_model' /
        '_lod' / '_vNN' on)."""
        import re
        base = os.path.splitext(os.path.basename(path or ""))[0]
        base = re.sub(r"^[A-Za-z]{2,4}_", "", base)
        return re.split(r"_(?:workfile|model|lod|master|v\d+)", base, flags=re.I)[0]

    def _autofill_asset_name(self):
        """Fill Asset Name from the Blender file (else the ABC) - but never
        overwrite a name the user typed by hand."""
        cur = self.asset_name_field.text().strip()
        if cur and cur != getattr(self, "_auto_asset", None):
            return
        for src in (self.blend_field.text(), self.field.text()):
            name = self.asset_name_from_file(src)
            if name:
                self._auto_asset = name
                self.asset_name_field.setText(name)
                return

    def get_start_dir(self):
        """Where this panel's file browser should open.

        Order: the folder of whatever the field points at (if it exists) ->
        the project subfolder for this panel type inside the Rig Root ->
        the Rig Root itself -> the studio rigs share. The rigs share is a
        last resort only: opening there means scrolling past every rig in
        the studio to reach the one you are working on.
        """
        current_path = self.path().strip()
        if os.path.isdir(current_path):
            return current_path
        if os.path.isfile(current_path):
            return os.path.dirname(current_path)
        # The field may name a file that does not exist YET (a skin/shapes
        # path about to be saved) - its folder is still the right place.
        if current_path:
            parent = os.path.dirname(current_path)
            if parent and os.path.isdir(parent):
                return parent
        root = self.workspace.rig_root()
        if self.p_type in ("FAN_STRETCHY", "FAN_STRETCHY_SAVE") and root and os.path.isdir(root):
            from ..PanelScripts.fan_stretchy import tool as _fs
            d = _fs.script_dir(root)           # Script / script / Scripts - whichever already exists
            if d:
                return d
        if root and os.path.isdir(root):
            sub = self.TYPE_SUBDIR.get(self.p_type)
            if sub:
                candidate = os.path.join(root, sub).replace("\\", "/")
                if os.path.isdir(candidate):
                    return candidate
            return root
        return self.workspace.default_browse_dir()

    def show_context_menu(self):
        menu = QtWidgets.QMenu(self)
        menu.setStyleSheet("background-color: #252526; color: white; border: 1px solid #2bb5a8;")
        
        a_undo = menu.addAction("↩ Undo Delete/Cut")
        if not getattr(self.workspace, 'panel_undo_stack', None):
            a_undo.setEnabled(False)
        a_color = menu.addAction("🎨 Change Panel Color")
        menu.addSeparator()

        add_above_menu = menu.addMenu("➕ Add Panel (Above)")
        add_below_menu = menu.addMenu("➕ Add Panel (Below)")
        
        actions_map = {}
        def _populate(m, offset):
            actions_map[m.addAction("Add Python/MEL Script")] = ("CUSTOM SCRIPT", "SCRIPT", offset)
            actions_map[m.addAction("Add Default Script (Maya Global)")] = ("MAYA GLOBAL SCRIPT", "GLOBAL_SCRIPT", offset)
            actions_map[m.addAction("Add Import 3D Model (.ma/.mb/.fbx/.obj/.abc)")] = ("IMPORT 3D MODEL", "IMPORT_3D", offset)
            actions_map[m.addAction("Add Module Bubbles")] = ("LOAD MODULE SCRIPTS", "MODULE", offset)
            actions_map[m.addAction("Add Skin JSON")] = ("CUSTOM SKIN JSON", "JSON", offset)
            actions_map[m.addAction("Add Control Shapes")] = ("CONTROL SHAPES", "SHAPES", offset)
            actions_map[m.addAction("Add Material Panel")] = ("MATERIAL PANEL", "MATERIAL", offset)
            actions_map[m.addAction("Add Publish Path")] = ("PUBLISH PATH", "PUBLISH", offset)
            actions_map[m.addAction("Add Tweaker Panel")] = ("TWEAKER SETUP", "TWEAKER", offset)
            actions_map[m.addAction("Add LOD Loader Panel (build entire LODs)")] = ("LOD LOADER", "LOD_LOADER", offset)
            actions_map[m.addAction("Add Note Panel (free-text, not a build step)")] = ("NOTE", "NOTE", offset)
            actions_map[m.addAction("Add Import 3D Model + LOD Organize")] = ("IMPORT 3D + LOD ORGANIZE", "IMPORT_LOD", offset)
            actions_map[m.addAction("Add Import 3D + LOD Organize + Blender (.blend -> ABC)")] = ("IMPORT 3D + LOD ORGANIZE (BLENDER)", "IMPORT_BLEND", offset)
            actions_map[m.addAction("Add Delete-by-Name Panel")] = ("DELETE", "DELETE_OBJ", offset)
            actions_map[m.addAction("Add Zero Out Panel")] = ("ZERO OUT", "ZERO_OUT", offset)
            actions_map[m.addAction("Add Parent Panel")] = ("PARENT", "PARENT_OBJ", offset)
            actions_map[m.addAction("Add Instance Panel")] = ("INSTANCE", "INSTANCE_OBJ", offset)
            actions_map[m.addAction("Add CC Import Panel (Character Creator FBX)")] = ("CC IMPORT", "CC_IMPORT", offset)
            actions_map[m.addAction("Add Joint Transfer Panel (fit CC joints to body)")] = ("JOINT TRANSFER", "JOINT_TRANSFER", offset)
            actions_map[m.addAction("Add Finger Fix Panel (match fingers to hand rig)")] = ("FINGER FIX", "FINGER_FIX", offset)
            actions_map[m.addAction("Add Joint Positions Panel (save/load joints)")] = ("JOINT POSITIONS", "JOINT_POS", offset)
            actions_map[m.addAction("Add Breathing Panel")] = ("BREATHING", "BREATHING", offset)
            actions_map[m.addAction("Add Facial Shape Extract Panel")] = ("FACIAL SHAPE EXTRACT", "FACIAL_EXTRACT", offset)
            actions_map[m.addAction("Add Fan + Stretchy Panel (create the joints)")] = ("FAN + STRETCHY", "FAN_STRETCHY", offset)
            actions_map[m.addAction("Add Fan + Stretchy Data Panel (load / save the values)")] = ("FAN + STRETCHY DATA", "FAN_STRETCHY_SAVE", offset)

        _populate(add_above_menu, 0)
        _populate(add_below_menu, 1)
        from .menu_search import add_menu_search
        add_menu_search(add_above_menu); add_menu_search(add_below_menu)
        menu.addSeparator()

        a_copy = menu.addAction(self.workspace.panel_copy_label(self, "📄 Copy"))
        a_cut = menu.addAction(self.workspace.panel_copy_label(self, "✂ Cut"))
        paste_above = menu.addAction(self.workspace.panel_paste_label("Above"))
        paste_below = menu.addAction(self.workspace.panel_paste_label("Below"))

        if not hasattr(self.workspace.main_window, 'clipboard_panel_data') or not self.workspace.main_window.clipboard_panel_data:
            paste_above.setEnabled(False)
            paste_below.setEnabled(False)

        menu.addSeparator()

        a_build_till = menu.addAction("🚀 Build Till Here (run every step)")
        a_build_till_cached = menu.addAction("⚡ Build Till Here (resume from newest cache)")
        a_load_cache = menu.addAction("📂 Load Cached Scene")
        a_build_from = menu.addAction("⏩ Build FROM Here (load cache + continue)")
        if not self.has_cache():
            a_load_cache.setEnabled(False)
            a_build_from.setEnabled(False)
        a_replace_paths = menu.addAction("🔀 Replace All Paths...")
        # Duplicate is available for every panel type, not just SCRIPT.
        a_dup = menu.addAction("📋 Duplicate Panel")
        a_del_panel = menu.addAction(self.workspace.panel_copy_label(self, "🗑 Delete"))
        menu.addSeparator()

        a_vs = a_load = a_comp = a_rem = a_save_over = a_save_new = None
        a_cc_save = None
        v_actions = {}

        if self.p_type in ("SCRIPT", "GLOBAL_SCRIPT"):
            a_vs = menu.addAction("📝 Edit code in VS Code")
            a_load = menu.addAction("📂 Load any other file")
            a_comp = menu.addAction("⚖ Compare older script in VS Code")
            switch_menu = menu.addMenu("Switch Version")
            v_actions = self.populate_versions_menu(switch_menu)
            if is_script_file_ref(self.path()):
                # Stage 19: the field is currently locked to a .py/.mel file
                # path - this is the only way back to a normal, editable,
                # type-your-own-code field.
                a_rem = menu.addAction("❌ Clear (type code instead)")
        elif self.p_type in ("IMPORT_3D", "IMPORT_LOD", "IMPORT_BLEND", "CC_IMPORT"):
            a_load = menu.addAction("📂 Load 3D file (.ma/.mb/.fbx/.obj/.abc)")
            a_rem = menu.addAction("❌ Remove file")
            if True:
                menu.addSeparator()
                switch_menu = menu.addMenu("Switch Version (ABC)" if self.p_type == "IMPORT_BLEND" else "Switch Version")
                v_actions = self.populate_versions_menu(switch_menu)
            if self.p_type == "CC_IMPORT":
                from ..PanelScripts import cc_import
                menu.addSeparator()
                a_cc_save = menu.addAction("💾 Save File (Overwrite) -> {}_{}.ma".format(
                    cc_import.OUTPUT_PREFIX, cc_import.normalize_version(self.cc_version_field.text())))
        elif self.p_type == "JSON":
            a_load = menu.addAction("📂 Load new file")
            a_rem = menu.addAction("❌ Remove file")
            menu.addSeparator()
            a_save_over = menu.addAction("💾 Save Skin (Overwrite)")
            a_save_new = menu.addAction("💾 Save Skin (New Version)")
            switch_menu = menu.addMenu("🔄 Switch Version")
            v_actions = self.populate_versions_menu(switch_menu)
        elif self.p_type == "TWEAKER":
            a_load = menu.addAction("📂 Set Skin Save Path")
            a_rem = menu.addAction("❌ Remove path")
            menu.addSeparator()
            a_save_over = menu.addAction("💾 Save Skin (Overwrite)")
            a_save_new = menu.addAction("💾 Save Skin (New Version)")
            switch_menu = menu.addMenu("🔄 Switch Version")
            v_actions = self.populate_versions_menu(switch_menu)
        elif self.p_type == "JOINT_POS":
            a_load = menu.addAction("📂 Load joint position file")
            a_rem = menu.addAction("❌ Remove file")
            menu.addSeparator()
            a_save_over = menu.addAction("💾 Save Joint Positions (Overwrite)")
            a_save_new = menu.addAction("💾 Save Joint Positions (New Version)")
            switch_menu = menu.addMenu("🔄 Switch Version")
            v_actions = self.populate_versions_menu(switch_menu)
        elif self.p_type == "FAN_STRETCHY":
            a_load = menu.addAction("Load data file")
            a_rem = menu.addAction("Remove file (use default data)")
            menu.addSeparator()
            switch_menu = menu.addMenu("Switch Version")
            v_actions = self.populate_versions_menu(switch_menu)
        elif self.p_type == "FAN_STRETCHY_SAVE":
            a_load = menu.addAction("Load data file")
            a_rem = menu.addAction("Clear file field")
            menu.addSeparator()
            a_save_over = menu.addAction("Save Fan + Stretchy Data (Overwrite)")
            a_save_new = menu.addAction("Save Fan + Stretchy Data (New Version)")
            switch_menu = menu.addMenu("Switch Version")
            v_actions = self.populate_versions_menu(switch_menu)
        elif self.p_type == "SHAPES":
            a_load = menu.addAction("📂 Load new file")
            a_rem = menu.addAction("❌ Remove file")
            menu.addSeparator()
            a_save_over = menu.addAction("💾 Save Shapes (Overwrite)")
            a_save_new = menu.addAction("💾 Save Shapes (New Version)")
            switch_menu = menu.addMenu("🔄 Switch Version")
            v_actions = self.populate_versions_menu(switch_menu)
        elif self.p_type == "MATERIAL":
            a_load = menu.addAction("📂 Load new file")
            a_rem = menu.addAction("❌ Remove file")
            menu.addSeparator()
            a_save_over = menu.addAction("💾 Save Material (Overwrite)")
            a_save_new = menu.addAction("💾 Save Material (New Version)")
            switch_menu = menu.addMenu("🔄 Switch Version")
            v_actions = self.populate_versions_menu(switch_menu)
        elif self.p_type == "PUBLISH":
            a_load = menu.addAction("📂 Load new path")
            a_rem = menu.addAction("❌ Remove path")
        elif self.p_type == "JOINT_TRANSFER":
            a_load = menu.addAction("📂 Load sphere JSON")
            a_rem = menu.addAction("❌ Clear (use the default JSON)")
        elif self.p_type == "FINGER_FIX":
            a_load = menu.addAction("📂 Load hand rig .ma")
            a_rem = menu.addAction("❌ Clear (use the default hand rig)")

        # Any panel whose field points at an existing .json / .jskin file (KRT json, skin, shapes, data ...):
        # open that file in VS Code (falls back to KRT's simple editor when VS Code is not installed).
        a_edit_data, _data_path = None, ""
        if self.p_type not in ("SCRIPT", "GLOBAL_SCRIPT", "NOTE"):
            try:
                _data_path = self.path()
                if (_data_path and len(_data_path) < 520 and os.path.isfile(_data_path)
                        and os.path.splitext(_data_path)[1].lower() in (".json", ".jskin")):
                    menu.addSeparator()
                    a_edit_data = menu.addAction("Edit code in VS Code (%s)" % os.path.basename(_data_path))
            except Exception:
                a_edit_data = None

        a_note_text_color = a_note_bg_color = a_note_size = None
        if self.p_type == "NOTE":
            a_note_text_color = menu.addAction("🎨 Change Note Text Color")
            a_note_bg_color = menu.addAction("🖌 Change Note Background Color")
            a_note_size = menu.addAction("🔠 Change Note Text Size...")

        action = menu.exec(QtGui.QCursor.pos()) if IS_PYSIDE6 else menu.exec_(QtGui.QCursor.pos())
        
        if not action: return
        
        if action == a_undo: self.workspace.undo_last_panel_delete()
        elif action == a_color: self.change_color()
        elif action in actions_map:
            p_title, p_t, offset = actions_map[action]
            self._add_new_panel(p_title, p_t, "", offset)
        elif action == a_copy: self.copy_panel()
        elif action == a_cut: self.cut_panel()
        elif action == paste_above: self.paste_panel(0)
        elif action == paste_below: self.paste_panel(1)
        elif action == a_build_till:
            print("[KRT] menu: Build Till Here (full) ->", self.title_edit.text())
            self.workspace.build_till_panel(self, resume_from_cache=False)
        elif action == a_build_till_cached:
            print("[KRT] menu: Build Till Here (cached) ->", self.title_edit.text())
            self.workspace.build_till_panel(self, resume_from_cache=True)
        elif action == a_load_cache: self.run_from_cache()
        elif action == a_build_from: self.build_from_cache()
        elif action == a_replace_paths: self.workspace.open_path_replace_dialog()
        elif action == a_vs:
            path = self.path()
            if not os.path.exists(path) and not path.endswith(".py") and not path.endswith(".mel"):
                om.MGlobal.displayError("Cannot open raw code in VS Code. Please save as a file first.")
            else:
                # Stage 17: falls back to KRT's own simple editor if VS Code
                # isn't found, instead of just erroring.
                self.workspace.open_script_externally(path)
        elif a_edit_data is not None and action == a_edit_data:
            self.workspace.open_script_externally(_data_path)
        elif action == a_load: self.browse_file()
        elif action is not None and action == a_cc_save: self._cc_save_overwrite()
        elif action == a_dup: self.workspace.duplicate_panel(self)
        elif action == a_del_panel: self.workspace.delete_panels(self)
        elif action == a_comp:
            kwargs = {'fm': 1, 'ff': "Python (*.py)", 'caption': "Select Older File to Compare"}
            sd = self.get_start_dir()
            if os.path.exists(sd): kwargs['dir'] = sd
            old_file = file_dialog2(**kwargs)
            if old_file: subprocess.Popen(f'code -d "{self.path()}" "{old_file[0]}"', shell=True)
        elif action == a_rem: self.field.setText("")
        elif action == a_save_over: self.save_versioned_data(overwrite=True)
        elif action == a_save_new: self.save_versioned_data(overwrite=False)
        elif action in v_actions: self.field.setText(self.workspace.relativize_path(v_actions[action]))
        elif action == a_note_text_color: self.change_note_text_color()
        elif action == a_note_bg_color: self.change_note_bg_color()
        elif action == a_note_size:
            new_size, ok = QtWidgets.QInputDialog.getInt(
                self, "Note Text Size", "Size:", self.note_font_size, 8, 96)
            if ok:
                self.change_note_font_size(new_size)

    def _update_script_field_lock(self):
        """Stage 19: called on every edit to a SCRIPT/GLOBAL_SCRIPT panel's
        field (and once up front, for a value set by the constructor/Browse/
        Load that never fired textChanged). Locks the field, styled like the
        other read-only path fields, the moment it holds a real .py/.mel
        file path - stays a normal editable field for raw pasted code."""
        if self.p_type not in ("SCRIPT", "GLOBAL_SCRIPT"):
            return
        if is_script_file_ref(self.path()):
            style_readonly_path_field(self.field, self.accent)
            self._field_base_tip = self.field.toolTip()
            if hasattr(self, "btn_versions"):
                self._field_version_check()
        else:
            self.field.setReadOnly(False)
            self.field.setStyleSheet("")
            self.field.setToolTip(
                "Path to a .py/.mel script file (locks automatically once set), "
                "or paste raw Python/MEL code directly.")
            self._set_version_style(self.field, "unknown")

    def browse_file(self):
        kwargs = {'fm': 1}
        # "All Files" is listed first so the dialog shows every file type by
        # default; the type-specific filters remain available as options.
        if self.p_type in ("SCRIPT", "GLOBAL_SCRIPT"): kwargs['ff'] = "All Files (*.*);;Scripts (*.py *.mel);;Python (*.py);;MEL (*.mel)"
        elif self.p_type in ["JSON", "SHAPES", "TWEAKER", "MATERIAL"]: kwargs['ff'] = "All Files (*.*);;JSON (*.jSkin *.json)"
        elif self.p_type in ("IMPORT_3D", "IMPORT_LOD", "IMPORT_BLEND"): kwargs['ff'] = "All Files (*.*);;3D Files (*.fbx *.obj *.abc *.ma *.mb);;FBX (*.fbx);;OBJ (*.obj);;Alembic (*.abc);;Maya ASCII (*.ma);;Maya Binary (*.mb)"
        elif self.p_type == "CC_IMPORT": kwargs['ff'] = "FBX (*.fbx);;All Files (*.*)"
        elif self.p_type == "JOINT_TRANSFER": kwargs['ff'] = "JSON (*.json);;All Files (*.*)"
        elif self.p_type == "FINGER_FIX": kwargs['ff'] = "Maya Files (*.ma *.mb);;All Files (*.*)"
        elif self.p_type == "JOINT_POS": kwargs['ff'] = "Joint Positions (*.json);;All Files (*.*)"
        elif self.p_type in ("FAN_STRETCHY", "FAN_STRETCHY_SAVE"): kwargs['ff'] = "Fan + Stretchy data (*.json);;All Files (*.*)"
        elif self.p_type == "PUBLISH": kwargs['fm'] = 3; kwargs['caption'] = "Select Publish Directory"
        else: return
        
        sd = self.get_start_dir()
        if os.path.exists(sd): kwargs['dir'] = sd
        res = file_dialog2(**kwargs)
        if res: self.field.setText(self.workspace.relativize_path(res[0]))

    def execute(self, progress_ui=None, force=False):
        """`force=True` runs even when the panel's checkbox is OFF.

        Stage 45: an inactive panel is skipped by the full build (that's what
        the checkbox is for), but its own RUN button should still work - it
        is how you test one step by hand without switching the step back on
        and forgetting to switch it off again. Only the build passes
        force=False."""
        if not self.is_active and not force: return True
        # A NOTE panel is never a build step - it has no RUN button to
        # click (hidden in __init__) and nothing to run even if something
        # called this directly, so always succeed without doing anything.
        if self.p_type == "NOTE": return True
        if self.p_type in self.VERSIONED_FIELD_TYPES:
            self._field_version_check()
        success = False
        error_msg = ""
        self.btn_run.setText("RUNNING...")

        local_ui = False
        if progress_ui is None:
            self.workspace.main_window.setEnabled(False)
            progress_ui = BuildProgressDialog(self.workspace, total_steps=1)
            progress_ui.lbl_status.setText(f"Executing: {self.title_edit.text()}")
            progress_ui.show()
            local_ui = True

        QtWidgets.QApplication.processEvents()
        start_t = time.time()

        try:
            if progress_ui.is_cancelled:
                success = False
                error_msg = "Cancelled by user."
            else:
                if self.p_type == "SCRIPT":
                    func_call_txt = self.func_field.text().strip()
                    success, error_msg = self.workspace.run_script(
                        self.path(), func_call=func_call_txt,
                        share_global=(hasattr(self, 'chk_share_global')
                                      and self.chk_share_global.isChecked()))
                elif self.p_type == "GLOBAL_SCRIPT":
                    func_call_txt = self.func_field.text().strip()
                    success, error_msg = self.workspace.run_script_global(self.path(), func_call=func_call_txt)
                elif self.p_type == "IMPORT_3D":
                    # Stage 18: MA and IMPORT_3D merged into one panel type -
                    # import_3d_logic already auto-detects by extension
                    # (.abc/.fbx/.obj get their dedicated importer, anything
                    # else - including .ma/.mb - falls back to cmds.file()).
                    _before = set(cmds.ls(type="mesh", long=True) or []) if self.chk_delete_ai.isChecked() else None
                    success, error_msg = self.workspace.import_3d_logic(self.path())
                    if success and _before is not None:
                        self.workspace.delete_ai_models_logic(_before)     # only what this import added
                elif self.p_type == "JSON":
                    meshes = [m.strip() for m in self.mesh_field.text().split(",") if m.strip()]
                    controls, scale = self.reskin_settings()
                    _load = lambda: self.workspace.load_skin_cluster_logic(
                        self.path(), self.mesh_field.text(), show_popup=self.naming_popup_enabled())
                    if meshes and controls:
                        # scale the control(s) -> unbind -> load skin -> restore the scale
                        success, error_msg = self.workspace.run_scaled_skin_load(meshes, controls, scale, _load)
                    else:
                        success, error_msg = _load()
                elif self.p_type == "TWEAKER":
                    success, error_msg = self._execute_tweaker()
                elif self.p_type == "SHAPES":
                    if os.path.exists(self.path()) or os.path.exists(get_versioned_path(self.path(), True)):
                        try:
                            success = import_control_shapes(self.path())
                            if not success: error_msg = "Failed to import shapes."
                        except Exception as e:
                            success = False; error_msg = traceback.format_exc()
                    else:
                        success = False
                        error_msg = f"Shape file not found: {self.path()}"
                elif self.p_type == "MATERIAL":
                    if os.path.exists(self.path()) or os.path.exists(get_versioned_path(self.path(), True)):
                        try:
                            meshes = [m.strip() for m in self.mesh_field.text().split(",") if m.strip()]
                            success = import_material_data(self.path(), meshes=meshes if meshes else None)
                            if not success: error_msg = "Failed to import material."
                        except Exception as e:
                            success = False; error_msg = traceback.format_exc()
                    else:
                        success = False
                        error_msg = f"Material file not found: {self.path()}"
                elif self.p_type == "PUBLISH":
                    if os.path.exists(self.path()):
                        success = True
                        cmds.warning("Publish Path Validated.")
                    else:
                        success = False
                        error_msg = "Publish Path does not exist!"
                elif self.p_type in ("IMPORT_LOD", "IMPORT_BLEND"):
                    # Same import_3d_logic() as IMPORT_3D, then
                    # organize_lod_logic() runs over the scene the import
                    # just landed in. A blank file path is allowed (the
                    # rigger may just want to re-organize a scene that's
                    # already been imported/assembled by hand) - only the
                    # organize step is required to have run.
                    if self.p_type == "IMPORT_BLEND":
                        self._autofill_asset_name()
                        self._check_blend_version()
                    path = self.path().strip()
                    if path:
                        # remember what is already in the scene: only the meshes this import adds get organized
                        _before_meshes = set(cmds.ls(type="mesh", long=True) or [])
                        success, error_msg = self.workspace.import_3d_logic(path)
                        if not success:
                            pass  # don't attempt to organize on a failed import
                        else:
                            success, error_msg = self.workspace.organize_lod_logic(
                                self.asset_name_field.text(),
                                delete_ai_lod=self.chk_delete_ai.isChecked(),
                                exclude_meshes=_before_meshes)
                    else:
                        success, error_msg = self.workspace.organize_lod_logic(
                            self.asset_name_field.text(),
                            delete_ai_lod=self.chk_delete_ai.isChecked())
                elif self.p_type == "CC_IMPORT":
                    from ..PanelScripts import cc_import
                    success, error_msg = cc_import.run(
                        self.path(), self.cc_version_field.text(),
                        self.workspace.rig_root(),
                        tex_dir=self.workspace.resolve_path(self.cc_tex_field.text()),
                        new_scene=self.chk_cc_new_scene.isChecked(),
                        delete_meshes_text=self.cc_delete_field.text(),
                        face_gui_pos=self.cc_face_gui_field.text())
                    self._update_cc_output_label()
                elif self.p_type == "JOINT_POS":
                    success, error_msg = self._joint_pos_run()
                elif self.p_type == "FAN_STRETCHY":
                    success, error_msg = self._fan_stretchy_run()
                elif self.p_type == "FAN_STRETCHY_SAVE":
                    success, error_msg = self._fan_stretchy_save_run()
                elif self.p_type == "BREATHING":
                    success, error_msg = self._breathing_run()
                elif self.p_type == "FACIAL_EXTRACT":
                    success, error_msg = self._facial_extract_run()
                elif self.p_type in self.STEP_PANEL_TYPES:
                    keys = [k for k, c in self.step_checks.items() if c.isChecked()]
                    for k in self.step_status:
                        self._steps_set_status(k, "")
                    success, error_msg = self._steps_run(keys)
                elif self.p_type == "DELETE_OBJ":
                    success, error_msg = self.workspace.delete_by_name_logic(self.target_field.text())
                elif self.p_type == "ZERO_OUT":
                    success, error_msg = self.workspace.zero_out_logic(self.target_field.text())
                elif self.p_type == "PARENT_OBJ":
                    success, error_msg = self.workspace.parent_logic(
                        self.child_field.text(), self.parent_field.text())
                elif self.p_type == "INSTANCE_OBJ":
                    success, error_msg = self.workspace.create_instances_logic(
                        self.target_field.text(), self.path(),
                        self.func_field.text(), panel_uuid=self.uuid)
        finally:
            QtWidgets.QApplication.processEvents() 
            elapsed = time.time() - start_t
            mins, secs = divmod(int(elapsed), 60)

            if local_ui:
                progress_ui.progress_bar.setValue(1)
                progress_ui.close()
                self.workspace.main_window.setEnabled(True)

            if success:
                self.btn_run.setStyleSheet("background-color: #4CAF50; color: white; font-weight: bold;")
                self.btn_run.setText(panel_run_label(self.p_type))
                self.last_error_msg = ""
                if hasattr(self, 'btn_reset_err'):
                    self.btn_reset_err.setVisible(False)
                # Manual click (not part of a build): cache this step too.
                if local_ui and self.p_type != "PUBLISH":
                    self.cache_on_manual_run()
            else:
                self.btn_run.setStyleSheet("background-color: #f44336; color: white; font-weight: bold;")
                self.btn_run.setText("SHOW ERROR")
                self.last_error_msg = error_msg if error_msg else "Unknown execution failure."
                if hasattr(self, 'btn_reset_err'):
                    self.btn_reset_err.setVisible(True)

        return success
