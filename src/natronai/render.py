"""Rendering, output verification and optional ProRes muxing.

This Natron build ships openfx-io without FFmpeg (its writers are EXR, OIIO,
PFM and PNG only - there is no WriteFFmpeg node), so the engine always renders
a PNG sequence with a real alpha channel and then hands it to an external
ffmpeg.exe when the job asks for a .mov. See BUILD.md.
"""

import os
import shutil
import subprocess
import sys

from . import compositor, log

# ffmpeg is invoked with an explicit argument list and never through a shell.
PRORES_ARGS = ["-c:v", "prores_ks", "-profile:v", "4444",
               "-pix_fmt", "yuva444p10le", "-alpha_bits", "16", "-vendor", "apl0"]
QTRLE_ARGS = ["-c:v", "qtrle", "-pix_fmt", "argb"]


def find_ffmpeg(configured=""):
    """Locate ffmpeg.exe: configured path, then alongside the app, then PATH."""
    if configured:
        candidate = os.path.abspath(configured)
        if os.path.isfile(candidate):
            return candidate
        log.warn("configured ffmpeg_path does not exist: %s" % candidate)

    here = os.path.dirname(os.path.abspath(__file__))
    roots = [here, os.path.dirname(here), os.path.dirname(os.path.dirname(here))]
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    roots += [exe_dir, os.path.dirname(exe_dir)]
    for root in roots:
        for rel in ("ffmpeg.exe", os.path.join("tools", "ffmpeg.exe"),
                    os.path.join("bin", "ffmpeg.exe")):
            candidate = os.path.join(root, rel)
            if os.path.isfile(candidate):
                return os.path.abspath(candidate)
    return shutil.which("ffmpeg")


def _sequence_paths(directory, stem, frames):
    return [os.path.join(directory, "%s_%04d.png" % (stem, n))
            for n in range(1, frames + 1)]


def verify_files(paths):
    """Return the subset that is missing or zero-length."""
    bad = []
    for path in paths:
        try:
            if os.path.getsize(path) <= 0:
                bad.append(path)
        except OSError:
            bad.append(path)
    return bad


def render_task(app, task, settings, output_dir, warnings, progress=None):
    """Render one task. Returns a per-task result dict; never raises."""
    task_id = task["id"]
    frames = task["frames"]
    stem = os.path.splitext(task["filename"])[0]
    want_mov = settings["format"].startswith("mov")

    seq_dir = os.path.join(output_dir, "%s_png" % stem)
    if not os.path.isdir(seq_dir):
        os.makedirs(seq_dir)

    pattern = os.path.join(seq_dir, "%s_####.png" % stem).replace("\\", "/")
    result = {"id": task_id, "status": "failed", "frames": frames,
              "outputs": [], "warnings": []}

    if progress:
        progress(task_id, 0.0, "building graph")

    graph = None
    try:
        graph = compositor.build(app, task, settings, pattern, result["warnings"])
        if progress:
            progress(task_id, 0.05, "rendering")
        log.info("task %s: rendering frames 1-%d" % (task_id, frames))
        # App.render() blocks in NatronRenderer but returns immediately in the
        # GUI, where the render is queued on a background task - verification
        # would then run against files that do not exist yet. GuiApp offers
        # renderBlocking() for exactly this; use it whenever it is present.
        render_call = getattr(app, "renderBlocking", None) or app.render
        render_call(graph.write_node, 1, frames)
    except Exception as exc:
        result["error"] = "graph build or render raised: %s" % exc
        log.error("task %s: %s" % (task_id, result["error"]))
        if graph is not None:
            graph.destroy()
        return result
    finally:
        if graph is not None and progress:
            progress(task_id, 0.85, "verifying")

    if graph is not None:
        graph.destroy()

    expected = _sequence_paths(seq_dir, stem, frames)
    missing = verify_files(expected)
    if missing:
        result["error"] = ("render produced %d of %d frames; first missing: %s"
                           % (frames - len(missing), frames,
                              os.path.basename(missing[0])))
        log.error("task %s: %s" % (task_id, result["error"]))
        return result

    if not want_mov:
        result["status"] = "completed"
        result["outputs"] = expected
        if progress:
            progress(task_id, 1.0, "done")
        return result

    # -- mux the sequence into a .mov -----------------------------------
    ffmpeg = find_ffmpeg(settings.get("ffmpeg_path", ""))
    mov_path = os.path.join(output_dir, "%s.mov" % stem)
    if not ffmpeg:
        # PNG-with-alpha is a supported deliverable, not a failure. Say it once
        # per job rather than once per task, so a queue of PNG jobs does not
        # read like a wall of warnings.
        message = ("%s requested but ffmpeg.exe is not installed; delivered the "
                   "PNG sequence with alpha instead (see BUILD.md section 6)"
                   % settings["format"])
        log.info("task %s: no ffmpeg, kept the PNG sequence in %s"
                 % (task_id, seq_dir))
        result["warnings"].append(message)
        result["status"] = "completed"
        result["outputs"] = expected
        result["fallback"] = "png_sequence_alpha"
        if progress:
            progress(task_id, 1.0, "done (png fallback)")
        return result

    if progress:
        progress(task_id, 0.9, "encoding mov")
    codec = PRORES_ARGS if settings["format"] == "mov_prores_4444_alpha" else QTRLE_ARGS
    command = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
               "-framerate", repr(float(settings["fps"])),
               "-start_number", "1",
               "-i", os.path.join(seq_dir, "%s_%%04d.png" % stem)] + codec + [mov_path]

    try:
        proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=3600)
    except Exception as exc:
        result["error"] = "ffmpeg could not be started: %s" % exc
        log.error("task %s: %s" % (task_id, result["error"]))
        return result

    if proc.returncode != 0 or verify_files([mov_path]):
        detail = (proc.stdout or b"").decode("utf-8", "replace").strip()[-800:]
        result["error"] = "ffmpeg failed (exit %d): %s" % (proc.returncode, detail)
        log.error("task %s: %s" % (task_id, result["error"]))
        return result

    result["status"] = "completed"
    result["outputs"] = [mov_path]
    if not settings.get("keep_png_sequence", False):
        shutil.rmtree(seq_dir, ignore_errors=True)
    else:
        result["outputs"].extend(expected)
    if progress:
        progress(task_id, 1.0, "done")
    log.info("task %s: wrote %s" % (task_id, mov_path))
    return result
