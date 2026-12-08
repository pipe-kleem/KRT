"""Detect file paths that belong to ANOTHER asset (e.g. a skin / ABC / guide copied from suhotra_a into tracker_a).

Asset folders and files follow the pattern  <name>_<letter>  (tracker_a, kva_a ...), either as a folder in the
path (.../all_Rigs/tracker_a/..., .../characters/tracker_a/publish/...) or as the start of the file name
(KL_tracker_a_workfileMaster_model_v14.blend, tracker_a_Rig_v017.json).
"""
import os
import re

_SEG = re.compile(r"^[A-Za-z0-9]+(?:_[A-Za-z0-9]+)*_[A-Za-z]$")
_FILE = re.compile(r"^([A-Za-z0-9]+(?:_[A-Za-z0-9]+)*?_[a-z])_(?=workfile|rig|model|guide|skin|shape|cc|abc|publish|v\d)", re.I)
_NAME = re.compile(r"^([A-Za-z0-9]+(?:_[A-Za-z0-9]+)*?_[a-z])(?:_|$)", re.I)


def assets_in_path(path):
    """Lower-case asset names found in a path (folder segments + file name prefix)."""
    p = (path or "").replace("\\", "/").strip()
    found = set()
    parts = [s for s in p.split("/") if s]
    for seg in parts[:-1]:
        if _SEG.match(seg):
            found.add(seg.lower())
    if parts:
        base = os.path.splitext(parts[-1])[0]
        if base[:3].upper() == "KL_":
            base = base[3:]
        m = _FILE.match(base)
        if m:
            found.add(m.group(1).lower())
        elif _SEG.match(os.path.splitext(parts[-1])[0]):
            found.add(os.path.splitext(parts[-1])[0].lower())
    return found


def current_asset(rig_root, rig_name=""):
    """The asset this rig is for: the Rig Root folder name, else the start of the rig name. None = unknown."""
    root = (rig_root or "").replace("\\", "/").rstrip("/")
    if root:
        seg = root.split("/")[-1]
        if _SEG.match(seg):
            return seg.lower()
    m = _NAME.match((rig_name or "").strip())
    return m.group(1).lower() if m else None


def foreign_assets(path, asset):
    """Assets named in `path` that are not `asset` (empty list = fine / unknown)."""
    if not asset:
        return []
    p = (path or "").strip()
    if not p or "\n" in p or len(p) > 500 or not ("/" in p or "\\" in p):
        return []                       # raw code / not a path
    return sorted(a for a in assets_in_path(p) if a != asset)