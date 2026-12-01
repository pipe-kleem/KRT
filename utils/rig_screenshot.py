"""Automatic viewport screenshot of a rig (used by Publish Krishna for the thumbnail + review file).

Front view, orthographic, shaded with textures, no wireframe, controls (curves) shown. The frame fits the
visible meshes of the *_a_geo group(s) and, optionally, every visible control curve.
Everything it changes (temp camera, viewport display flags, render resolution, selection) is restored.
"""
import os
import glob

try:
    import maya.cmds as cmds
except Exception:
    cmds = None

GEO_PATTERN = "*_a_geo"


def _visible(node):
    return bool(cmds.ls(node, visible=True))


def _geo_transforms():
    groups = cmds.ls(GEO_PATTERN, type="transform", long=True) or []
    if not groups:
        raise RuntimeError("no group matching '%s' in the scene" % GEO_PATTERN)
    shapes = cmds.listRelatives(groups, allDescendents=True, type="mesh", fullPath=True, noIntermediate=True) or []
    shapes = [s for s in shapes if _visible(s)]
    if not shapes:
        raise RuntimeError("no visible meshes under '%s'" % GEO_PATTERN)
    return sorted(set(cmds.listRelatives(shapes, parent=True, fullPath=True) or []))


def _control_transforms():
    shapes = cmds.ls(type="nurbsCurve", long=True, noIntermediate=True) or []
    shapes = [s for s in shapes if _visible(s)]
    return sorted(set(cmds.listRelatives(shapes, parent=True, fullPath=True) or []))


def _model_panel():
    for p in cmds.getPanel(visiblePanels=True) or []:
        if cmds.getPanel(typeOf=p) == "modelPanel":
            return p
    p = cmds.getPanel(type="modelPanel") or []
    if not p:
        raise RuntimeError("no 3D viewport found")
    return p[0]


def take(out_path, width=1920, height=1080, padding=1.12, include_controls=True, show_joints=None):
    """Save the screenshot to out_path (png). Returns out_path, or "" when it could not be made (reason is printed)."""
    if cmds is None:
        return ""
    try:
        nodes = _geo_transforms()
        if include_controls:
            nodes += _control_transforms()
        x0, y0, z0, x1, y1, z1 = cmds.exactWorldBoundingBox(nodes, ignoreInvisible=True)
        panel = _model_panel()
    except Exception as e:
        print("[KRT shot] skipped: %s" % e)
        return ""

    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    w, h, d = x1 - x0, y1 - y0, z1 - z0
    aspect = float(width) / height
    ortho_w = max(w, h * aspect) * padding
    dist = max(w, h, d) * 2.0 + 10.0
    flags = dict(displayAppearance="smoothShaded", displayTextures=True, wireframeOnShaded=False,
                 displayLights="default", useDefaultMaterial=False,
                 polymeshes=True, grid=False, headsUpDisplay=False,
                 manipulators=False, selectionHiliteDisplay=False)
    # Everything that shows controls (curves, surfaces, locators, handles, joints, x-ray...) is left exactly as the
    # artist has it in the viewport, so the picture shows every control that is visible there.
    if show_joints is not None:
        flags["joints"] = show_joints
    editor = cmds.modelPanel(panel, q=True, modelEditor=True)
    old_cam = cmds.modelPanel(panel, q=True, camera=True)
    old_flags = {k: cmds.modelEditor(editor, q=True, **{k: True}) for k in flags}
    old_sel = cmds.ls(selection=True, long=True)
    old_res = (cmds.getAttr("defaultResolution.width"), cmds.getAttr("defaultResolution.height"),
               cmds.getAttr("defaultResolution.deviceAspectRatio"))
    cam, cam_shape = cmds.camera(orthographic=True, name="krt_shot_cam")
    base = os.path.splitext(out_path)[0]
    result = ""
    try:
        cmds.xform(cam, worldSpace=True, translation=(cx, cy, z1 + dist), rotation=(0, 0, 0))   # front view
        cmds.setAttr(cam_shape + ".orthographicWidth", ortho_w)
        cmds.setAttr(cam_shape + ".filmFit", 1)
        cmds.setAttr(cam_shape + ".nearClipPlane", 0.1)
        cmds.setAttr(cam_shape + ".farClipPlane", dist + d + max(w, h) * 2.0 + 1000.0)
        cmds.setAttr("defaultResolution.width", width)
        cmds.setAttr("defaultResolution.height", height)
        cmds.setAttr("defaultResolution.deviceAspectRatio", aspect)
        cmds.select(clear=True)
        cmds.modelPanel(panel, edit=True, camera=cam)
        cmds.modelEditor(editor, edit=True, **flags)
        cmds.setFocus(panel)
        cmds.refresh(force=True)
        for f in glob.glob(base + ".*.png") + glob.glob(base + ".png"):
            try:
                os.remove(f)
            except Exception:
                pass
        made = []
        for off in (False, True):      # on-screen first: it matches the viewport exactly; off-screen as fallback
            try:
                cmds.playblast(frame=[cmds.currentTime(q=True)], format="image", compression="png",
                               filename=base, widthHeight=(width, height), percent=100, showOrnaments=False,
                               viewer=False, forceOverwrite=True, offScreen=off, framePadding=4)
            except Exception as e:
                print("[KRT shot] playblast (offScreen=%s) failed: %s" % (off, e))
            made = sorted(glob.glob(base + ".*.png"), key=os.path.getmtime)
            if made:
                break
        if made:
            if os.path.exists(out_path):
                os.remove(out_path)
            os.replace(made[-1], out_path)
        if os.path.isfile(out_path):
            result = out_path
            print("[KRT shot] saved: " + out_path)
        else:
            print("[KRT shot] playblast wrote no image")
    except Exception as e:
        print("[KRT shot] failed: %s" % e)
    finally:
        try:
            cmds.modelPanel(panel, edit=True, camera=old_cam)
            cmds.modelEditor(editor, edit=True, **old_flags)
            cmds.setAttr("defaultResolution.width", old_res[0])
            cmds.setAttr("defaultResolution.height", old_res[1])
            cmds.setAttr("defaultResolution.deviceAspectRatio", old_res[2])
            if cmds.objExists(cam):
                cmds.delete(cam)
            if old_sel:
                cmds.select(old_sel, replace=True)
        except Exception:
            pass
    return result