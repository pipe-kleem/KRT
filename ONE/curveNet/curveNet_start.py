"""curveNet loader. In a freshly started Maya run:
    exec(open(r"C:/Pipeline/KRT/ONE/curveNet/curveNet_start.py").read())
Uses the newest plug-ins/<timestamp>/curveNet.mll and loads scripts/icons straight from source/maya (no deploy step).
"""
import os, sys, glob, importlib
import maya.cmds as cmds

_root = r"C:/Pipeline/KRT/ONE/curveNet"
_cands = sorted(glob.glob(_root + "/plug-ins/*/curveNet.mll"), key=lambda f: os.path.basename(os.path.dirname(f)))
_mll = (_cands[-1] if _cands else _root + "/plug-ins/curveNet.mll").replace("\\", "/")
_scripts = _root + "/source/maya/scripts"
_icons = _root + "/source/maya/icons"

if _icons not in os.environ.get("XBMLANGPATH", ""):
    os.environ["XBMLANGPATH"] = _icons + os.pathsep + os.environ.get("XBMLANGPATH", "")

def _our_nodes():
    found = []
    for t in ("curveNetShape", "curveNetDeformer", "curveNetProfile", "curveNetHandle"):
        try:
            found += cmds.ls(type=t) or []
        except Exception:
            pass
    return found

if cmds.pluginInfo("curveNet", q=True, loaded=True):
    _cur = cmds.pluginInfo("curveNet", q=True, path=True).replace("\\", "/")
    if _cur.lower() != _mll.lower():
        _ours = _our_nodes()
        _tmp = None
        if _ours:
            # Scene has curveNet nodes: park the scene in a temp file (your own scene file is never touched),
            # open an empty scene, swap the plugin, then bring the scene back on the new plugin.
            import tempfile, time
            _orig = cmds.file(q=True, sceneName=True) or ""
            _tmp = os.path.join(tempfile.gettempdir(), "curveNet_swap_%d.ma" % int(time.time())).replace("\\", "/")
            try:
                cmds.setToolTo("selectSuperContext")
            except Exception:
                pass
            cmds.file(rename=_tmp)
            cmds.file(save=True, type="mayaAscii")
            print("curveNet: scene parked in " + _tmp + " while the plugin updates")
            cmds.file(new=True, force=True)
        try:
            cmds.setToolTo("selectSuperContext")
            for _c in ("curveNetEditCtx1", "curveNetEditCtx"):
                if cmds.contextInfo(_c, exists=True):
                    cmds.deleteUI(_c, toolContext=True)
        except Exception:
            pass
        cmds.flushUndo()
        cmds.refresh(force=True)
        cmds.unloadPlugin("curveNet")
        cmds.loadPlugin(_mll)
        print("curveNet plugin updated in place.")
        if _tmp:
            if _scripts not in sys.path:
                sys.path.insert(0, _scripts)
            import curvenet_net
            importlib.reload(curvenet_net)
            cmds.file(_tmp, open=True, force=True)
            if _orig:
                cmds.file(rename=_orig)       # Ctrl+S saves to your original file; nothing was overwritten
            cmds.file(modified=True)
            print("curveNet: scene restored on the new plugin (not saved: use Ctrl+S when you are happy).")
else:
    cmds.loadPlugin(_mll)
if _scripts not in sys.path:
    sys.path.insert(0, _scripts)
import curvenet_net
importlib.reload(curvenet_net)
import curvenet_pose
importlib.reload(curvenet_pose)
import curvenet_tools
importlib.reload(curvenet_tools)
curvenet_tools.install_menu()
print("curveNet ready (" + os.path.basename(os.path.dirname(_mll)) + "): use the Curvenet menu")
