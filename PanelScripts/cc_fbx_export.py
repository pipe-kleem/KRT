"""CC project -> QC video review -> FBX, through Character Creator, started by KRT.

Flow: start CC (hidden behind), render the temporary QC videos, the artist reviews them in a small QC window
(like the Blender wrinkle review), and only on OK is the FBX exported. CC is then closed and the temporary
videos are deleted. If this PC has no Character Creator, the same job can be requested from another online KRT
user (a shared request folder next to the chat files). The CC project is only loaded, never saved.
"""
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid

TOOL_DIR = os.environ.get("KRT_CC_EXPORTER_TOOL", r"C:\Pipeline\CCExporterTool")
QUEUE_DIR = os.environ.get("KRT_CC_QUEUE", os.path.join(os.path.expanduser("~"), "Documents", "maya", "KRT", "cc_queue"))
FORBIDDEN = ("kl_assets", "publish")
VERSION = "2026-12-24-c"      # print KRT.PanelScripts.cc_fbx_export.VERSION to check which copy Maya loaded
QC_MODES = ("Off", "Male", "Female", "Both")
CC_GLOBS = (r"C:\Program Files\Reallusion\Character Creator *\Bin64\CharacterCreator.exe",)


class Job(object):
    def __init__(self):
        self.status = "starting"
        self.phase = "starting"        # starting | qc | qc_ready | exporting | done | failed | rejected
        self.done = False
        self.error = ""
        self.fbx = ""
        self.videos = []
        self.decision = None           # set by the QC window: "ok" / "reject"
        self.t0 = time.time()
        self.t_fbx = 0.0
        self.t_video = 0.0
        self.remote_user = ""
        self.qc_mode = "Both"
        self.pct_lo, self.pct_hi, self.pct_exp, self.pct_t0 = 0, 0, 1.0, time.time()   # current step (CC PC's own clock only)
        self.pct_remote = 0            # percent reported by the CC PC (requesting side)


def _step(job, lo, hi, expect):
    """A real step boundary reached on the PC that runs CC: the bar jumps to `lo` and then eases toward `hi`
    while the step runs (that easing uses only the CC PC's own stopwatch)."""
    job.pct_lo, job.pct_hi, job.pct_exp, job.pct_t0 = lo, hi, float(expect), time.time()


def progress(job):
    """Percent done 0-100. Requesting PC: exactly what the CC PC reported (no clocks compared between PCs).
    CC PC: the finished steps + the running step eased on its own stopwatch."""
    if job.remote_user:
        return 100 if job.done else int(job.pct_remote)
    if job.done or job.phase in ("done", "failed", "rejected"):
        return 100
    f = min(0.98, (time.time() - job.pct_t0) / job.pct_exp)
    return int(job.pct_lo + (job.pct_hi - job.pct_lo) * f)


# ---------------------------------------------------------------- availability
def local_available():
    """Character Creator AND the exporter tool are on this PC."""
    return bool(glob.glob(CC_GLOBS[0])) and os.path.isfile(os.path.join(TOOL_DIR, "maya_cc_export.py"))


def available():
    return os.path.isfile(os.path.join(TOOL_DIR, "maya_cc_export.py"))


def _tool():
    os.environ["CC_FBX_QUEUE"] = QUEUE_DIR          # inherited by the CC we start -> its listener uses the same queue
    if TOOL_DIR not in sys.path:
        sys.path.insert(0, TOOL_DIR)
    import maya_cc_export
    maya_cc_export.QUEUE_DIR = QUEUE_DIR
    return maya_cc_export


def _send(payload, timeout):
    jid = uuid.uuid4().hex[:8]
    job = os.path.join(QUEUE_DIR, jid + ".job.json")
    res = os.path.join(QUEUE_DIR, jid + ".result.json")
    with open(job + ".tmp", "w") as f:
        json.dump(payload, f)
    os.replace(job + ".tmp", job)
    try:
        t0 = time.time()
        while time.time() - t0 < timeout:
            if os.path.isfile(res):
                with open(res) as f:
                    r = json.load(f)
                os.remove(res)
                if r.get("status") != "ok":
                    raise RuntimeError(r.get("message") or "CC export failed")
                return r.get("fbx", "")
            time.sleep(1.0)
        raise RuntimeError("Timed out waiting for Character Creator.")
    finally:
        if os.path.isfile(job):
            os.remove(job)


def _cc_running():
    try:
        out = subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq CharacterCreator.exe", "/NH"],
                                      creationflags=0x08000000).decode("mbcs", "ignore")
        return "CharacterCreator.exe" in out
    except Exception:
        return False


