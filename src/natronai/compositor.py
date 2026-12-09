"""Builds the Natron node graph for one task.

House style is "floating kinetic typography": text on a fully transparent
canvas, one line per layer, staggered so lines rise and fade in sequence with a
slow drift afterwards. No background boxes are ever created, which satisfies
design_rules.no_boxes by construction.

Graph shape for a three-line task:

    Constant (transparent, WxH) -> Text(line 0) -> Text(line 1) -> Text(line 2) -> Write

The text node draws over its source, so chaining composites the lines without
a Merge tree, and every line keeps independent motion because its own position
and colour are what carry the animation. The transparent Constant is the only
thing under the text, so the alpha channel survives to the PNG unchanged.

The OIIO text node anchors a string at the left of its baseline and has no
alignment control, so lines are centred by measuring them with fontmetrics.
"""

import os
import re
import sys

from . import fontmetrics, log

CONSTANT = "net.sf.openfx.ConstantPlugin"
TEXT = "fr.inria.openfx.OIIOText"
WRITE_PNG = "fr.inria.openfx.WritePNG"
DILATE = "net.sf.cimg.CImgDilate"
MERGE = "net.sf.openfx.MergePlugin"
DEFAULT_STROKE_SIZE = 7

# Animation shape.
STAGGER_FRAMES = 3
IN_FRACTION = 0.20
OUT_FRACTION = 0.18
IN_FRAMES_MIN, IN_FRAMES_MAX = 4, 20
RISE_FRACTION = 0.030      # of frame height, how far a line floats up from
DRIFT_FRACTION = 0.010     # of frame height, slow post-entry float
SAFE_WIDTH = 0.86          # fraction of frame width text may occupy
LINE_SPACING = 1.28

DEFAULT_FONT_FILES = ("ariblk.ttf", "segoeuib.ttf", "arialbd.ttf", "DroidSans-Bold.ttf", "DroidSans.ttf")

# Ranges outside the Basic Multilingual Plane are pictographs the OIIO text
# renderer draws as empty boxes; boxes are exactly what the design rules ban.
_EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0000FE00-\U0000FE0F\U00002B00-\U00002BFF]+")


def strip_pictographs(text):
    """Return (clean_text, changed)."""
    cleaned = _EMOJI_RE.sub("", text)
    cleaned = "\n".join(re.sub(r"[ \t]{2,}", " ", line).strip()
                        for line in cleaned.splitlines())
    return cleaned, cleaned != text


# -- font resolution ----------------------------------------------------
def _font_search_dirs():
    dirs = []
    env = os.environ.get("NATRONAI_FONT_DIR")
    if env:
        dirs.append(env)
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    # bin/natron-python.exe -> ../Resources/Fonts
    for root in (os.path.dirname(exe_dir), exe_dir):
        dirs.append(os.path.join(root, "Resources", "Fonts"))
    windir = os.environ.get("WINDIR", r"C:\Windows")
    dirs.append(os.path.join(windir, "Fonts"))
    return [d for d in dirs if os.path.isdir(d)]


def resolve_font(name):
    """Turn a font path, family name or empty string into a usable .ttf path."""
    if name and os.path.isfile(name):
        return os.path.abspath(name)

    dirs = _font_search_dirs()
    if name:
        stem = os.path.splitext(os.path.basename(name))[0].lower().replace(" ", "")
        for directory in dirs:
            try:
                entries = os.listdir(directory)
            except OSError:
                continue
            for entry in entries:
                if not entry.lower().endswith((".ttf", ".otf", ".ttc")):
                    continue
                if os.path.splitext(entry)[0].lower().replace(" ", "") == stem:
                    return os.path.join(directory, entry)
        log.warn("font %r not found; falling back to the bundled face" % name)

    for candidate in DEFAULT_FONT_FILES:
        for directory in dirs:
            path = os.path.join(directory, candidate)
            if os.path.isfile(path):
                return path
    return ""


def fit_font_size(lines, metrics, width, height, requested=None):
    """Largest size that keeps every line inside the safe width."""
    if requested:
        size = float(requested)
    else:
        size = height * 0.085
        if len(lines) > 1:
            size = min(size, (height * 0.55) / (len(lines) * LINE_SPACING))

    widest = max((metrics.text_width(line, size) for line in lines), default=0.0)
    limit = width * SAFE_WIDTH
    if widest > limit > 0:
        # Advance width is linear in point size, so one correction is exact.
        size *= limit / widest
    return max(12.0, size)


