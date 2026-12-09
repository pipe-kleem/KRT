"""curveNet2 artist tools for Maya.

Profile curves ("splines") are our own nodes (curveNetProfile), not Maya curves. Each
spline is a cubic Bezier through red anchors (curveNetHandle) with blue tangent handles,
like a pen tool. Draw with the pen (Curvenet menu > Create Spline), bind, then move the
anchors and tangents.

    import curvenet_tools as cnt
    cnt.install_menu()     # adds the Curvenet menu
    cnt.show()             # small tool window
"""
import maya.cmds as cmds

PLUGIN = "curveNet"
GROUP = "curveNet_grp"
PEN_CTX = "curveNetPenCtx1"
ANCHOR_COLOR = (1.0, 0.1, 0.1)
TANGENT_COLOR = (0.2, 0.7, 1.0)
ANCHOR_SIZE = 5.0     # screen pixels, constant at any zoom
TANGENT_SIZE = 5.0
_pen = {"profile": None}


def load_plugin():
    if not cmds.pluginInfo(PLUGIN, q=True, loaded=True):
        cmds.loadPlugin(PLUGIN)


def unload():
    """Safely unload the plugin. Deletes our nodes first and lets the viewport release its
    draw overrides before the DLL goes away (unloading while they are alive crashes Maya).
    Restarting Maya after rebuilding the plugin is still the most reliable way."""
    for t in ("curveNetDeformer", "curveNetProfile", "curveNetHandle"):
        try:
            nodes = cmds.ls(type=t) or []
        except RuntimeError:
            nodes = []
        if nodes:
            cmds.delete(nodes)
    if cmds.objExists(GROUP):
        cmds.delete(GROUP)
    cmds.flushUndo()
    cmds.refresh(force=True)
    cmds.refresh(force=True)
    if cmds.pluginInfo(PLUGIN, q=True, loaded=True):
        cmds.unloadPlugin(PLUGIN)


# ------------------------------------------------------------------ lookups
def _type(node):
    return cmds.nodeType(node)


def _shape(node, typ):
    if _type(node) == typ:
        return node
    kids = cmds.listRelatives(node, shapes=True, type=typ, fullPath=True) or []
    return kids[0] if kids else None


def profile_of(node):
    """Profile shape for a profile transform/shape or one of its handles."""
    p = _shape(node, "curveNetProfile")
    if p:
        return p
    h = _shape(node, "curveNetHandle")
    if h:
        xf = cmds.listRelatives(h, parent=True, fullPath=True)[0]
        cons = cmds.listConnections(xf + ".worldMatrix[0]", type="curveNetProfile", shapes=True) or []
        if cons:
            return cmds.ls(cons[0], long=True)[0]
    return None


def selection():
    sel = cmds.ls(sl=True, long=True) or []
    meshes, profiles = [], []
    for s in sel:
        if _shape(s, "mesh"):
            meshes.append(s)
            continue
        p = profile_of(s)
        if p and p not in profiles:
            profiles.append(p)
    return meshes, profiles


def handles_of(profile):
    """Anchor transforms of a profile, in curve order."""
    out = []
    for i in _indices(profile):
        src = cmds.listConnections("%s.handleMatrix[%d]" % (profile, i), source=True, destination=False) or []
        if src:
            out.append(cmds.ls(src[0], long=True)[0])
    return out


def tangents_of(profile, index):
    """(tangent_in, tangent_out) transforms for the anchor at this array index, or (None, None)."""
    res = []
    for attr in ("tanInMatrix", "tanOutMatrix"):
        src = cmds.listConnections("%s.%s[%d]" % (profile, attr, index), source=True, destination=False) or []
        res.append(cmds.ls(src[0], long=True)[0] if src else None)
    return tuple(res)


def _indices(profile):
    return sorted(cmds.getAttr(profile + ".handleMatrix", multiIndices=True) or [])


def deformers_on(mesh):
    hist = cmds.listHistory(mesh, pruneDagObjects=True) or []
    return [h for h in hist if _type(h) == "curveNetDeformer"]


# ------------------------------------------------------------------ profiles
def _hide(node):
    """Keep helper nodes out of the Outliner: only curveNet_grp is listed."""
    try:
        cmds.setAttr(node + ".hiddenInOutliner", 1)
    except RuntimeError:
        pass
    return node


def _group():
    if not cmds.objExists(GROUP):
        cmds.group(empty=True, name=GROUP)
    return GROUP


