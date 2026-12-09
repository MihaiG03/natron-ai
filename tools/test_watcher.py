"""Standalone watcher diagnostic for Natron AI V2.

Runs the real engine against a real queue with verbose console tracing, so a
job that is not being picked up can be diagnosed without the GUI in the way.

It must run inside Natron's interpreter, which owns the node graph:

    NatronRenderer.exe -t test_watcher.py

The launcher wraps that:

    test_watcher.bat --queue "C:/NatronAI/_queue" --verbose

Arguments are read from NATRONAI_TEST_ARGS as well as argv, because
NatronRenderer rejects flags it does not recognise.

Exit codes: 0 all jobs completed · 1 a job failed · 2 nothing to do · 3 setup
problem (queue missing, engine not importable).
"""

import os
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in dir() else os.getcwd()


def _bootstrap():
    """Put the natronai package on sys.path, wherever this script was run from."""
    candidates = [os.environ.get("NATRONAI_HOME") or ""]
    candidates.append(_HERE)
    candidates.append(os.path.join(_HERE, "..", "src"))
    candidates.append(os.path.join(os.path.dirname(_HERE), "src"))
    for entry in (os.environ.get("NATRON_PLUGIN_PATH") or "").split(os.pathsep):
        candidates.append(entry.strip())
    for candidate in candidates:
        if not candidate:
            continue
        root = os.path.abspath(candidate)
        if os.path.isdir(os.path.join(root, "natronai")):
            if root not in sys.path:
                sys.path.insert(0, root)
            return root
    return None


ENGINE_ROOT = _bootstrap()


def say(tag, message):
    print("[%s] %s" % (tag, message))
    sys.stdout.flush()


def split_command_line(text):
    """Split a raw Windows command line, honouring quoted paths.

    NATRONAI_TEST_ARGS arrives straight from cmd's %*, so a quoted path like
    "D:/a b/_queue" must survive as one token with its quotes removed.
    """
    import shlex
    lexer = shlex.shlex(text, posix=False)
    lexer.whitespace_split = True
    lexer.commenters = ""
    tokens = []
    for token in lexer:
        if len(token) >= 2 and token[0] == token[-1] and token[0] in "\"'":
            token = token[1:-1]
        tokens.append(token)
    return tokens


def parse_args(argv):
    options = {"queue": None, "verbose": False, "timeout": 900.0, "wait": False}
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("--queue", "-q") and i + 1 < len(argv):
            options["queue"] = argv[i + 1]
            i += 2
        elif arg.startswith("--queue="):
            options["queue"] = arg.split("=", 1)[1]
            i += 1
        elif arg in ("--verbose", "-v"):
            options["verbose"] = True
            i += 1
        elif arg == "--wait":
            options["wait"] = True          # keep watching instead of exiting
            i += 1
        elif arg == "--timeout" and i + 1 < len(argv):
            options["timeout"] = float(argv[i + 1])
            i += 2
        else:
            i += 1
    return options


