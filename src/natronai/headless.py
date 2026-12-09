"""Headless entry point: NatronRenderer.exe -t watcher_main.py -- --queue <dir>

Parses the watcher CLI arguments, starts the engine and blocks. Used by
NatronAIV2.exe --watcher, which the launcher translates into this call.
"""

import os
import sys

from . import branding, config, log, watcher


def parse_args(argv):
    """Read --queue/--poll/--ffmpeg/--keep-png out of a raw argv list."""
    opts = {}
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("--queue", "-q") and i + 1 < len(argv):
            opts["queue_dir"] = argv[i + 1]
            i += 2
        elif arg.startswith("--queue="):
            opts["queue_dir"] = arg.split("=", 1)[1]
            i += 1
        elif arg == "--poll" and i + 1 < len(argv):
            opts["poll_interval_sec"] = float(argv[i + 1])
            i += 2
        elif arg == "--ffmpeg" and i + 1 < len(argv):
            opts["ffmpeg_path"] = argv[i + 1]
            i += 2
        elif arg == "--keep-png":
            opts["keep_png_sequence"] = True
            i += 1
        elif arg == "--once":
            opts["exit_when_idle"] = True
            i += 1
        else:
            i += 1
    return opts


def main(app, argv=None):
    if argv is None:
        argv = sys.argv[1:]
    cli = parse_args(argv)
    settings = config.load()
    settings.update(cli)
    # The environment variables are how the .bat launcher passes --queue and
    # --once through NatronRenderer, whose own parser would reject unknown flags.
    env_queue = os.environ.get("NATRONAI_QUEUE_DIR")
    if env_queue and "queue_dir" not in cli:
        settings["queue_dir"] = env_queue
    if os.environ.get("NATRONAI_ONCE") == "1":
        settings["exit_when_idle"] = True
    exit_when_idle = bool(settings.pop("exit_when_idle", False))

    print("%s - headless watcher" % branding.banner())
    print("queue: %s" % settings["queue_dir"])

    engine = watcher.WatcherEngine(app, settings,
                                   on_status=lambda s, d: log.info("[%s] %s" % (s, d)))
    if not engine.start():
        print("watcher failed to start: %s" % engine.detail)
        return 2
    print("watching %s - drop job files into pending/ (Ctrl+C to stop)"
          % engine.queue.path("pending"))
    engine.run_forever(exit_when_idle=exit_when_idle)
    print("watcher exited: %d completed, %d failed" % (engine.jobs_done, engine.jobs_failed))
    return 1 if engine.jobs_failed else 0