def new_profile(name="spline1", closed=True, line_width=None):
    """An empty spline (no anchors yet). Returns its shape node."""
    load_plugin()
    xf = cmds.createNode("transform", name=name, parent=_group())
    _hide(xf)
    shp = cmds.createNode("curveNetProfile", name=name + "Shape", parent=xf)
    for a in "trs":
        for ax in "xyz":
            cmds.setAttr("%s.%s%s" % (xf, a, ax), lock=True, keyable=False)
    cmds.setAttr(shp + ".closed", bool(closed))
    if line_width:
        cmds.setAttr(shp + ".lineWidth", line_width)
    return cmds.ls(shp, long=True)[0]


def _lock_rs(xf):
    for a in "rs":
        for ax in "xyz":
            cmds.setAttr("%s.%s%s" % (xf, a, ax), lock=True, keyable=False)


def _handle(name, parent, kind, color, size):
    xf = cmds.createNode("transform", name=name, parent=parent)
    _hide(xf)
    shp = cmds.createNode("curveNetHandle", name=xf.split("|")[-1] + "Shape", parent=xf)
    cmds.setAttr(shp + ".handleKind", kind)
    cmds.setAttr(shp + ".handleColor", *color, type="double3")
    cmds.setAttr(shp + ".handleSize", size)
    _lock_rs(xf)
    return cmds.ls(xf, long=True)[0]


def sync_rest(profile):
    """Store the current anchor and tangent positions as the spline's rest pose."""
    anchors, tans = [], []
    for i in _indices(profile):
        a = cmds.listConnections("%s.handleMatrix[%d]" % (profile, i), source=True, destination=False) or []
        tin, tout = tangents_of(profile, i)
        if not (a and tin and tout):
            continue
        anchors.append(tuple(cmds.xform(a[0], q=True, ws=True, t=True)) + (1.0,))
        tans.append(tuple(cmds.xform(tin, q=True, ws=True, t=True)) + (1.0,))
        tans.append(tuple(cmds.xform(tout, q=True, ws=True, t=True)) + (1.0,))
    if anchors:
        cmds.setAttr(profile + ".restHandles", len(anchors), *anchors, type="pointArray")
        cmds.setAttr(profile + ".restTangents", len(tans), *tans, type="pointArray")


def add_anchor(profile, pos, tan_out=None, size=None):
    """Add an anchor (red) with two tangent handles (blue) at the end of the spline.
    tan_out is the world position of the outgoing tangent; the incoming one mirrors it.
    Without tan_out the tangents have zero length (corner)."""
    used = _indices(profile)
    n = (max(used) + 1) if used else 0
    base = cmds.listRelatives(profile, parent=True)[0]
    parent = cmds.listRelatives(profile, parent=True, fullPath=True)[0]
    anchor = _handle("%s_a%d" % (base, n + 1), parent, 0, ANCHOR_COLOR, size or ANCHOR_SIZE)
    cmds.xform(anchor, ws=True, t=pos)
    short = anchor.split("|")[-1]
    tin = _handle(short + "_in", anchor, 1, TANGENT_COLOR, TANGENT_SIZE)
    tout = _handle(short + "_out", anchor, 1, TANGENT_COLOR, TANGENT_SIZE)
    if tan_out is not None:
        d = [tan_out[k] - pos[k] for k in range(3)]
        cmds.xform(tout, ws=True, t=tuple(pos[k] + d[k] for k in range(3)))
        cmds.xform(tin, ws=True, t=tuple(pos[k] - d[k] for k in range(3)))
    cmds.connectAttr(anchor + ".worldMatrix[0]", "%s.handleMatrix[%d]" % (profile, n))
    cmds.connectAttr(tin + ".worldMatrix[0]", "%s.tanInMatrix[%d]" % (profile, n))
    cmds.connectAttr(tout + ".worldMatrix[0]", "%s.tanOutMatrix[%d]" % (profile, n))
    sync_rest(profile)
    return anchor


add_handle = add_anchor   # older name


def smooth_anchors(profile, only_corners=False):
    """Give anchors smooth (Catmull-Rom like) tangents. With only_corners, anchors that
    already have pulled-out tangents are left alone."""
    anchors = handles_of(profile)
    pts = [cmds.xform(a, q=True, ws=True, t=True) for a in anchors]
    n = len(pts)
    if n < 2:
        return
    closed = cmds.getAttr(profile + ".closed")
    indices = _indices(profile)
    for i in range(n):
        prev = pts[(i - 1) % n] if (closed or i > 0) else [2 * pts[0][k] - pts[1][k] for k in range(3)]
        nxt = pts[(i + 1) % n] if (closed or i < n - 1) else [2 * pts[-1][k] - pts[-2][k] for k in range(3)]
        d = [(nxt[k] - prev[k]) / 6.0 for k in range(3)]
        tin, tout = tangents_of(profile, indices[i])
        if tin and tout and only_corners:
            tp = cmds.xform(tout, q=True, ws=True, t=True)
            if sum((tp[k] - pts[i][k]) ** 2 for k in range(3)) > 1e-10:
                continue
        if tin and tout:
            cmds.xform(tout, ws=True, t=[pts[i][k] + d[k] for k in range(3)])
            cmds.xform(tin, ws=True, t=[pts[i][k] - d[k] for k in range(3)])
    sync_rest(profile)


