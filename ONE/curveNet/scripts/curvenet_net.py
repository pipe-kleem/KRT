"""curveNet2: single-node curve networks.

One curveNetShape node holds a whole network: points (anchors), splines as lists of point
indices (a point used by several splines is a shared junction) and a Bezier tangent pair per
spline vertex. Splines are outputs of the node and feed the deformer.

    import curvenet_net as cn
    cn.grid_net("ball")                 # a cube-sphere grid on a sphere
    cn.edit_tool()                      # select / move points (like CVs)
"""
import maya.cmds as cmds
import maya.mel as mel
import maya.api.OpenMaya as om2

PLUGIN = "curveNet"
TYPE = "curveNetShape"
EDIT_CTX = "curveNetEditCtx1"


def load_plugin():
    if not cmds.pluginInfo(PLUGIN, q=True, loaded=True):
        cmds.loadPlugin(PLUGIN)


# ------------------------------------------------------------------ data model
# net = {"pos": [[x,y,z],...], "splines": [{"closed": bool, "ids": [...], "tin": [[..]], "tout": [[..]]}]}

def _plug(node, attr):
    sel = om2.MSelectionList()
    sel.add(node)
    return om2.MFnDependencyNode(sel.getDependNode(0)).findPlug(attr, False)


def _read_points(node, attr):
    obj = _plug(node, attr).asMObject()
    try:
        arr = om2.MFnPointArrayData(obj).array()
    except RuntimeError:
        return []
    return [[p.x, p.y, p.z] for p in arr]


def _read_ints(node, attr):
    obj = _plug(node, attr).asMObject()
    try:
        return list(om2.MFnIntArrayData(obj).array())
    except RuntimeError:
        return []


def _set_points(node, attr, pts):
    cmds.setAttr("%s.%s" % (node, attr), len(pts), *[(p[0], p[1], p[2], 1.0) for p in pts], type="pointArray")


def _set_splines_attr(node, flat):
    cmds.setAttr(node + ".splines", flat if flat else [0, 0], type="Int32Array")


def set_selection(node, codes):
    """Selection is display state only (not undoable, not saved)."""
    _plug(node, "selectedPoints").setMObject(om2.MFnIntArrayData().create(om2.MIntArray(list(codes))))


def broken_ids(node):
    """Anchors whose two tangent handles are independent (Bezier 'broken' tangents)."""
    try:
        return sorted(i for i in _read_ints(node, "brokenPoints") if i >= 0)
    except Exception:
        return []


def _set_broken(node, ids):
    cmds.setAttr(node + ".brokenPoints", [-1] + sorted(set(ids)), type="Int32Array")


def toggle_break(node, anchor_id):
    """Double-click on a point: break its handles in two, or join them again.
    Joining mirrors the outgoing handle onto the incoming one. One undo step."""
    node = net_of(node) or node
    cmds.undoInfo(openChunk=True, chunkName="curveNetBreakTangent")
    try:
        ids = set(broken_ids(node))
        if anchor_id in ids:
            ids.discard(anchor_id)
            net = read_net(node)
            a = net["pos"][anchor_id]
            for s in net["splines"]:
                for k, i in enumerate(s["ids"]):
                    if i == anchor_id:
                        o = s["tout"][k]
                        s["tin"][k] = [2 * a[j] - o[j] for j in range(3)]
            tin = [t for s in net["splines"] for t in s["tin"]]
            _set_points(node, "tanIn", tin)
        else:
            ids.add(anchor_id)
        _set_broken(node, ids)
    finally:
        cmds.undoInfo(closeChunk=True)
    return anchor_id in ids


BIND_PROXY_SUFFIX = "_bindProxy"