def _quit_cc(cc_file):
    """Close Character Creator without a save prompt: CC re-loads the project (clean state), then gets a normal window close."""
    try:
        _send({"kind": "quit", "cc_file": cc_file, "out_fbx": "x"}, 180)
    except Exception:
        pass
    try:
        subprocess.call(["taskkill", "/IM", "CharacterCreator.exe"], creationflags=0x08000000,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)     # no /F: a normal close request
    except Exception:
        pass
    t0 = time.time()
    while time.time() - t0 < 15 and _cc_running():
        time.sleep(1.0)
    if _cc_running():
        # Still open = CC is showing a question box ("Rendering will now stop... save?", "Unsaved project data...").
        # Everything in this CC session is disposable (the QC render is temporary, the FBX is already written), so end it.
        subprocess.call(["taskkill", "/F", "/IM", "CharacterCreator.exe"], creationflags=0x08000000,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        t0 = time.time()
        while time.time() - t0 < 15 and _cc_running():
            time.sleep(1.0)


def _clear_cc_recovery():
    """CC keeps crash-recovery data in %TEMP%\\Restore; if it is left from an unclean exit, the next CC start shows
    'Unsaved project data found...'. Only done while CC is NOT running. (Local temp folder, not a server file.)"""
    try:
        if not _cc_running():
            shutil.rmtree(os.path.join(os.environ.get("TEMP", ""), "Restore"), ignore_errors=True)
    except Exception:
        pass


def _cleanup_tmp(tmp_dir):
    try:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    except Exception:
        pass


# ---------------------------------------------------------------- the worker (runs on the PC that has CC)
def _run(job, cc_file, out_dir, name, qc_mode, level=2):
    tmp_dir = os.path.join(out_dir, "_qc_tmp")
    cc_started = False
    try:
        m = _tool()
        os.makedirs(QUEUE_DIR, exist_ok=True)
        job.phase, job.status = "starting", "Starting Character Creator..."
        _step(job, 0, 8, 60)
        _clear_cc_recovery()
        m.ensure_cc()
        cc_started = True
        if qc_mode != "Off":
            motions = {"Male": ["M"], "Female": ["F"], "Both": ["M", "F"]}[qc_mode]
            n = len(motions)
            t = time.time()
            job.videos = []
            for k, mo in enumerate(motions):               # one CC job per video = a real milestone after each render
                lo = 8 + 50.0 * k / n
                job.phase, job.status = "qc", "Rendering QC video %d/%d (%s)..." % (k + 1, n, "Male" if mo == "M" else "Female")
                _step(job, lo, lo + 50.0 / n, 135)
                r = _send({"kind": "qc_video", "cc_file": cc_file, "out_dir": tmp_dir, "name": name,
                           "motions": [mo], "out_fbx": "x", "target": "maya"}, 3600)
                job.videos += [v for v in r.split("|") if v]
            job.t_video = time.time() - t
            _step(job, 60, 60, 1)
            job.phase, job.status = "qc_ready", "QC ready - waiting for your OK"
            t_wait = time.time()
            while job.decision is None and time.time() - t_wait < 3600:
                time.sleep(0.5)
            if job.decision != "ok":
                job.phase, job.status = "rejected", "QC rejected - nothing exported"
                return
        job.phase, job.status = "exporting", "Exporting FBX in Character Creator..."
        _step(job, 62, 98, 120)
        t = time.time()
        job.fbx = _send({"cc_file": cc_file, "out_fbx": os.path.join(out_dir, name + ".fbx"), "target": "maya", "level": int(level)}, 1800)
        job.t_fbx = time.time() - t
        job.phase, job.status = "done", "Done"
    except Exception as e:
        job.error = str(e)
        job.phase, job.status = "failed", "Failed: " + str(e)
    finally:
        if cc_started:
            job.status += "  (closing Character Creator...)"
            _quit_cc(cc_file)
            job.status = job.status.replace("  (closing Character Creator...)", "")
            _clear_cc_recovery()
        job.videos_deleted = True
        _cleanup_tmp(tmp_dir)           # the QC renders are temporary
        job.done = True


def _check(cc_file, out_dir, name):
    cc_file = os.path.abspath(cc_file or "")
    out_dir = os.path.abspath(out_dir or "")
    if not os.path.isfile(cc_file):
        raise ValueError("CC project not found: " + cc_file)
    if not out_dir or not name:
        raise ValueError("Output folder / name is empty.")
    for bad in FORBIDDEN:
        if bad in out_dir.lower():
            raise ValueError("Output folder must not be a publish / server asset path: " + out_dir)
    return cc_file, out_dir


def start(cc_file, out_dir, name, qc_mode="Both", level=2):
    """Run on THIS PC (needs CC). Returns a Job to poll."""
    if not local_available():
        raise ValueError("Character Creator / the exporter tool is not installed on this PC.")
    cc_file, out_dir = _check(cc_file, out_dir, name)
    job = Job()
    job.qc_mode = qc_mode
    threading.Thread(target=_run, args=(job, cc_file, out_dir, name, qc_mode, level), daemon=True).start()
    return job


# ---------------------------------------------------------------- ask another KRT user (shared request folder)
def _req_root():
    from ..utils import krt_chat
    return os.path.join(krt_chat.CHAT_DIR, "cc_requests")


def _user_dir(user):
    return os.path.join(_req_root(), hashlib.sha256(user.encode("utf-8")).hexdigest()[:20])


def _write_json(path, data):
    """Write on the shared drive. The other PC polls these files, so a replace can hit 'Access is denied' while it is
    reading: retry a few times, then fall back to a plain overwrite. Never raises (a failed write is retried next tick)."""
    payload = json.dumps(data)
    for i in range(6):
        try:
            tmp = path + ".tmp"
            with open(tmp, "w") as f:
                f.write(payload)
            os.replace(tmp, path)
            return True
        except Exception:
            time.sleep(0.2 * (i + 1))
    try:
        with open(path, "w") as f:
            f.write(payload)
        return True
    except Exception:
        return False


def _read_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return None


def start_remote(target_user, me, cc_file, out_dir, name, qc_mode="Both", level=2):
    """Ask target_user's PC to do the export. out_dir must be a path that PC can write and this PC can read."""
    cc_file, out_dir = _check(cc_file, out_dir, name)
    d = _user_dir(target_user)
    os.makedirs(d, exist_ok=True)
    rid = uuid.uuid4().hex[:8]
    _write_json(os.path.join(d, rid + ".req.json"),
                {"id": rid, "from": me, "cc_file": cc_file, "out_dir": out_dir, "name": name, "qc": qc_mode, "level": int(level), "t": time.time()})
    job = Job()
    job.remote_user = target_user
    job.qc_mode = qc_mode
    job.phase, job.status = "starting", "Waiting for %s to accept..." % target_user
    state_p = os.path.join(d, rid + ".state.json")
    dec_p = os.path.join(d, rid + ".decision.json")

    def _watch():
        sent = False
        last_ts, last_change = None, time.time()
        try:
            while True:
                st = _read_json(state_p)
                if st:
                    if st.get("ts") != last_ts:
                        last_ts, last_change = st.get("ts"), time.time()
                    job.phase = st.get("phase", job.phase)
                    job.status = ("[%s] " % target_user) + st.get("status", "")
                    job.videos = st.get("videos", [])
                    job.fbx = st.get("fbx", "")
                    job.error = st.get("error", "")
                    job.t_fbx = st.get("t_fbx", 0)
                    job.t_video = st.get("t_video", 0)
                    job.pct_remote = st.get("pct", job.pct_remote)
                    if st.get("done"):
                        break
                    if job.fbx and job.phase == "done":
                        break
                    if st.get("ts") is not None and time.time() - last_change > 900 and job.phase != "qc_ready":   # only PCs that send a heartbeat can be "lost"
                        job.error, job.phase = "Lost contact with %s (no update for 15 minutes). Check that PC." % target_user, "failed"
                        break
                if job.decision and not sent:
                    _write_json(dec_p, {"decision": job.decision})
                    sent = True
                if time.time() - job.t0 > 3 * 3600:
                    job.error, job.phase = "No answer from " + target_user, "failed"
                    break
                time.sleep(1.0)
        finally:
            job.done = True
            for suffix in (".req.json", ".state.json", ".decision.json"):
                try:
                    os.remove(os.path.join(d, rid + suffix))
                except Exception:
                    pass
    threading.Thread(target=_watch, daemon=True).start()
    return job


def pending_requests(me):
    """Requests addressed to me that nobody has answered yet."""
    d = _user_dir(me)
    out = []
    try:
        for fn in sorted(os.listdir(d)):
            if fn.endswith(".req.json"):
                r = _read_json(os.path.join(d, fn))
                if r and not os.path.isfile(os.path.join(d, r["id"] + ".state.json")):
                    out.append(r)
    except Exception:
        pass
    return out


def decline_request(me, req):
    _write_json(os.path.join(_user_dir(me), req["id"] + ".state.json"),
                {"phase": "failed", "status": "Declined", "error": "%s declined the request." % me, "done": True})


def accept_request(me, req):
    """I have CC: do the job for req['from'] and mirror its state into the shared folder."""
    d = _user_dir(me)
    state_p = os.path.join(d, req["id"] + ".state.json")
    dec_p = os.path.join(d, req["id"] + ".decision.json")
    job = start(req["cc_file"], req["out_dir"], req["name"], req.get("qc", "Both"), int(req.get("level", 2)))

    def _mirror():
        while True:
            dec = _read_json(dec_p)
            if dec and job.decision is None:
                job.decision = dec.get("decision")
            st = {"phase": job.phase, "status": job.status, "videos": job.videos, "fbx": job.fbx,
                  "error": job.error, "t_fbx": job.t_fbx, "t_video": job.t_video, "done": job.done,
                  "pct": progress(job)}
            if job.done:
                for _ in range(5):                 # the final state is what releases the other PC: make sure it lands
                    st["ts"] = time.time()
                    if _write_json(state_p, st):
                        break
                    time.sleep(1.0)
                break
            st["ts"] = time.time()
            _write_json(state_p, st)
            time.sleep(1.0)
    threading.Thread(target=_mirror, daemon=True).start()
    return job