def create_profile(points, closed=True, name="spline1", handle_size=None, smooth=True):
    """Make a spline from world-space points (one anchor per point), smooth by default."""
    prof = new_profile(name, closed)
    for p in points:
        add_anchor(prof, p, None, handle_size)
    if smooth:
        smooth_anchors(prof)
    return prof


# ------------------------------------------------------------------ pen tool
def pen_tool():
    """Activate the pen: click on the mesh to place anchors, click-drag to pull out tangents."""
    load_plugin()
    if not cmds.contextInfo(PEN_CTX, exists=True):
        cmds.curveNetPenCtx(PEN_CTX)
    cmds.setToolTo(PEN_CTX)
    cmds.inViewMessage(amg="<hl>Pen</hl>: click on the mesh to place points, drag to pull tangents. "
                           "Click the first point to close. Enter finishes, Backspace removes, Esc cancels.",
                       pos="topCenter", fade=True)


def _pen_profile():
    p = _pen["profile"]
    if p and cmds.objExists(p):
        return p
    _pen["profile"] = None
    return None


def pen_add(pos, tan_out, has_tangents):
    """Called by the pen context when a point is committed."""
    cmds.undoInfo(openChunk=True, chunkName="curveNetPenAdd")
    try:
        prof = _pen_profile()
        if prof is None:
            idx = len(cmds.ls(type="curveNetProfile")) + 1
            prof = _pen["profile"] = new_profile("spline%d" % idx, closed=False)
        add_anchor(prof, tuple(pos), tuple(tan_out) if has_tangents else None)
    finally:
        cmds.undoInfo(closeChunk=True)


def pen_finish(closed):
    cmds.undoInfo(openChunk=True, chunkName="curveNetPenFinish")
    try:
        prof = _pen_profile()
        if prof:
            n = len(_indices(prof))
            xf = cmds.listRelatives(prof, parent=True, fullPath=True)[0]
            if n < 2:
                cmds.delete(xf)
            else:
                cmds.setAttr(prof + ".closed", bool(closed and n >= 3))
                smooth_anchors(prof, only_corners=True)   # plain clicks become smooth points
                sync_rest(prof)
                cmds.select(xf, replace=True)
        _pen["profile"] = None
    finally:
        cmds.undoInfo(closeChunk=True)


def pen_remove_last():
    prof = _pen_profile()
    if not prof:
        return
    cmds.undoInfo(openChunk=True, chunkName="curveNetPenRemove")
    try:
        anchors = handles_of(prof)
        if len(anchors) > 1:
            cmds.delete(anchors[-1])
            sync_rest(prof)
        else:
            cmds.delete(cmds.listRelatives(prof, parent=True, fullPath=True)[0])
            _pen["profile"] = None
    finally:
        cmds.undoInfo(closeChunk=True)


def pen_cancel():
    prof = _pen_profile()
    if prof:
        cmds.delete(cmds.listRelatives(prof, parent=True, fullPath=True)[0])
    _pen["profile"] = None


def draw_on_mesh(mesh=None, closed=True):
    """Older name: starts the pen tool (select the mesh first)."""
    pen_tool()


def done_drawing():
    cmds.setToolTo("selectSuperContext")


# ------------------------------------------------------------------ binding
def add_profile(deformer, profile):
    i = (max(cmds.getAttr(deformer + ".restCurve", multiIndices=True) or [-1])) + 1
    cmds.connectAttr(profile + ".outRestPoints", "%s.restCurve[%d]" % (deformer, i))
    cmds.connectAttr(profile + ".outPoints", "%s.driverCurve[%d]" % (deformer, i))
    return i


def create(mesh=None, profiles=None, name="curveNet1", **attrs):
    """Bind profile curves to a mesh. With no arguments uses the selection."""
    load_plugin()
    if mesh is None or profiles is None:
        meshes, sel = selection()
        mesh = mesh or (meshes[0] if meshes else None)
        profiles = profiles or sel
    if not mesh or not profiles:
        cmds.error("Select a mesh and one or more profile curves (or their handles).")
    dfm = cmds.deformer(mesh, type="curveNetDeformer", name=name)[0]
    for k, v in attrs.items():
        cmds.setAttr("%s.%s" % (dfm, k), v)
    for p in profiles:
        add_profile(dfm, p)
    return dfm


