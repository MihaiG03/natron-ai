"""Validation and normalisation for automation job files (JSON schema v2.0).

Validation is strict about anything that would produce a wrong render
(resolution, fps, frame counts, colours) and permissive about everything else,
so a job written by hand still runs. `validate_job` returns a normalised dict
and never raises for recoverable problems - those become warnings carried
through to the completion record.
"""

import os
import re

SCHEMA_VERSION = "2.0"

DEFAULT_SETTINGS = {
    "width": 1080,
    "height": 1920,
    "fps": 60.0,
    "format": "png_sequence_alpha",
}

# Output formats the engine understands.
FORMAT_MOV_PRORES = "mov_prores_4444_alpha"
FORMAT_MOV_QTRLE = "mov_qtrle_alpha"
FORMAT_PNG = "png_sequence_alpha"
KNOWN_FORMATS = (FORMAT_MOV_PRORES, FORMAT_MOV_QTRLE, FORMAT_PNG)

_HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_TIMECODE_RE = re.compile(r"^(?:(\d+):)?(\d{1,2})[.:](\d{1,3})$")


class JobError(Exception):
    """Raised only for problems that make a job unrenderable."""


def hex_to_rgba(value, default=(1.0, 1.0, 1.0, 1.0)):
    """'#FFB800' or '#FFB800FF' -> linear-ish 0..1 RGBA tuple.

    Natron colour params are linear; the sRGB->linear conversion below keeps
    brand hex values looking like the designer intended rather than washed out.
    """
    if not isinstance(value, str):
        return default
    m = _HEX_RE.match(value.strip())
    if not m:
        return default
    h = m.group(1)
    comps = [int(h[i:i + 2], 16) / 255.0 for i in range(0, len(h), 2)]
    if len(comps) == 3:
        comps.append(1.0)
    return tuple(_srgb_to_linear(c) for c in comps[:3]) + (comps[3],)


def _srgb_to_linear(c):
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def is_cyan(rgba):
    """True when a colour sits in the cyan wedge, for design_rules.no_cyan."""
    r, g, b = rgba[0], rgba[1], rgba[2]
    mx, mn = max(r, g, b), min(r, g, b)
    if mx - mn < 0.08 or mx < 0.08:
        return False  # greys and near-black have no meaningful hue
    if mx == r:
        hue = 60.0 * (((g - b) / (mx - mn)) % 6)
    elif mx == g:
        hue = 60.0 * (((b - r) / (mx - mn)) + 2)
    else:
        hue = 60.0 * (((r - g) / (mx - mn)) + 4)
    return 165.0 <= hue <= 200.0