def create_bind_proxy(node=None):
    """Make a one-CV-per-point proxy curve that can be skinned to joints.
    The points of the net then follow the skinned CVs; edits stay possible as an offset."""
    node = net_of(node) if node else (selected_nets() or nets() or [None])[0]
    if not node:
        raise RuntimeError("Select a curveNet first")
    pos = _read_points(node, "pos")
    if len(pos) < 2:
        raise RuntimeError("The curveNet needs at least 2 points")
    xf = cmds.listRelatives(node, parent=True, fullPath=True)[0]
    base = xf.split("|")[-1]
    old = cmds.listConnections(node + ".bindCurve", source=True, destination=False, shapes=True) or []
    if old:
        raise RuntimeError("%s already has a bind proxy: %s" % (base, old[0]))
    cmds.undoInfo(openChunk=True, chunkName="curveNetBindProxy")
    try:
        crv = cmds.curve(degree=1, point=[(p[0], p[1], p[2]) for p in pos], name=base + BIND_PROXY_SUFFIX)
        shp = cmds.listRelatives(crv, shapes=True, fullPath=True)[0]
        _set_points(node, "bindRest", [(p[0], p[1], p[2]) for p in pos])
        # keep it internal: child of the net, hidden in the Outliner and in the viewport
        crv = cmds.parent(crv, xf)[0]
        crv = cmds.ls(crv, long=True)[0]
        shp = cmds.listRelatives(crv, shapes=True, fullPath=True)[0]
        cmds.setAttr(crv + ".hiddenInOutliner", True)
        cmds.setAttr(shp + ".overrideEnabled", 1)
        cmds.setAttr(shp + ".overrideVisibility", 0)
        cmds.connectAttr(shp + ".worldSpace[0]", node + ".bindCurve", force=True)
        cmds.select(crv, replace=True)
    finally:
        cmds.undoInfo(closeChunk=True)
    return crv


def bind_to_joints(joints=None, node=None):
    """One click: select the joints and the VNcurveNet, run this. Creates the hidden proxy and skins it
    to the joints; paint weights on the proxy curve like on any curve."""
    sel = cmds.ls(sl=True, long=True) or []
    joints = joints or cmds.ls(sel, type="joint", long=True)
    if node is None:
        netsel = [n for n in sel if net_of(n)]
        node = net_of(netsel[0]) if netsel else None
    if not node or not joints:
        raise RuntimeError("Select the joints, then the VNcurveNet, then run Bind To Joints")
    crv = create_bind_proxy(node)
    cmds.skinCluster(joints, crv, toSelectedBones=True, name=crv.split("|")[-1] + "_skin")
    cmds.select(crv, replace=True)
    paint_joint_weights(node)
    return crv


def _ctrl_locators(node):
    out = {}
    for plug in cmds.listConnections(node + ".ctrlMatrix", plugs=True, source=True, destination=False) or []:
        pass
    for i in cmds.getAttr(node + ".ctrlMatrix", multiIndices=True) or []:
        src = cmds.listConnections("%s.ctrlMatrix[%d]" % (node, i), source=True, destination=False) or []
        if src:
            out[i] = cmds.ls(src[0], long=True)[0]
    return out