def rebind(deformer):
    """Make the current handle positions and current mesh the new rest pose."""
    for i in cmds.getAttr(deformer + ".driverCurve", multiIndices=True) or []:
        src = cmds.listConnections("%s.driverCurve[%d]" % (deformer, i), source=True, destination=False, shapes=True) or []
        if src:
            sync_rest(cmds.ls(src[0], long=True)[0])
    cmds.setAttr(deformer + ".rebind", cmds.getAttr(deformer + ".rebind") + 1)


# ------------------------------------------------------------------ look
def set_look(line_width=None, handle_size=None):
    for p in cmds.ls(type="curveNetProfile"):
        if line_width is not None:
            cmds.setAttr(p + ".lineWidth", line_width)
    for h in cmds.ls(type="curveNetHandle"):
        if handle_size is not None:
            kind = cmds.getAttr(h + ".handleKind")
            cmds.setAttr(h + ".handleSize", handle_size * (0.75 if kind == 1 else 1.0))


# ------------------------------------------------------------------ curvenet group
def group_curvenet(profiles=None, name="curvenet1"):
    """Group splines into one curvenet (a transform that holds them)."""
    if profiles is None:
        _, profiles = selection()
    if not profiles:
        cmds.error("Select one or more splines.")
    xfs = [cmds.listRelatives(p, parent=True, fullPath=True)[0] for p in profiles]
    grp = _hide(cmds.group(empty=True, name=name, parent=_group()))
    for x in xfs:
        cmds.parent(x, grp)
    cmds.select(grp, replace=True)
    return grp


def profiles_in(node):
    """Splines under a transform (a curvenet group), or the spline a node belongs to."""
    p = profile_of(node)
    if p:
        return [p]
    kids = cmds.listRelatives(node, allDescendents=True, type="curveNetProfile", fullPath=True) or []
    return list(kids)


def add_deformer_to_selected_mesh():
    meshes, profs = selection()
    if not meshes:
        cmds.error("Select the mesh, plus the splines or curvenet group to bind.")
    for s in cmds.ls(sl=True, long=True) or []:
        for p in profiles_in(s):
            if p not in profs:
                profs.append(p)
    return create(meshes[0], profs)


# ------------------------------------------------------------------ UI
def _selected_deformer():
    for s in cmds.ls(sl=True, long=True) or []:
        if _type(s) == "curveNetDeformer":
            return s
        found = deformers_on(s)
        if found:
            return found[0]
    cmds.error("Select the mesh (or the curveNetDeformer).")


def connect_splines_to_deformer():
    dfm = _selected_deformer()
    count = 0
    for s in cmds.ls(sl=True, long=True) or []:
        for p in profiles_in(s):
            if not cmds.listConnections(p + ".outPoints", type="curveNetDeformer"):
                add_profile(dfm, p)
                count += 1
    return count


def merge_anchors(keep, drop):
    """Make 'drop' and 'keep' one shared junction: every spline that used 'drop' uses 'keep'
    instead, with its tangent handles moved under 'keep'. Returns the splines that were rewired."""
    keep = cmds.ls(keep, long=True)[0]
    drop = cmds.ls(drop, long=True)[0]
    if keep == drop:
        return []
    rewired = []
    for prof in cmds.ls(type="curveNetProfile", long=True):
        for i in _indices(prof):
            src = cmds.listConnections("%s.handleMatrix[%d]" % (prof, i), source=True, destination=False) or []
            if not src or cmds.ls(src[0], long=True)[0] != drop:
                continue
            tin, tout = tangents_of(prof, i)
            cmds.connectAttr(keep + ".worldMatrix[0]", "%s.handleMatrix[%d]" % (prof, i), force=True)
            for t in (tin, tout):
                if t:
                    cmds.parent(t, keep, relative=False)
            rewired.append(prof)
    # the dropped anchor may still own tangent handles of nothing; remove it when it is unused
    if not cmds.listConnections(drop + ".worldMatrix[0]", type="curveNetProfile"):
        kids = cmds.listRelatives(drop, children=True, fullPath=True, type="transform") or []
        if kids:
            cmds.delete(kids)
        cmds.delete(drop)
    for prof in set(rewired):
        sync_rest(prof)
    return sorted(set(rewired))


