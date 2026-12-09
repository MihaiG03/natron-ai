"""The autonomous watcher engine.

The engine is a state machine driven by poll_once(). Two drivers exist:

  * headless - run_forever() below, a plain loop in NatronRenderer
  * GUI      - a QTimer in gui_panel.py

Both call poll_once() on Natron's main thread. Nothing in this module touches
the node graph from a worker thread, because Natron's Python bindings are not
safe to call concurrently.
"""

import os
import time
import traceback

from . import branding, config, jobqueue, log, render, schema

IDLE = "idle"
WATCHING = "watching"
RENDERING = "rendering"
COMPLETED = "completed"
ERROR = "error"


class WatcherEngine(object):
    def __init__(self, app, settings, on_status=None):
        self.app = app
        self.settings = settings
        self.on_status = on_status
        self.queue = None
        self.state = IDLE
        self.detail = "stopped"
        self.running = False
        self.jobs_done = 0
        self.jobs_failed = 0
        self._last_poll = 0.0

    # -- status ---------------------------------------------------------
    def _set_status(self, state, detail):
        self.state, self.detail = state, detail
        if self.on_status:
            try:
                self.on_status(state, detail)
            except Exception:
                pass

    def status_text(self):
        if self.state == WATCHING:
            return "Watching..."
        if self.state == RENDERING:
            return "Rendering [%s]..." % self.detail
        if self.state == COMPLETED:
            return "Job Completed - %s" % self.detail
        if self.state == ERROR:
            return "Error - %s" % self.detail
        return "Idle"

    # -- lifecycle ------------------------------------------------------
    def start(self):
        queue_dir = self.settings.get("queue_dir") or ""
        if not queue_dir.strip():
            self._set_status(ERROR, "no queue directory configured")
            return False
        self.queue = jobqueue.JobQueue(queue_dir)
        try:
            self.queue.ensure_dirs()
        except OSError as exc:
            self._set_status(ERROR, "cannot create queue folders: %s" % exc)
            log.error("cannot create queue folders under %s: %s" % (queue_dir, exc))
            return False

        log.set_logfile(self.queue.path(config.LOG_NAME))
        log.info("%s watcher starting on %s" % (branding.APP_NAME, self.queue.root))
        try:
            self.queue.recover_stale(float(self.settings.get("recover_stale_after_sec", 21600)))
        except Exception as exc:
            log.warn("stale-job recovery skipped: %s" % exc)

        self.running = True
        self._set_status(WATCHING, self.queue.root)
        return True

    def stop(self):
        self.running = False
        self._set_status(IDLE, "stopped")
        log.info("watcher stopped")

    # -- the loop -------------------------------------------------------
    def poll_once(self, force=False):
        """Claim and process at most one job. Safe to call at any rate."""
        if not self.running or self.queue is None:
            return False
        now = time.time()
        if not force and now - self._last_poll < float(self.settings["poll_interval_sec"]):
            return False
        self._last_poll = now

        try:
            pending = self.queue.scan_pending()
        except Exception as exc:
            log.error("scan failed: %s" % exc)
            return False
        if not pending:
            if self.state not in (WATCHING, COMPLETED):
                self._set_status(WATCHING, self.queue.root)
            return False

        claimed = self.queue.claim(pending[0])
        if claimed is None:
            return False
        try:
            self.process(claimed)
        except Exception:
            # A job must never take the watcher down with it.
            detail = traceback.format_exc()
            log.error("unhandled error processing %s:\n%s" % (claimed, detail))
            try:
                self.queue.finish(claimed, {
                    "status": "failed",
                    "error": "unhandled watcher error",
                    "traceback": detail,
                    "finished_at": _stamp(),
                }, ok=False)
            except Exception:
                pass
            self.jobs_failed += 1
            self._set_status(ERROR, "see natronai_watcher.log")
        return True

    def run_forever(self, exit_when_idle=False, idle_grace_sec=3.0):
        """Headless driver. Returns when stop() is called or on interrupt.

        exit_when_idle turns the watcher into a batch runner: it drains the
        queue and returns once nothing new has arrived for idle_grace_sec.
        That is what --once uses, and what the self-test relies on.
        """
        idle_since = time.time()
        try:
            while self.running:
                if self.poll_once():
                    idle_since = time.time()
                else:
                    if exit_when_idle and time.time() - idle_since >= idle_grace_sec:
                        log.info("queue drained; exiting (--once)")
                        break
                    time.sleep(min(0.5, float(self.settings["poll_interval_sec"])))
        except KeyboardInterrupt:
            log.info("interrupted")
        finally:
            self.stop()

    # -- one job --------------------------------------------------------
    def process(self, claimed_path):
        name = self.queue.original_name(claimed_path)
        started = _stamp()
        log.info("ingesting %s" % name)

        record = {
            "status": "failed",
            "source_job": name,
            "engine": "%s %s" % (branding.APP_NAME, branding.VERSION),
            "started_at": started,
        }

        try:
            raw = jobqueue.read_job(claimed_path)
        except Exception as exc:
            record["error"] = "job file is not valid JSON: %s" % exc
            record["finished_at"] = _stamp()
            self.queue.finish(claimed_path, record, ok=False)
            self.jobs_failed += 1
            self._set_status(ERROR, "invalid JSON in %s" % name)
            return

        try:
            job = schema.validate_job(raw, claimed_path)
        except schema.JobError as exc:
            record["error"] = "schema validation failed: %s" % exc
            record["finished_at"] = _stamp()
            record["job"] = raw if isinstance(raw, dict) else None
            self.queue.finish(claimed_path, record, ok=False)
            self.jobs_failed += 1
            self._set_status(ERROR, "invalid job %s: %s" % (name, exc))
            return

        job["settings"]["ffmpeg_path"] = self.settings.get("ffmpeg_path", "")
        job["settings"]["keep_png_sequence"] = bool(self.settings.get("keep_png_sequence", False))
        job["settings"]["strip_pictographs"] = bool(self.settings.get("strip_pictographs", True))

        record.update({
            "version": job["version"],
            "project_name": job["project_name"],
            "output_dir": job["output_dir"],
            "warnings": list(job["warnings"]),
        })

        try:
            if not os.path.isdir(job["output_dir"]):
                os.makedirs(job["output_dir"])
        except OSError as exc:
            record["error"] = "cannot create output_dir %s: %s" % (job["output_dir"], exc)
            record["finished_at"] = _stamp()
            self.queue.finish(claimed_path, record, ok=False)
            self.jobs_failed += 1
            self._set_status(ERROR, record["error"])
            return

        self._prepare_project(job)

        total = len(job["tasks"])
        results = []
        for index, task in enumerate(job["tasks"]):
            def progress(task_id, fraction, phase, _i=index):
                overall = (_i + max(0.0, min(1.0, fraction))) / float(total)
                self._set_status(RENDERING, "%s %d%% - %s (%d/%d)"
                                 % (task_id, int(overall * 100), phase, _i + 1, total))
            progress(task["id"], 0.0, "queued")
            results.append(render.render_task(
                self.app, task, job["settings"], job["output_dir"],
                record["warnings"], progress))

        record["tasks"] = results
        for item in results:
            for message in item.pop("warnings", []) or []:
                # The same advisory raised by every task is one fact about the
                # job, not N problems.
                if message not in record["warnings"]:
                    record["warnings"].append(message)

        failed = [r for r in results if r["status"] != "completed"]
        record["finished_at"] = _stamp()
        record["duration_sec"] = round(time.time() - _parse(started), 2)

        if failed:
            record["status"] = "failed"
            record["error"] = "%d of %d task(s) failed" % (len(failed), total)
            self.queue.finish(claimed_path, record, ok=False)
            self.jobs_failed += 1
            self._set_status(ERROR, "%s: %s" % (name, record["error"]))
        else:
            record["status"] = "completed"
            self.queue.finish(claimed_path, record, ok=True)
            self.jobs_done += 1
            self._set_status(COMPLETED, "%s (%d task(s))" % (job["project_name"], total))

    def _prepare_project(self, job):
        """Match the Natron project to the job's fps and length."""
        try:
            fps = self.app.getProjectParam("frameRate")
            if fps is not None:
                fps.setValue(float(job["settings"]["fps"]))
            longest = max(t["frames"] for t in job["tasks"])
            frame_range = self.app.getProjectParam("frameRange")
            if frame_range is not None:
                frame_range.setValue(1, 0)
                frame_range.setValue(int(longest), 1)
        except Exception as exc:
            log.warn("could not apply project settings: %s" % exc)


def _stamp():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def _parse(stamp):
    try:
        return time.mktime(time.strptime(stamp, "%Y-%m-%dT%H:%M:%S"))
    except Exception:
        return time.time()
