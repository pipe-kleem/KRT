"""curveNet2: single-node curve networks.

One curveNetShape node holds a whole network: points (anchors), splines as lists of point
indices (a point used by several splines is a shared junction) and a Bezier tangent pair per
spline vertex. Splines are outputs of the node and feed the deformer.

    import curvenet_net as cn
    cn.grid_net("ball")                 # a cube-sphere grid on a sphere
    cn.edit_tool()                      # select / move points (like CVs)
"""
import maya.cmds as cmds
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


def grid_net(mesh=None, radius=None, center=None, divisions=4, mid=0, name="VNcurveNet"):
    """A cube-sphere grid: each cube face is divisions x divisions cells, wrapped onto the sphere.
    Grid lines that cross share one point (junction); the 12 cube edges are splines too."""
    import math
    load_plugin()
    if mesh is not None:
        bb = cmds.exactWorldBoundingBox(mesh)
        center = center or [(bb[i] + bb[i + 3]) / 2.0 for i in range(3)]
        radius = radius or max(bb[i + 3] - bb[i] for i in range(3)) / 2.0 * 1.01
    center = center or [0.0, 0.0, 0.0]
    radius = radius or 3.0
    steps = [-1.0 + 2.0 * k / divisions for k in range(divisions + 1)]

    def world(p):
        l = math.sqrt(sum(c * c for c in p))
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