def create_point_controls(node=None, ids=None):
    """Give points a real Maya transform each (translate / rotate / scale channels, normal gizmos).
    Child of the net, hidden in the Outliner, picked in the viewport like a locator."""
    node = net_of(node) if node else (selected_nets() or nets() or [None])[0]
    if not node:
        raise RuntimeError("Select a VNcurveNet first")
    pos = _read_points(node, "pos")
    used = sorted({i for s in read_net(node)["splines"] for i in s["ids"]})
    if ids is None:
        ids = selected_anchor_ids(node) or used
    ids = [i for i in ids if i in used and i < len(pos)]
    have = _ctrl_locators(node)
    xf = cmds.listRelatives(node, parent=True, fullPath=True)[0]
    base = xf.split("|")[-1]
    made = []
    cmds.undoInfo(openChunk=True, chunkName="curveNetPointControls")
    try:
        for i in ids:
            if i in have:
                continue
            loc = cmds.spaceLocator(name="%s_pt%d" % (base, i))[0]
            loc = cmds.parent(loc, xf)[0]
            loc = cmds.ls(loc, long=True)[0]
            cmds.xform(loc, ws=True, translation=pos[i][:3])
            shp = cmds.listRelatives(loc, shapes=True, fullPath=True)[0]
            for ax in "XYZ":
                cmds.setAttr("%s.localScale%s" % (shp, ax), 0.12)
            cmds.setAttr(loc + ".hiddenInOutliner", True)
            m = cmds.xform(loc, q=True, ws=True, matrix=True)
            cmds.setAttr("%s.ctrlRest[%d]" % (node, i), m, type="matrix")
            cmds.connectAttr(loc + ".worldMatrix[0]", "%s.ctrlMatrix[%d]" % (node, i), force=True)
            made.append(loc)
    finally:
        cmds.undoInfo(closeChunk=True)
    if made:
        cmds.select(made, replace=True)
    return made


def remove_point_controls(node=None):
    """Bake the controls' current pose into the points and delete the control transforms."""
    node = net_of(node) if node else (selected_nets() or nets() or [None])[0]
    if not node:
        return
    locs = _ctrl_locators(node)
    if not locs:
        return
    cmds.undoInfo(openChunk=True, chunkName="curveNetRemoveControls")
    try:
        eff = [tuple(p[:3]) for p in _read_points(node, "effPos")]
        effi = [tuple(p[:3]) for p in _read_points(node, "effTanIn")]
        effo = [tuple(p[:3]) for p in _read_points(node, "effTanOut")]
        for i, loc in locs.items():
            cmds.disconnectAttr(loc + ".worldMatrix[0]", "%s.ctrlMatrix[%d]" % (node, i))
            cmds.removeMultiInstance("%s.ctrlRest[%d]" % (node, i), b=True)
        if eff:
            _set_points(node, "pos", eff)
            _set_points(node, "tanIn", effi)
            _set_points(node, "tanOut", effo)
        for loc in locs.values():
            if cmds.objExists(loc):
                cmds.delete(loc)
    finally:
        cmds.undoInfo(closeChunk=True)


def _proxy_of(node):
    src = cmds.listConnections(node + ".bindCurve", source=True, destination=False, shapes=True) or []
    out = []
    for s in src:
        if cmds.nodeType(s) == "nurbsCurve":
            out.append(cmds.listRelatives(s, parent=True, fullPath=True)[0])
        else:
            out.append(cmds.ls(s, long=True)[0])
    return out


def paint_joint_weights(node=None):
    """Show the (normally invisible) proxy and open Paint Skin Weights on it."""
    node = net_of(node) if node else (selected_nets() or nets() or [None])[0]
    px = _proxy_of(node) if node else []
    if not px:
        raise RuntimeError("This VNcurveNet is not bound to joints yet (use Bind To Joints)")
    shp = cmds.listRelatives(px[0], shapes=True, fullPath=True)[0]
    cmds.setAttr(shp + ".overrideVisibility", 1)
    cmds.select(px[0], replace=True)
    mel.eval("ArtPaintSkinWeightsTool")


def done_painting(node=None):
    node = net_of(node) if node else (selected_nets() or nets() or [None])[0]
    for px in (_proxy_of(node) if node else []):
        shp = cmds.listRelatives(px, shapes=True, fullPath=True)[0]
        cmds.setAttr(shp + ".overrideVisibility", 0)
    if node:
        cmds.setToolTo("selectSuperContext")
        cmds.select(cmds.listRelatives(node, parent=True, fullPath=True), replace=True)


