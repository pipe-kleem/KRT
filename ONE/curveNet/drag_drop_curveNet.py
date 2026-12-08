"""Drag this file into a Maya viewport to install curveNet.
Loads the plugin and the Curvenet menu, and adds a "curveNet" shelf button
to the current shelf (once).
"""
import os
import maya.cmds as cmds
import maya.mel as mel

_ROOT = os.path.dirname(os.path.abspath(__file__)).replace("\\", "/")
_LOAD = 'exec(open(r"%s/curveNet_start.py").read())' % _ROOT
_LABEL = "curveNet"


def onMayaDroppedPythonFile(*args):
    _install()


def _install():
    exec(open(_ROOT + "/curveNet_start.py").read(), {"__name__": "__main__"})
    if cmds.about(batch=True):
        return
    try:
        shelf = mel.eval("$tmp = $gShelfTopLevel")
        cur = cmds.tabLayout(shelf, q=True, selectTab=True)
        for b in cmds.shelfLayout(cur, q=True, childArray=True) or []:
            if cmds.shelfButton(b, q=True, exists=True) and cmds.shelfButton(b, q=True, label=True) == _LABEL:
                cmds.deleteUI(b)   # replace an older button instead of duplicating
        cmds.shelfButton(parent=cur, label=_LABEL, annotation="Load curveNet (menu + tools)",
                         image=_ROOT + "/icons/curveNetShape_64.png",
                         imageOverlayLabel="", sourceType="python", command=_LOAD)
        print("curveNet installed: menu 'Curvenet' loaded and shelf button added.")
    except Exception as e:
        cmds.warning("curveNet loaded, but the shelf button could not be added: %s" % e)


onMayaDroppedPythonFile()
