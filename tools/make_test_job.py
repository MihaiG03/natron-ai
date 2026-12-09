"""Write a sample automation job into a queue's pending folder.

    python make_test_job.py --queue "D:\\...\\_queue" --output "D:\\...\\out"

Runs under any CPython 3 as well as natron-python.exe.
"""

import argparse
import json
import os
import sys
import time

TASKS = [
    ("GFX_01", "GFX_01_100kWp_Instalati.mov", 2.0, "100 kWp INSTALATI", "00:00.40", "primary"),
    ("GFX_02", "GFX_02_Economii.mov", 2.5, "ECONOMII REALE\nIN FIECARE LUNA", "00:02.40", "solar"),
    ("GFX_03", "GFX_03_Garantie.mov", 2.0, "25 ANI GARANTIE", "00:04.90", "coral"),
]


def build(output_dir, fps=60.0, width=1080, height=1920,
          fmt="mov_prores_4444_alpha", short=False):
    tasks = []
    for task_id, filename, duration, text, in_point, accent in TASKS:
        if short:
            duration = 0.2
        tasks.append({
            "id": task_id,
            "filename": filename,
            "duration_sec": duration,
            "frames": int(round(duration * fps)),
            "text": text,
            "in_point_timeline": in_point,
            "accent": accent,
        })
    return {
        "version": "2.0",
        "project_name": "DEMO_REEL",
        "output_dir": output_dir.replace("\\", "/"),
        "settings": {
            "width": width,
            "height": height,
            "fps": fps,
            "format": fmt,
            "design_rules": {
                "no_boxes": True,
                "no_cyan": True,
                "style": "floating_kinetic_typography",
                "primary_color": "#FFFFFF",
                "solar_accent": "#FFB800",
                "coral_accent": "#EF4444",
            },
        },
        "tasks": tasks,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue", required=True, help="queue root (contains pending/)")
    parser.add_argument("--output", help="output_dir for the rendered files")
    parser.add_argument("--fps", type=float, default=60.0)
    parser.add_argument("--width", type=int, default=1080)
    parser.add_argument("--height", type=int, default=1920)
    parser.add_argument("--format", default="mov_prores_4444_alpha")
    parser.add_argument("--short", action="store_true",
                        help="12-frame tasks, for a fast self-test")
    args = parser.parse_args(argv)

    queue = os.path.abspath(args.queue)
    pending = os.path.join(queue, "pending")
    if not os.path.isdir(pending):
        os.makedirs(pending)

    output_dir = os.path.abspath(args.output or os.path.join(queue, "_output"))
    if not os.path.isdir(output_dir):
        os.makedirs(output_dir)

    job = build(output_dir, args.fps, args.width, args.height, args.format, args.short)
    name = "job_%s.json" % time.strftime("%Y%m%d_%H%M%S")

    # Write beside the target and rename in, so the watcher never sees a
    # half-written file even without its stability check.
    temp = os.path.join(pending, name + ".tmp")
    final = os.path.join(pending, name)
    with open(temp, "w", encoding="utf-8") as fh:
        json.dump(job, fh, indent=2, ensure_ascii=False)
    os.replace(temp, final)

    print("wrote %s" % final)
    print("output_dir: %s" % output_dir)
    print("%d task(s), %s at %dx%d %.3g fps"
          % (len(job["tasks"]), job["settings"]["format"],
             args.width, args.height, args.fps))
    return 0


if __name__ == "__main__":
    sys.exit(main())