def remove_bind_proxy(node=None):
    node = net_of(node) if node else (selected_nets() or nets() or [None])[0]
    if not node:
        return
    src = _proxy_of(node)
    cmds.undoInfo(openChunk=True, chunkName="curveNetUnbind")
    try:
        # bake the current effective position into the stored points, then drop the proxy
        eff = [(p[0], p[1], p[2]) for p in _read_points(node, "effPos")]
        effi = [(p[0], p[1], p[2]) for p in _read_points(node, "effTanIn")]
        effo = [(p[0], p[1], p[2]) for p in _read_points(node, "effTanOut")]
        cmds.disconnectAttr(cmds.listConnections(node + ".bindCurve", plugs=True, source=True)[0], node + ".bindCurve")
        if eff:
            _set_points(node, "pos", eff)
            _set_points(node, "tanIn", effi)
            _set_points(node, "tanOut", effo)
        for s in src:
            if cmds.objExists(s):
                cmds.delete(s)
    finally:
        cmds.undoInfo(closeChunk=True)


def read_net(node):
    pos = _read_points(node, "pos")
    tin = _read_points(node, "tanIn")
    tout = _read_points(node, "tanOut")
    flat = _read_ints(node, "splines")
    splines, i, slot = [], 0, 0
    while i + 2 <= len(flat):
        closed, n = flat[i], flat[i + 1]
        ids = flat[i + 2:i + 2 + n]
        i += 2 + n
        if len(ids) != n:
            break
        splines.append({"closed": bool(closed), "ids": list(ids),
                        "tin": [list(t) for t in tin[slot:slot + n]],
                        "tout": [list(t) for t in tout[slot:slot + n]]})
        slot += n
    return {"pos": pos, "splines": splines}


def write_net(node, net, rest=False):
    """Write a net back. Points no spline uses are dropped and ids renumbered."""
    used = sorted({i for s in net["splines"] for i in s["ids"]})
    remap = {old: new for new, old in enumerate(used)}
    pos = [net["pos"][i] for i in used]
    flat, tin, tout = [], [], []
    for s in net["splines"]:
        flat += [1 if s["closed"] else 0, len(s["ids"])] + [remap[i] for i in s["ids"]]
        tin += s["tin"]
        tout += s["tout"]
    old_broken = broken_ids(node)
    _set_points(node, "pos", pos)
    _set_points(node, "tanIn", tin)
    _set_points(node, "tanOut", tout)
    _set_splines_attr(node, flat)
    _set_broken(node, [remap[i] for i in old_broken if i in remap])
    if rest:
        _set_points(node, "rest", pos + [t for k in range(len(tin)) for t in (tin[k], tout[k])])
    set_selection(node, [])


def sync_rest(node):
    write_net(node, read_net(node), rest=True)


# ------------------------------------------------------------------ nodes
def nets():
    return cmds.ls(type=TYPE, long=True) or []


def new_net(name="VNcurveNet"):
    load_plugin()
    shp = cmds.createNode(TYPE)
    xf = cmds.listRelatives(shp, parent=True, fullPath=True)[0]
    xf = cmds.rename(xf, name)
    for a in "trs":
        for ax in "xyz":
            cmds.setAttr("%s.%s%s" % (xf, a, ax), lock=True, keyable=False)
    shp = cmds.listRelatives(xf, shapes=True, fullPath=True)[0]
    if cmds.attributeQuery("softReach", node=shp, exists=True):
        cmds.setAttr(shp + ".softReach", 0)   # a moved point changes only its own spline spans
    return shp


def net_of(node):
    """Shape of a net given a net transform or shape, else None."""
    if cmds.nodeType(node) == TYPE:
        return cmds.ls(node, long=True)[0]
    kids = cmds.listRelatives(node, shapes=True, type=TYPE, fullPath=True) or []
    return kids[0] if kids else None


def selected_nets():
    out = []
    for s in cmds.ls(sl=True, long=True) or []:
        n = net_of(s)
        if n and n not in out:
            out.append(n)
    return out


def _is_mesh(node):
    return cmds.nodeType(node) == "mesh" or bool(cmds.listRelatives(node, shapes=True, type="mesh", fullPath=True))