def soft_move(anchor, delta, reach=3):
    """Move an anchor and let its neighbours along every spline follow with a smooth falloff,
    so the curves bend gently instead of kinking. reach = number of anchors each side."""
    import math
    anchor = cmds.ls(anchor, long=True)[0]
    moved = {}
    for prof in cmds.ls(type="curveNetProfile", long=True):
        anchors = handles_of(prof)
        if anchor not in anchors:
            continue
        n = len(anchors)
        pos = anchors.index(anchor)
        closed = cmds.getAttr(prof + ".closed")
        for k, a in enumerate(anchors):
            d = abs(k - pos)
            if closed:
                d = min(d, n - d)
            if d > reach:
                continue
            w = 0.5 * (1.0 + math.cos(math.pi * d / float(reach + 1)))
            moved[a] = max(moved.get(a, 0.0), w)
    for a, w in moved.items():
        cmds.move(delta[0] * w, delta[1] * w, delta[2] * w, a, relative=True, worldSpace=True)
    return len(moved)


def _anchor_of_selection(node):
    """Red anchor for a selected anchor, or the owner of a selected tangent handle."""
    sh = _shape(node, "curveNetHandle")
    if not sh:
        return None
    if cmds.getAttr(sh + ".handleKind") == 0:
        return cmds.ls(node, long=True)[0]
    par = cmds.listRelatives(node, parent=True, fullPath=True) or []
    if par and _shape(par[0], "curveNetHandle"):
        return par[0]
    return None


def _merge_selected():
    sel = []
    for h in cmds.ls(sl=True, long=True) or []:
        a = _anchor_of_selection(h)
        if a and a not in sel:
            sel.append(a)
    if len(sel) < 2:
        cmds.warning("Select two or more red anchors (the first one stays).")
        return
    for other in sel[1:]:
        merge_anchors(sel[0], other)
    cmds.select(sel[0], replace=True)


def _grid_on_selected():
    meshes, _ = selection()
    if not meshes:
        cmds.warning("Select the sphere first.")
        return
    bb = cmds.exactWorldBoundingBox(meshes[0])
    center = [(bb[i] + bb[i + 3]) / 2.0 for i in range(3)]
    radius = max(bb[i + 3] - bb[i] for i in range(3)) / 2.0 * 1.01
    cmds.undoInfo(openChunk=True, chunkName="curveNetGrid")
    try:
        grid_net_on_sphere(radius, center)
    finally:
        cmds.undoInfo(closeChunk=True)


def install_menu():
    """Adds a 'Curvenet' menu to Maya's main menu bar for this session."""
    load_plugin()
    menu = "curveNetMenu"
    if cmds.menu(menu, exists=True):
        cmds.deleteUI(menu)
    cmds.menu(menu, label="Curvenet", parent="MayaWindow", tearOff=True)
    cmds.menuItem(label="Create Spline (Pen)", annotation="Click on the mesh to place points; drag to pull tangents",
                  command=lambda *_: pen_tool())
    cmds.menuItem(label="Group Splines Into Curvenet", command=lambda *_: group_curvenet())
    cmds.menuItem(label="Sphere Grid Network (Selected Sphere)",
                  annotation="Builds a cube-sphere grid of splines with shared junctions on the selected sphere",
                  command=lambda *_: _grid_on_selected())
    cmds.menuItem(divider=True)
    cmds.menuItem(label="Add Deformer To Selected Mesh", command=lambda *_: add_deformer_to_selected_mesh())
    cmds.menuItem(label="Connect Splines To Deformer", command=lambda *_: connect_splines_to_deformer())
    cmds.menuItem(label="Recompute Current Setup", command=lambda *_: rebind(_selected_deformer()))
    cmds.menuItem(divider=True)
    cmds.menuItem(label="Merge Selected Anchors (Junction)",
                  annotation="Select two or more red anchors: the first stays and the others join it",
                  command=lambda *_: _merge_selected())
    cmds.menuItem(label="Smooth Selected Spline", command=lambda *_: [smooth_anchors(p) for p in selection()[1]])
    cmds.menuItem(label="Tools Window...", command=lambda *_: show())
    return menu