def timecode_to_frames(value, fps):
    """'00:00.40' / '01:23.500' / '2.5' -> frame offset. Returns None if unset."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return int(round(float(value) * fps))
    m = _TIMECODE_RE.match(str(value).strip())
    if not m:
        return None
    minutes = int(m.group(1) or 0)
    seconds = int(m.group(2))
    frac_txt = m.group(3)
    # '40' in '00:00.40' is hundredths; '500' is milliseconds.
    frac = int(frac_txt) / float(10 ** len(frac_txt))
    return int(round((minutes * 60 + seconds + frac) * fps))


def _as_positive_int(value, name, warnings, default):
    try:
        n = int(value)
        if n <= 0:
            raise ValueError
        return n
    except (TypeError, ValueError):
        warnings.append("%s=%r is not a positive integer; using %d" % (name, value, default))
        return default


def validate_job(data, source_path=""):
    """Normalise a parsed job dict. Raises JobError only when unrenderable."""
    warnings = []
    if not isinstance(data, dict):
        raise JobError("job root must be a JSON object")

    version = str(data.get("version", SCHEMA_VERSION))
    if version.split(".")[0] != "2":
        warnings.append("job version %r is not 2.x; parsing with the v2 reader" % version)

    project_name = data.get("project_name") or os.path.splitext(
        os.path.basename(source_path))[0] or "untitled"

    output_dir = data.get("output_dir")
    if not output_dir or not str(output_dir).strip():
        raise JobError("output_dir is required")
    output_dir = os.path.abspath(str(output_dir).replace("\\", "/"))

    raw_settings = data.get("settings") or {}
    if not isinstance(raw_settings, dict):
        warnings.append("settings is not an object; using defaults")
        raw_settings = {}

    width = _as_positive_int(raw_settings.get("width", DEFAULT_SETTINGS["width"]),
                             "settings.width", warnings, DEFAULT_SETTINGS["width"])
    height = _as_positive_int(raw_settings.get("height", DEFAULT_SETTINGS["height"]),
                              "settings.height", warnings, DEFAULT_SETTINGS["height"])
    try:
        fps = float(raw_settings.get("fps", DEFAULT_SETTINGS["fps"]))
        if fps <= 0:
            raise ValueError
    except (TypeError, ValueError):
        warnings.append("settings.fps is invalid; using %.1f" % DEFAULT_SETTINGS["fps"])
        fps = DEFAULT_SETTINGS["fps"]

    fmt = str(raw_settings.get("format", DEFAULT_SETTINGS["format"])).strip().lower()
    if fmt not in KNOWN_FORMATS:
        warnings.append("unknown format %r; rendering a PNG sequence with alpha" % fmt)
        fmt = FORMAT_PNG

    rules = raw_settings.get("design_rules") or {}
    if not isinstance(rules, dict):
        rules = {}
    design = {
        "no_boxes": bool(rules.get("no_boxes", True)),
        "no_cyan": bool(rules.get("no_cyan", True)),
        "style": str(rules.get("style", "floating_kinetic_typography")),
        "primary": hex_to_rgba(rules.get("primary_color", "#FFFFFF")),
        "solar": hex_to_rgba(rules.get("solar_accent", "#FFB800")),
        "coral": hex_to_rgba(rules.get("coral_accent", "#EF4444")),
        "font": str(rules.get("font", "") or ""),
    }
    if design["no_cyan"]:
        for key in ("primary", "solar", "coral"):
            if is_cyan(design[key]):
                warnings.append(
                    "design_rules.no_cyan is set but %s is a cyan hue; left unchanged" % key)

    raw_tasks = data.get("tasks")
    if not isinstance(raw_tasks, list) or not raw_tasks:
        raise JobError("tasks must be a non-empty array")

    tasks, seen_ids = [], set()
    for index, raw in enumerate(raw_tasks):
        if not isinstance(raw, dict):
            warnings.append("task #%d is not an object; skipped" % index)
            continue
        task = _validate_task(raw, index, fps, design, warnings)
        if task["id"] in seen_ids:
            task["id"] = "%s_%d" % (task["id"], index)
            warnings.append("duplicate task id; renamed to %s" % task["id"])
        seen_ids.add(task["id"])
        tasks.append(task)

    if not tasks:
        raise JobError("no renderable tasks in job")

    return {
        "version": SCHEMA_VERSION,
        "project_name": str(project_name),
        "output_dir": output_dir,
        "settings": {
            "width": width, "height": height, "fps": fps,
            "format": fmt, "design": design,
        },
        "tasks": tasks,
        "warnings": warnings,
    }


def _validate_task(raw, index, fps, design, warnings):
    task_id = str(raw.get("id") or "TASK_%02d" % (index + 1)).strip()
    text = raw.get("text")
    if text is None:
        text = ""
    text = str(text)
    if not text.strip():
        warnings.append("task %s has empty text; it will render as an empty frame" % task_id)

    frames = raw.get("frames")
    duration = raw.get("duration_sec")
    if frames is None and duration is None:
        warnings.append("task %s has neither frames nor duration_sec; using 2s" % task_id)
        frames = int(round(2.0 * fps))
    elif frames is None:
        frames = int(round(float(duration) * fps))
    else:
        frames = _as_positive_int(frames, "task %s frames" % task_id, warnings,
                                  int(round(float(duration or 2.0) * fps)))
        if duration is not None:
            expected = int(round(float(duration) * fps))
            # A mismatch means the job author changed one field and not the other.
            if abs(expected - frames) > 1:
                warnings.append(
                    "task %s: frames=%d disagrees with duration_sec=%s at %.3g fps "
                    "(=%d frames); using frames" % (task_id, frames, duration, fps, expected))

    filename = raw.get("filename") or "%s.mov" % task_id
    filename = os.path.basename(str(filename))

    colour_key = str(raw.get("accent", "primary")).lower()
    colour = {"primary": design["primary"], "solar": design["solar"],
              "coral": design["coral"]}.get(colour_key)
    if colour is None:
        colour = hex_to_rgba(raw.get("accent"), design["primary"])
    if design["no_cyan"] and is_cyan(colour):
        warnings.append("task %s uses a cyan accent against design_rules.no_cyan" % task_id)

    line_colors = []
    if "line_colors" in raw and isinstance(raw["line_colors"], list):
        for c in raw["line_colors"]:
            line_colors.append(hex_to_rgba(c, design["primary"]))

    return {
        "id": task_id,
        "filename": filename,
        "text": text,
        "frames": max(1, int(frames)),
        "duration_sec": float(duration) if duration is not None else frames / float(fps),
        "in_point_frames": timecode_to_frames(raw.get("in_point_timeline"), fps),
        "in_point_timeline": raw.get("in_point_timeline"),
        "color": colour,
        "accent": colour_key,
        "line_colors": line_colors,
        "stroke_size": raw.get("stroke_size"),
        "margin_x": raw.get("margin_x"),
        "margin_y": raw.get("margin_y"),
        "font_size": raw.get("font_size"),
        "font": str(raw.get("font", design["font"]) or ""),
        "align": str(raw.get("align", "center")).lower(),
    }