# ------------------------------------------------------------------ tangent helpers
def _sub(a, b):
    return [a[k] - b[k] for k in range(3)]


def _add(a, b):
    return [a[k] + b[k] for k in range(3)]


def _mid(a, b, t):
    return [a[k] + (b[k] - a[k]) * t for k in range(3)]


def smooth_spline(net, si, only_corners=False):
    """Catmull-Rom like tangents for one spline (handle = (next - prev) / 6)."""
    s = net["splines"][si]
    pts = [net["pos"][i] for i in s["ids"]]
    n = len(pts)
    if n < 2:
        return
    for i in range(n):
        if only_corners:
            d = _sub(s["tout"][i], pts[i])
            if sum(c * c for c in d) > 1e-10:
                continue
        if s["closed"]:
            prev, nxt = pts[(i - 1) % n], pts[(i + 1) % n]
            d = [(nxt[k] - prev[k]) / 6.0 for k in range(3)]
        elif i == 0:
            d = [(pts[1][k] - pts[0][k]) / 3.0 for k in range(3)]
        elif i == n - 1:
            d = [(pts[n - 1][k] - pts[n - 2][k]) / 3.0 for k in range(3)]
        else:
            d = [(pts[i + 1][k] - pts[i - 1][k]) / 6.0 for k in range(3)]
        s["tout"][i] = _add(pts[i], d)
        s["tin"][i] = _sub(pts[i], d)


# ------------------------------------------------------------------ builders
def create_net(points_list, closed=True, name="VNcurveNet", smooth=True):
    """A net from one or more point lists (each list becomes one spline)."""
    node = new_net(name)
    net = {"pos": [], "splines": []}
    for pts in points_list:
        base = len(net["pos"])
        net["pos"] += [list(p) for p in pts]
        ids = list(range(base, base + len(pts)))
        net["splines"].append({"closed": closed, "ids": ids, "tin": [list(p) for p in pts], "tout": [list(p) for p in pts]})
        if smooth:
            smooth_spline(net, len(net["splines"]) - 1)
    write_net(node, net, rest=True)
    return node


def _surface_projector(mesh):
    """Closest-point-on-mesh function (world space) for any polygon mesh, e.g. a character."""
    import maya.api.OpenMaya as om
    sel = om.MSelectionList()
    sel.add(mesh)
    dag = sel.getDagPath(0)
    dag.extendToShape()
    fn = om.MFnMesh(dag)

    def proj(p):
        q = fn.getClosestPoint(om.MPoint(p[0], p[1], p[2]), om.MSpace.kWorld)[0]
        return [q.x, q.y, q.z]
    return proj