def show():
    load_plugin()
    win = "curveNetToolsWin"
    if cmds.window(win, exists=True):
        cmds.deleteUI(win)
    cmds.window(win, title="Curvenet", widthHeight=(280, 300))
    cmds.columnLayout(adjustableColumn=True, rowSpacing=4, columnAttach=("both", 6))
    cmds.text(label="1. Draw", align="left", font="boldLabelFont")
    cmds.button(label="Create Spline (Pen tool)", command=lambda *_: pen_tool())
    cmds.text(label="Click = point, drag = tangents, Enter = finish", align="left")
    cmds.text(label="2. Bind", align="left", font="boldLabelFont")
    cmds.button(label="Add Deformer To Selected Mesh", command=lambda *_: add_deformer_to_selected_mesh())
    cmds.button(label="Connect Splines To Deformer", command=lambda *_: connect_splines_to_deformer())
    cmds.button(label="Recompute Current Setup", command=lambda *_: rebind(_selected_deformer()))
    cmds.text(label="3. Look", align="left", font="boldLabelFont")
    cmds.floatSliderGrp(label="Curve width", field=True, minValue=1, maxValue=20, value=5,
                        changeCommand=lambda v: set_look(line_width=v))
    cmds.floatSliderGrp(label="Handle size", field=True, minValue=2, maxValue=60, value=5,
                        changeCommand=lambda v: set_look(handle_size=v))
    cmds.showWindow(win)


# ------------------------------------------------------------------ curvenet networks
def _attach(profile, n, anchor, tin, tout):
    cmds.connectAttr(anchor + ".worldMatrix[0]", "%s.handleMatrix[%d]" % (profile, n))
    cmds.connectAttr(tin + ".worldMatrix[0]", "%s.tanInMatrix[%d]" % (profile, n))
    cmds.connectAttr(tout + ".worldMatrix[0]", "%s.tanOutMatrix[%d]" % (profile, n))


def cube_net_on_sphere(radius=3.03, center=(0.0, 0.0, 0.0), mid=5, name="cubeNet"):
    """A curvenet of 12 edge splines wrapping a sphere like a cube. The 8 corners are shared
    junctions: one red anchor per corner, used by the 3 splines that meet there."""
    import math
    load_plugin()
    grp = _hide(cmds.group(empty=True, name=name, parent=_group()))
    cs = [(sx, sy, sz) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]

    def unit(v):
        l = math.sqrt(sum(c * c for c in v))
        return [c / l for c in v]

    def world(u):
        return [center[k] + radius * u[k] for k in range(3)]

    corner = {}
    for c in cs:
        nm = "%s_c%s" % (name, "".join("p" if v > 0 else "n" for v in c))
        a = _handle(nm, _group(), 0, ANCHOR_COLOR, ANCHOR_SIZE * 1.2)
        cmds.xform(a, ws=True, t=world(unit(c)))
        corner[c] = a
    edges = [(a, b) for i, a in enumerate(cs) for b in cs[i + 1:] if sum(x != y for x, y in zip(a, b)) == 1]
    profiles = []
    for ei, (ca, cb) in enumerate(edges):
        ua, ub = unit(ca), unit(cb)
        om = math.acos(max(-1.0, min(1.0, sum(x * y for x, y in zip(ua, ub)))))
        pts = [world([(math.sin((1 - t) * om) * ua[k] + math.sin(t * om) * ub[k]) / math.sin(om) for k in range(3)])
               for t in [i / float(mid + 1) for i in range(mid + 2)]]
        prof = new_profile("%s_e%d" % (name, ei + 1), closed=False)
        xf = cmds.listRelatives(prof, parent=True, fullPath=True)[0]
        xf = cmds.parent(xf, grp)[0]
        xf = cmds.ls(xf, long=True)[0]
        prof = cmds.ls(cmds.listRelatives(xf, shapes=True, fullPath=True)[0], long=True)[0]
        last = len(pts) - 1
        for i, p in enumerate(pts):
            if i == 0 or i == last:
                a = corner[ca if i == 0 else cb]
            else:
                a = _handle("%s_a%d" % (xf.split("|")[-1], i), _group(), 0, ANCHOR_COLOR, ANCHOR_SIZE)
                cmds.xform(a, ws=True, t=p)
            short = a.split("|")[-1]
            tin = _handle("%s_e%d_in" % (short, ei + 1), a, 1, TANGENT_COLOR, TANGENT_SIZE)
            tout = _handle("%s_e%d_out" % (short, ei + 1), a, 1, TANGENT_COLOR, TANGENT_SIZE)
            if 0 < i < last:
                d = [(pts[i + 1][k] - pts[i - 1][k]) / 6.0 for k in range(3)]
                cmds.xform(tout, ws=True, t=[p[k] + d[k] for k in range(3)])
                cmds.xform(tin, ws=True, t=[p[k] - d[k] for k in range(3)])
            _attach(prof, i, a, tin, tout)
        sync_rest(prof)
        profiles.append(prof)
    cmds.select(clear=True)
    return grp, profiles


