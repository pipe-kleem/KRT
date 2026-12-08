"""curveNet loader. In a freshly started Maya run:
    exec(open(r"C:/Pipeline/KRT/ONE/curveNet/curveNet_start.py").read())
"""
import os, sys, importlib
import maya.cmds as cmds

_root = r"C:/Pipeline/KRT/ONE/curveNet"
_mll = _root + "/plug-ins/curveNet.mll"
_scripts = _root + "/scripts"
_icons = _root + "/icons"

if _icons not in os.environ.get("XBMLANGPATH", ""):
    os.environ["XBMLANGPATH"] = _icons + os.pathsep + os.environ.get("XBMLANGPATH", "")

if cmds.pluginInfo("curveNet", q=True, loaded=True):
    _cur = cmds.pluginInfo("curveNet", q=True, path=True).replace("\\", "/")
    if _cur.lower() != _mll.lower():
        cmds.warning("A different curveNet build is loaded (%s). Restart Maya, then run this again." % _cur)
        raise RuntimeError("Wrong curveNet build loaded - restart Maya")
else:
    cmds.loadPlugin(_mll)
if _scripts not in sys.path:
    sys.path.insert(0, _scripts)
import curvenet_net
importlib.reload(curvenet_net)
import curvenet_tools
importlib.reload(curvenet_tools)
curvenet_tools.install_menu()
print("curveNet ready: use the Curvenet menu")