def grid_net(mesh=None, radius=None, center=None, divisions=4, mid=None, name="VNcurveNet"):
    """A cube-sphere grid: each cube face is divisions x divisions cells, wrapped around the object.
    Grid lines that cross share one point (junction); the 12 cube edges are splines too.
    With a mesh (any shape: sphere, character...) the grid is wrapped onto an ellipsoid fitted to the
    mesh bounds and every point is then snapped to the closest point on the surface."""
    import math
    load_plugin()
    radii = None
    proj = None
    if mesh is not None:
        bb = cmds.exactWorldBoundingBox(mesh)
        center = center or [(bb[i] + bb[i + 3]) / 2.0 for i in range(3)]
        radii = [max((bb[i + 3] - bb[i]) / 2.0 * 1.01, 1e-4) for i in range(3)]
        if radius:
            radii = [radius] * 3
        proj = _surface_projector(mesh)
        if mid is None:
            mid = 2          # extra points per span so the curves follow the surface
    center = center or [0.0, 0.0, 0.0]
    radius = radius or 3.0
    mid = mid or 0
    steps = [-1.0 + 2.0 * k / divisions for k in range(divisions + 1)]

    def world(p):
        l = math.sqrt(sum(c * c for c in p))
        if radii is not None:
            w = [center[k] + radii[k] * p[k] / l for k in range(3)]
            return proj(w)
        return [center[k] + radius * p[k] / l for k in range(3)]

    net = {"pos": [], "splines": []}
    keys = {}

    def point(p):
        k = tuple(int(round((c + 1.0) * divisions / 2.0)) for c in p)
        if k not in keys:
            keys[k] = len(net["pos"])
            net["pos"].append(world(p))
        return keys[k]

    def add_spline(cube_pts, closed):
        ids = []
        for i, p in enumerate(cube_pts):
            ids.append(point(p))
            if mid > 0 and (closed or i + 1 < len(cube_pts)):
                q = cube_pts[(i + 1) % len(cube_pts)]
                for m in range(1, mid + 1):
                    net["pos"].append(world(_mid(p, q, m / float(mid + 1))))
                    ids.append(len(net["pos"]) - 1)
        net["splines"].append({"closed": closed, "ids": ids, "tin": [], "tout": []})
        s = net["splines"][-1]
        s["tin"] = [list(net["pos"][i]) for i in ids]
        s["tout"] = [list(net["pos"][i]) for i in ids]
        smooth_spline(net, len(net["splines"]) - 1)

    n = divisions
    peri = [(steps[i], -1.0) for i in range(n)] + [(1.0, steps[i]) for i in range(n)] \
        + [(steps[n - i], 1.0) for i in range(n)] + [(-1.0, steps[n - i]) for i in range(n)]
    for axis in range(3):
        for c in steps[1:-1]:                      # interior lines (the border lines are the cube edges)
            pts = []
            for (u, v) in peri:
                p = [0.0, 0.0, 0.0]
                p[axis], p[(axis + 1) % 3], p[(axis + 2) % 3] = c, u, v
                pts.append(p)
            add_spline(pts, True)
    for axis in range(3):                          # the 12 cube edges
        for s1 in (-1.0, 1.0):
            for s2 in (-1.0, 1.0):
                pts = []
                for c in steps:
                    p = [0.0, 0.0, 0.0]
                    p[axis], p[(axis + 1) % 3], p[(axis + 2) % 3] = c, s1, s2
                    pts.append(p)
                add_spline(pts, False)
    node = new_net(name)
    write_net(node, net, rest=True)
    return node