def grid_net_on_sphere(radius=3.03, center=(0.0, 0.0, 0.0), divisions=4, mid=1, name="gridNet"):
    """A cube-sphere grid of closed splines: each cube face is split into divisions x divisions
    cells and the grid lines are wrapped onto the sphere. Lines that cross share one red anchor
    (a junction), so moving a crossing moves every line through it."""
    import math
    load_plugin()
    grp = _hide(cmds.group(empty=True, name=name, parent=_group()))
    steps = [-1.0 + 2.0 * k / divisions for k in range(divisions + 1)]

    def world(p):
        l = math.sqrt(sum(c * c for c in p))
        return [center[k] + radius * p[k] / l for k in range(3)]

    def key(p):
        return tuple(int(round((c + 1.0) * divisions / 2.0)) for c in p)

    # perimeter of the square [-1,1]^2, lattice points in order, counter-clockwise
    peri = [(steps[i], -1.0) for i in range(divisions)] + [(1.0, steps[i]) for i in range(divisions)] \
         + [(steps[divisions - i], 1.0) for i in range(divisions)] + [(-1.0, steps[divisions - i]) for i in range(divisions)]
    anchors = {}
    profiles = []

    def anchor_for(p):
        k = key(p)
        if k not in anchors:
            a = _handle("%s_j%d_%d_%d" % (name, k[0], k[1], k[2]), _group(), 0, ANCHOR_COLOR, ANCHOR_SIZE)
            cmds.xform(a, ws=True, t=world(p))
            anchors[k] = a
        return anchors[k]

    for axis in range(3):
        for ci, c in enumerate(steps):
            # points of this loop: lattice points then mid points between them
            seq = []          # (cube point, shared?, sharp?)
            n = len(peri)
            for i in range(n):
                u, v = peri[i]
                un, vn = peri[(i + 1) % n]
                def to3(a, b):
                    p = [0.0, 0.0, 0.0]
                    p[axis] = c
                    p[(axis + 1) % 3] = a
                    p[(axis + 2) % 3] = b
                    return p
                sharp = abs(u) == 1.0 and abs(v) == 1.0 and abs(c) == 1.0
                seq.append((to3(u, v), True, sharp))
                for m in range(1, mid + 1):
                    t = m / float(mid + 1)
                    seq.append((to3(u + (un - u) * t, v + (vn - v) * t), False, False))
            wpts = [world(p) for p, _, _ in seq]
            prof = new_profile("%s_l%d_%d" % (name, axis, ci), closed=True)
            xf = cmds.listRelatives(prof, parent=True, fullPath=True)[0]
            xf = cmds.ls(cmds.parent(xf, grp)[0], long=True)[0]
            prof = cmds.ls(cmds.listRelatives(xf, shapes=True, fullPath=True)[0], long=True)[0]
            m_ = len(seq)
            for i, (p, shared, sharp) in enumerate(seq):
                if shared:
                    a = anchor_for(p)
                else:
                    a = _handle("%s_m%d" % (xf.split("|")[-1], i), _group(), 0, ANCHOR_COLOR, ANCHOR_SIZE)
                    cmds.xform(a, ws=True, t=wpts[i])
                short = a.split("|")[-1]
                tin = _handle("%s_%s_in" % (short, xf.split("|")[-1]), a, 1, TANGENT_COLOR, TANGENT_SIZE)
                tout = _handle("%s_%s_out" % (short, xf.split("|")[-1]), a, 1, TANGENT_COLOR, TANGENT_SIZE)
                if not sharp:
                    d = [(wpts[(i + 1) % m_][k] - wpts[(i - 1) % m_][k]) / 6.0 for k in range(3)]
                    pw = wpts[i]
                    cmds.xform(tout, ws=True, t=[pw[k] + d[k] for k in range(3)])
                    cmds.xform(tin, ws=True, t=[pw[k] - d[k] for k in range(3)])
                _attach(prof, i, a, tin, tout)
            sync_rest(prof)
            profiles.append(prof)
    cmds.select(clear=True)
    return grp, profiles


# ================================================================== single-node networks
# The functions below replace the older one-node-per-point tools. A whole network is one
# curveNetShape node (see curvenet_net.py).
import curvenet_net as _cn


def pen_add(pos, tan_out, has_tangents):
    _cn.pen_add(pos, tan_out, has_tangents)


def pen_finish(closed):
    _cn.pen_finish(closed)


def pen_remove_last():
    _cn.pen_remove_last()


def pen_cancel():
    _cn.pen_cancel()


def edit_tool():
    _cn.edit_tool()