def main():
    argv = list(sys.argv[1:])
    extra = os.environ.get("NATRONAI_TEST_ARGS", "")
    if extra.strip():
        argv += split_command_line(extra)
    options = parse_args(argv)

    print("=" * 78)
    if ENGINE_ROOT is None:
        say("FATAL", "could not locate the natronai package.")
        say("FATAL", "Set NATRONAI_HOME to the folder that contains natronai\\.")
        return 3

    from natronai import branding, config, jobqueue, log, render, schema, watcher

    say("WATCHER", "%s %s diagnostic" % (branding.APP_NAME, branding.VERSION))
    say("WATCHER", "engine: %s" % ENGINE_ROOT)

    try:
        import NatronEngine
    except ImportError:
        say("FATAL", "NatronEngine is not importable.")
        say("FATAL", "Run this through Natron:  NatronRenderer.exe -t test_watcher.py")
        return 3
    app = NatronEngine.natron.getInstance(0)
    say("WATCHER", "Natron interpreter ready")

    settings = config.load()
    queue_dir = options["queue"] or os.environ.get("NATRONAI_QUEUE_DIR") \
        or settings.get("queue_dir")
    if not queue_dir:
        say("FATAL", "no queue directory given; pass --queue")
        return 3
    queue_dir = os.path.abspath(queue_dir)

    # --- environment report, the part that usually explains a silent watcher
    say("WATCHER", "config file: %s%s"
        % (config.config_path(),
           "" if os.path.isfile(config.config_path()) else "   (does not exist, using defaults)"))
    say("WATCHER", "watcher_enabled in settings: %s" % settings.get("watcher_enabled"))
    say("WATCHER", "queue: %s" % queue_dir)

    queue = jobqueue.JobQueue(queue_dir)
    try:
        queue.ensure_dirs()
    except OSError as error:
        say("FATAL", "cannot create the queue folders: %s" % error)
        return 3
    for name in jobqueue.SUBDIRS:
        say("WATCHER", "  %-11s %s" % (name + "/", queue.path(name)))

    log.set_logfile(queue.path(config.LOG_NAME))
    say("WATCHER", "log file: %s" % queue.path(config.LOG_NAME))

    ffmpeg = render.find_ffmpeg(settings.get("ffmpeg_path", ""))
    say("WATCHER", "ffmpeg: %s" % (ffmpeg or "NOT FOUND - .mov muxing unavailable, "
                                             "PNG sequences with alpha will be kept"))

    pending = [n for n in sorted(os.listdir(queue.path("pending")))
               if n.lower().endswith(".json")] if os.path.isdir(queue.path("pending")) else []
    say("WATCHER", "Monitoring started on %s" % queue.path("pending"))
    say("WATCHER", "%d job file(s) currently pending: %s"
        % (len(pending), ", ".join(pending) if pending else "-"))

    if not pending and not options["wait"]:
        say("WATCHER", "nothing to do. Drop a job into pending/ and run again, "
                       "or pass --wait to keep watching.")
        return 2

    # --- trace every task the engine renders ---------------------------
    seen = {}

    def on_status(state, detail):
        if options["verbose"]:
            say("STATUS", "%-10s %s" % (state, detail))

    engine = watcher.WatcherEngine(app, settings, on_status=on_status)
    engine.settings["queue_dir"] = queue_dir
    if not engine.start():
        say("FATAL", "watcher failed to start: %s" % engine.detail)
        return 3

    original_process = engine.process

    def traced_process(claimed_path):
        name = engine.queue.original_name(claimed_path)
        say("WATCHER", "Found job file: %s. Reading payload..." % name)
        try:
            raw = jobqueue.read_job(claimed_path)
            job = schema.validate_job(raw, claimed_path)
            say("WATCHER", "  project    : %s" % job["project_name"])
            say("WATCHER", "  output_dir : %s" % job["output_dir"])
            settings_line = job["settings"]
            say("WATCHER", "  format     : %dx%d @ %.4g fps, %s"
                % (settings_line["width"], settings_line["height"],
                   settings_line["fps"], settings_line["format"]))
            for task in job["tasks"]:
                say("AI ENGINE", "Processing %s: %r (%d frames, %.4g s)"
                    % (task["id"], task["text"], task["frames"], task["duration_sec"]))
                say("RENDER", "Generating node graph & rendering output to %s"
                    % os.path.join(job["output_dir"], task["filename"]))
            for warning in job["warnings"]:
                say("WARN", warning)
        except Exception as error:
            say("ERROR", "payload could not be read: %s" % error)
        return original_process(claimed_path)

    engine.process = traced_process

    started = time.time()
    deadline = started + options["timeout"]
    idle_since = time.time()

    try:
        while engine.running and time.time() < deadline:
            if engine.poll_once(force=True):
                idle_since = time.time()
            else:
                if not options["wait"] and time.time() - idle_since > 3.0:
                    break
                time.sleep(0.25)
    except KeyboardInterrupt:
        say("WATCHER", "interrupted")
    finally:
        engine.stop()

    # --- verdict --------------------------------------------------------
    print("-" * 78)
    for name in sorted(os.listdir(queue.path("done"))):
        record_path = os.path.join(queue.path("done"), name)
        record = _read_json(record_path)
        if not record or record.get("source_job") not in seen:
            pass
        outputs = []
        for task in (record or {}).get("tasks", []):
            outputs.extend(task.get("outputs", []))
        existing = [p for p in outputs if os.path.isfile(p) and os.path.getsize(p) > 0]
        say("COMPLETE", "Render verified (%d/%d file(s) on disk). %s is in done/"
            % (len(existing), len(outputs), name))

    failed_dir = queue.path("failed")
    failures = [n for n in sorted(os.listdir(failed_dir))] if os.path.isdir(failed_dir) else []
    for name in failures:
        record = _read_json(os.path.join(failed_dir, name)) or {}
        say("FAILED", "%s: %s" % (name, record.get("error", "see the record")))

    say("WATCHER", "finished in %.1f s - %d completed, %d failed"
        % (time.time() - started, engine.jobs_done, engine.jobs_failed))
    print("=" * 78)

    if engine.jobs_failed:
        return 1
    if engine.jobs_done:
        return 0
    return 2


def _read_json(path):
    import json
    try:
        with open(path, "r", encoding="utf-8-sig") as handle:
            return json.load(handle)
    except Exception:
        return None


if __name__ == "__main__":
    _code = main()
    say("EXIT", "code %d" % _code)
    sys.exit(_code)