def _param(node, name):
    p = node.getParam(name)
    if p is None:
        log.warn("node %s has no parameter %r" % (node.getPluginID(), name))
    return p


def _choice(param, *wanted):
    if param is None:
        return None
    options = param.getOptions()
    for want in wanted:
        for i, opt in enumerate(options):
            if opt.strip().lower() == want.strip().lower():
                param.setValue(i)
                return opt
    for want in wanted:
        for i, opt in enumerate(options):
            if want.strip().lower() in opt.strip().lower():
                param.setValue(i)
                return opt
    log.warn("no option matching %s in %s" % (list(wanted), options))
    return None


class TaskGraph(object):
    """Owns the nodes built for one task so they can be torn down together."""

    def __init__(self, app):
        self.app = app
        self.nodes = []
        self.write_node = None

    def create(self, plugin_id):
        node = self.app.createNode(plugin_id)
        if node is None:
            raise RuntimeError("Natron could not create node %s" % plugin_id)
        self.nodes.append(node)
        return node

    def destroy(self):
        for node in reversed(self.nodes):
            try:
                node.destroy(False)
            except Exception:
                pass
        self.nodes = []
        self.write_node = None


def build(app, task, settings, output_pattern, warnings):
    """Build the graph for one task and return a ready-to-render TaskGraph."""
    width = int(settings["width"])
    height = int(settings["height"])
    frames = int(task["frames"])

    text = task["text"]
    if settings.get("strip_pictographs", True):
        text, changed = strip_pictographs(text)
        if changed:
            warnings.append(
                "task %s: emoji removed - the bundled text renderer draws them as "
                "boxes, which design_rules.no_boxes forbids" % task["id"])

    lines = [l for l in (ln.strip() for ln in text.splitlines()) if l] or [""]

    font_path = resolve_font(task.get("font", ""))
    metrics = fontmetrics.load(font_path) or fontmetrics.EstimatedMetrics()
    if not font_path:
        warnings.append("task %s: no font file found; text width is estimated "
                        "and centring may drift" % task["id"])

    font_size = fit_font_size(lines, metrics, width, height, task.get("font_size"))
    cap = metrics.cap_height_px(font_size)
    line_height = metrics.line_height_px(font_size, LINE_SPACING)
    align = str(task.get("align", "center")).lower()
    is_top_left = "top" in align and "left" in align

    if is_top_left:
        margin_x = float(task.get("margin_x") or (width * 0.05))
        margin_y = float(task.get("margin_y") or (height * 0.07))
        top_baseline = height - margin_y - cap
        rise = height * 0.012
        drift = height * 0.004
    else:
        top_baseline = height * 0.5 + block_height * 0.5 - cap
        rise = height * RISE_FRACTION
        drift = height * DRIFT_FRACTION

    in_frames = int(max(IN_FRAMES_MIN, min(IN_FRAMES_MAX, frames * IN_FRACTION)))
    out_frames = int(max(IN_FRAMES_MIN, min(IN_FRAMES_MAX, frames * OUT_FRACTION)))

    graph = TaskGraph(app)

    # -- transparent canvas ---------------------------------------------
    base = graph.create(CONSTANT)
    _choice(_param(base, "extent"), "size")
    size = _param(base, "size")
    size.setValue(float(width), 0)
    size.setValue(float(height), 1)
    corner = _param(base, "bottomLeft")
    corner.setValue(0.0, 0)
    corner.setValue(0.0, 1)
    _param(base, "reformat").setValue(True)
    colour = _param(base, "color")
    for dim in range(4):
        colour.setValue(0.0, dim)          # fully transparent, premultiplied
    _choice(_param(base, "outputComponents"), "RGBA")

    # -- 1. Black stroke text chain (outline layer) ---------------------
    stroke_upstream = base
    for index, line in enumerate(lines):
        start = 1 + index * STAGGER_FRAMES
        settle = min(start + in_frames, frames)
        fade_out = max(settle + 1, frames - out_frames)
        baseline = top_baseline - index * line_height
        left = margin_x if is_top_left else (width - metrics.text_width(line, font_size)) * 0.5

        node = graph.create(TEXT)
        node.connectInput(0, stroke_upstream)
        _param(node, "text").setValue(line)
        _param(node, "fontSize").setValue(int(round(font_size)))
        if font_path:
            _param(node, "fontName").setValue(font_path)

        position = _param(node, "position")
        position.setValue(left, 0)                       # centred, constant
        position.setValueAtTime(baseline - rise, start, 1)
        position.setValueAtTime(baseline, settle, 1)
        position.setValueAtTime(baseline + drift, frames, 1)

        tint = _param(node, "textColor")
        for dim in range(3):
            tint.setValue(0.0, dim)                      # Pure Black outline
        tint.setValueAtTime(0.0, start, 3)
        tint.setValueAtTime(1.0, settle, 3)
        tint.setValueAtTime(1.0, fade_out, 3)
        tint.setValueAtTime(0.0, frames, 3)

        stroke_upstream = node

    # -- 2. Dilate black stroke -----------------------------------------
    dilate = graph.create(DILATE)
    dilate.connectInput(0, stroke_upstream)
    stroke_size = int(task.get("stroke_size", DEFAULT_STROKE_SIZE))
    _param(dilate, "size").setValue(float(stroke_size), 0)
    _param(dilate, "size").setValue(float(stroke_size), 1)
    if _param(dilate, "premult") is not None:
        _param(dilate, "premult").setValue(True)

    # -- 3. Main colored text chain (White / Solar Gold) ----------------
    main_upstream = base
    for index, line in enumerate(lines):
        start = 1 + index * STAGGER_FRAMES
        settle = min(start + in_frames, frames)
        fade_out = max(settle + 1, frames - out_frames)
        baseline = top_baseline - index * line_height
        left = margin_x if is_top_left else (width - metrics.text_width(line, font_size)) * 0.5

        node = graph.create(TEXT)
        node.connectInput(0, main_upstream)
        _param(node, "text").setValue(line)
        _param(node, "fontSize").setValue(int(round(font_size)))
        if font_path:
            _param(node, "fontName").setValue(font_path)

        position = _param(node, "position")
        position.setValue(left, 0)                       # centred or left, constant
        position.setValueAtTime(baseline - rise, start, 1)
        position.setValueAtTime(baseline, settle, 1)
        position.setValueAtTime(baseline + drift, frames, 1)

        # Determine colour for this line: in multi-line titles with accent, line 0 is primary white and line 1+ is accent
        line_color = task["color"]
        if task.get("line_colors") and index < len(task["line_colors"]):
            line_color = task["line_colors"][index]
        elif len(lines) > 1 and index == 0 and task.get("accent", "").lower() in ("solar", "coral", "#ffb800", "#ef4444"):
            line_color = settings.get("design", {}).get("primary", (1.0, 1.0, 1.0, 1.0))

        tint = _param(node, "textColor")
        alpha = line_color[3]
        for dim in range(3):
            tint.setValue(line_color[dim], dim)
        tint.setValueAtTime(0.0, start, 3)
        tint.setValueAtTime(alpha, settle, 3)
        tint.setValueAtTime(alpha, fade_out, 3)
        tint.setValueAtTime(0.0, frames, 3)

        main_upstream = node

    # -- 4. Merge Main Text over Dilated Black Stroke -------------------
    merge = graph.create(MERGE)
    merge.connectInput(0, dilate)          # B (Background) = Black Outline
    merge.connectInput(1, main_upstream)   # A (Foreground) = Main Colored Text

    # -- 5. Write Node --------------------------------------------------
    writer = graph.create(WRITE_PNG)
    writer.connectInput(0, merge)
    _param(writer, "filename").setValue(output_pattern)
    _choice(_param(writer, "outputComponents"), "RGBA")
    # 'input' takes the format from the Constant's reformat, which is the only
    # place the job's WxH is authoritative - the project format is irrelevant.
    _choice(_param(writer, "formatType"), "input")

    graph.write_node = writer
    log.info("task %s: %d line(s), font %dpx (%s), %d frames at %dx%d"
             % (task["id"], len(lines), int(round(font_size)),
                os.path.basename(font_path) or "estimated", frames, width, height))
    return graph