# ------------------------------------------------------------------ editing
def net_commit(node, pos, tin, tout):
    """Called by the edit tool at the end of a drag: one undoable step."""
    n = max(len(pos) // 3, 0)
    cmds.undoInfo(openChunk=True, chunkName="curveNetMove")
    try:
        _set_points(node, "pos", [pos[i * 3:i * 3 + 3] for i in range(n)])
        m = len(tin) // 3
        _set_points(node, "tanIn", [tin[i * 3:i * 3 + 3] for i in range(m)])
        _set_points(node, "tanOut", [tout[i * 3:i * 3 + 3] for i in range(m)])
    finally:
        cmds.undoInfo(closeChunk=True)


def _selected_codes(node):
    return _read_ints(node, "selectedPoints")


def selected_anchor_ids(node):
    return sorted({c // 3 for c in _selected_codes(node) if c % 3 == 0})


def net_delete_selected():
    cmds.undoInfo(openChunk=True, chunkName="curveNetDelete")
    try:
        for node in nets():
            ids = set(selected_anchor_ids(node))
            if not ids:
                continue
            net = read_net(node)
            keep = []
            for s in net["splines"]:
                idx = [k for k, i in enumerate(s["ids"]) if i not in ids]
                if len(idx) < 2:
                    continue
                s2 = {"closed": s["closed"] and len(idx) >= 3, "ids": [s["ids"][k] for k in idx],
                      "tin": [s["tin"][k] for k in idx], "tout": [s["tout"][k] for k in idx]}
                keep.append(s2)
            net["splines"] = keep
            write_net(node, net)
    finally:
        cmds.undoInfo(closeChunk=True)


def merge_points(node, keep, drop_ids):
    """Make every spline vertex that uses a point in drop_ids use point 'keep' instead."""
    net = read_net(node)
    drop = set(drop_ids) - {keep}
    changed = 0
    for s in net["splines"]:
        for k, i in enumerate(s["ids"]):
            if i in drop:
                s["ids"][k] = keep
                shift = _sub(net["pos"][keep], net["pos"][i])
                s["tin"][k] = _add(s["tin"][k], shift)
                s["tout"][k] = _add(s["tout"][k], shift)
                changed += 1
    write_net(node, net)
    return changed


def merge_selected():
    """Merge the selected points into the first one: a shared junction."""
    cmds.undoInfo(openChunk=True, chunkName="curveNetMerge")
    try:
        total = 0
        for node in nets():
            ids = selected_anchor_ids(node)
            if len(ids) >= 2:
                total += merge_points(node, ids[0], ids[1:])
        if not total:
            cmds.warning("Select two or more points with the Edit Points tool first.")
        return total
    finally:
        cmds.undoInfo(closeChunk=True)


def smooth_all(node=None):
    for n in ([node] if node else selected_nets()):
        net = read_net(n)
        for si in range(len(net["splines"])):
            smooth_spline(net, si)
        write_net(n, net)


# ------------------------------------------------------------------ tools
def edit_tool():
    load_plugin()
    if not cmds.contextInfo(EDIT_CTX, exists=True):
        cmds.curveNetEditCtx(EDIT_CTX)
    cmds.setToolTo(EDIT_CTX)


# pen: builds the last spline of the current net while you click
_pen = {"node": None, "start": None}


def _pen_net():
    n = _pen["node"]
    if n and cmds.objExists(n):
        return n
    _pen["node"] = None
    return None


def pen_add(pos, tan_out, has_tangents):
    cmds.undoInfo(openChunk=True, chunkName="curveNetPenAdd")
    try:
        node = _pen_net()
        if node is None:
            existing = selected_nets() or nets()
            node = existing[0] if existing else new_net("VNcurveNet")
            net = read_net(node)
            net["splines"].append({"closed": False, "ids": [], "tin": [], "tout": []})
            _pen["node"], _pen["start"] = node, len(net["pos"])
        else:
            net = read_net(node)
        p = list(pos)
        net["pos"].append(p)
        s = net["splines"][-1]
        s["ids"].append(len(net["pos"]) - 1)
        if has_tangents:
            out = list(tan_out)
            s["tout"].append(out)
            s["tin"].append([2 * p[k] - out[k] for k in range(3)])
        else:
            s["tin"].append(list(p))
            s["tout"].append(list(p))
        _write_keep_ids(node, net)
    finally:
        cmds.undoInfo(closeChunk=True)


def _write_keep_ids(node, net):
    """write_net renumbers points; the pen only appends, so ids stay contiguous."""
    write_net(node, net)


def pen_finish(closed):
    cmds.undoInfo(openChunk=True, chunkName="curveNetPenFinish")
    try:
        node = _pen_net()
        if node:
            net = read_net(node)
            s = net["splines"][-1] if net["splines"] else None
            if s is not None and len(s["ids"]) < 2:
                net["splines"].pop()
            elif s is not None:
                s["closed"] = bool(closed and len(s["ids"]) >= 3)
                smooth_spline(net, len(net["splines"]) - 1, only_corners=True)   # plain clicks become smooth
            write_net(node, net, rest=True)
            xf = cmds.listRelatives(node, parent=True, fullPath=True)[0]
            cmds.select(xf, replace=True)
        _pen["node"] = None
    finally:
        cmds.undoInfo(closeChunk=True)


def pen_remove_last():
    node = _pen_net()
    if not node:
        return
    cmds.undoInfo(openChunk=True, chunkName="curveNetPenRemove")
    try:
        net = read_net(node)
        s = net["splines"][-1]
        if len(s["ids"]) > 1:
            s["ids"].pop(); s["tin"].pop(); s["tout"].pop()
            write_net(node, net)
        else:
            net["splines"].pop()
            write_net(node, net)
            _pen["node"] = None
    finally:
        cmds.undoInfo(closeChunk=True)


def pen_cancel():
    node = _pen_net()
    if node:
        net = read_net(node)
        if net["splines"]:
            net["splines"].pop()
        write_net(node, net)
    _pen["node"] = None


# ------------------------------------------------------------------ binding
def bind(mesh=None, node=None, name="curveNetDeformer1"):
    """Add a curveNet deformer on a mesh driven by every spline of a net (selection if omitted)."""
    load_plugin()
    if mesh is None or node is None:
        meshes = [s for s in (cmds.ls(sl=True, long=True) or []) if _is_mesh(s)]
        mesh = mesh or (meshes[0] if meshes else None)
        node = node or (selected_nets() or [None])[0]
    if not mesh or not node:
        cmds.error("Select a mesh and a curveNet network.")
    node = net_of(node)
    sync_rest(node)
    dfm = cmds.deformer(mesh, type="curveNetDeformer", name=name)[0]
    connect(dfm, node)
    return dfm


def connect(deformer, node):
    node = net_of(node)
    used = cmds.getAttr(deformer + ".restCurve", multiIndices=True) or []
    base = (max(used) + 1) if used else 0
    n = len(read_net(node)["splines"])
    for k in range(n):
        cmds.connectAttr("%s.outRestPoints[%d]" % (node, k), "%s.restCurve[%d]" % (deformer, base + k), force=True)
        cmds.connectAttr("%s.outPoints[%d]" % (node, k), "%s.driverCurve[%d]" % (deformer, base + k), force=True)
    return n


def rebind(deformer):
    """Take the current pose of the network and mesh as the new rest pose."""
    for k in cmds.getAttr(deformer + ".driverCurve", multiIndices=True) or []:
        src = cmds.listConnections("%s.driverCurve[%d]" % (deformer, k), source=True, destination=False, shapes=True) or []
        if src and cmds.nodeType(src[0]) == TYPE:
            sync_rest(cmds.ls(src[0], long=True)[0])
    cmds.setAttr(deformer + ".rebind", cmds.getAttr(deformer + ".rebind") + 1)


_AUTO_JOB = {"id": None}
_SELECT_CTXS = ("selectSuperContext", "moveSuperContext", "RotateSuperContext", "scaleSuperContext", "manipMoveContext")


def _is_net(n):
    shapes = cmds.listRelatives(n, shapes=True, fullPath=True) or [n]
    return any(cmds.nodeType(x) == "curveNetShape" for x in shapes)


def _auto_edit_cb():
    """Edit Points is the default: it is active whenever a curveNet exists and nothing
    other than curveNet is selected (so clicking a point just works). Selecting a
    normal object hands the tool back to Maya's Select/Move."""
    try:
        cur = cmds.currentCtx()
        if cur == EDIT_CTX or cur not in _SELECT_CTXS:
            return
        if not cmds.ls(type="curveNetShape"):
            return
        sel = cmds.ls(sl=True, long=True) or []
        if all(_is_net(n) for n in sel):
            cmds.evalDeferred(edit_tool)
    except Exception:
        pass


def auto_edit_install():
    if _AUTO_JOB["id"] is not None and cmds.scriptJob(exists=_AUTO_JOB["id"]):
        return
    _AUTO_JOB["id"] = cmds.scriptJob(event=["SelectionChanged", _auto_edit_cb], protected=True)
    cmds.scriptJob(event=["PostToolChanged", _auto_edit_cb], protected=True)
    cmds.scriptJob(event=["SceneOpened", _auto_edit_cb], protected=True)


auto_edit_install()