def grid_on_selected():
    meshes = [s for s in (cmds.ls(sl=True, long=True) or []) if _cn._is_mesh(s)]
    if not meshes:
        cmds.warning("Select the sphere first.")
        return None
    cmds.undoInfo(openChunk=True, chunkName="curveNetGrid")
    try:
        node = _cn.grid_net(meshes[0], name="VNcurveNet")
        cmds.select(cmds.listRelatives(node, parent=True, fullPath=True)[0], replace=True)
    finally:
        cmds.undoInfo(closeChunk=True)
    return node


def _bind_selection():
    return _cn.bind()


def _recompute():
    sel = cmds.ls(sl=True, long=True) or []
    for s in sel:
        for h in cmds.listHistory(s, pruneDagObjects=True) or []:
            if cmds.nodeType(h) == "curveNetDeformer":
                _cn.rebind(h)
                return
    for d in cmds.ls(type="curveNetDeformer") or []:
        _cn.rebind(d)


def install_menu():
    """Adds a 'Curvenet' menu to Maya's main menu bar for this session."""
    load_plugin()
    menu = "curveNetMenu"
    if cmds.menu(menu, exists=True):
        cmds.deleteUI(menu)
    cmds.menu(menu, label="Curvenet", parent="MayaWindow", tearOff=True)
    cmds.menuItem(label="Create Spline (Pen)", annotation="Click on the mesh to place points; drag to pull tangents",
                  command=lambda *_: pen_tool())
    cmds.menuItem(label="Edit Points (Select / Move)",
                  annotation="Click a point to select it, drag to move, drag empty space to box select",
                  command=lambda *_: edit_tool())
    cmds.menuItem(label="Sphere Grid Network (Selected Sphere)",
                  annotation="One curveNet node with a cube-sphere grid of splines on the selected sphere",
                  command=lambda *_: grid_on_selected())
    cmds.menuItem(divider=True)
    cmds.menuItem(label="Add Deformer (select mesh, then VNcurveNet)", command=lambda *_: _bind_selection())
    cmds.menuItem(label="Recompute Current Setup", command=lambda *_: _recompute())
    cmds.menuItem(divider=True)
    cmds.menuItem(label="Merge Selected Points (Junction)",
                  annotation="Select points with Edit Points: the first stays and the others join it",
                  command=lambda *_: _cn.merge_selected())
    cmds.menuItem(label="Delete Selected Points", command=lambda *_: _cn.net_delete_selected())
    cmds.menuItem(label="Smooth Selected Network", command=lambda *_: _cn.smooth_all())
    cmds.menuItem(divider=True)
    cmds.menuItem(label="Create Point Controls (move/rotate/scale gizmos)", command=lambda *_: _cn.create_point_controls())
    cmds.menuItem(label="Remove Point Controls (keep pose)", command=lambda *_: _cn.remove_point_controls())
    cmds.menuItem(divider=True)
    cmds.menuItem(label="Bind To Joints (select joints, then VNcurveNet)", command=lambda *_: _cn.bind_to_joints())
    cmds.menuItem(label="Create Joint-Bind Proxy (select VNcurveNet)", command=lambda *_: _cn.create_bind_proxy())
    cmds.menuItem(label="Paint Joint Weights", command=lambda *_: _cn.paint_joint_weights())
    cmds.menuItem(label="Done Painting", command=lambda *_: _cn.done_painting())
    cmds.menuItem(label="Remove Joint-Bind Proxy (keep pose)", command=lambda *_: _cn.remove_bind_proxy())
    return menu


def show():
    load_plugin()
    win = "curveNetToolsWin"
    if cmds.window(win, exists=True):
        cmds.deleteUI(win)
    cmds.window(win, title="Curvenet", widthHeight=(280, 260))
    cmds.columnLayout(adjustableColumn=True, rowSpacing=4, columnAttach=("both", 6))
    cmds.text(label="1. Draw", align="left", font="boldLabelFont")
    cmds.button(label="Create Spline (Pen tool)", command=lambda *_: pen_tool())
    cmds.button(label="Sphere Grid Network (selected sphere)", command=lambda *_: grid_on_selected())
    cmds.text(label="2. Edit", align="left", font="boldLabelFont")
    cmds.button(label="Edit Points (select / move)", command=lambda *_: edit_tool())
    cmds.button(label="Merge Selected Points (junction)", command=lambda *_: _cn.merge_selected())
    cmds.text(label="3. Bind", align="left", font="boldLabelFont")
    cmds.button(label="Add Deformer (mesh, then curveNet)", command=lambda *_: _bind_selection())
    cmds.button(label="Recompute Current Setup", command=lambda *_: _recompute())
    cmds.showWindow(win)
