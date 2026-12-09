"""The on-disk job queue: pending -> processing -> done | failed.

Claiming a job is a single os.rename into processing/ under a name unique to
this process. rename() is atomic on NTFS and fails if the source has already
been taken, so two Natron AI V2 instances pointed at the same queue can never
render the same job twice - no lock files, no polling races.
"""

import json
import os
import time

from . import log

PENDING = "pending"
PROCESSING = "processing"
DONE = "done"
FAILED = "failed"
SUBDIRS = (PENDING, PROCESSING, DONE, FAILED)

# A file must hold the same size and mtime across this many consecutive scans
# before we touch it, so we never ingest a job that is still being written.
STABLE_SCANS = 2


class JobQueue(object):
    def __init__(self, root):
        self.root = os.path.abspath(str(root).replace("\\", "/"))
        self._stability = {}
        self._instance_tag = "%d_%d" % (os.getpid(), int(time.time()))

    # -- layout ---------------------------------------------------------
    def path(self, *parts):
        return os.path.join(self.root, *parts)

    def ensure_dirs(self):
        for sub in SUBDIRS:
            d = self.path(sub)
            if not os.path.isdir(d):
                os.makedirs(d)
        return self.root

    # -- discovery ------------------------------------------------------
    def scan_pending(self):
        """Return job paths that have been stable long enough to ingest."""
        pending_dir = self.path(PENDING)
        if not os.path.isdir(pending_dir):
            return []

        try:
            names = sorted(os.listdir(pending_dir))
        except OSError as exc:
            log.warn("cannot list %s: %s" % (pending_dir, exc))
            return []

        ready, present = [], set()
        for name in names:
            if not name.lower().endswith(".json"):
                continue
            full = os.path.join(pending_dir, name)
            if not os.path.isfile(full):
                continue
            present.add(full)
            try:
                st = os.stat(full)
            except OSError:
                continue
            sig = (st.st_size, int(st.st_mtime_ns))
            prev_sig, count = self._stability.get(full, (None, 0))
            count = count + 1 if sig == prev_sig else 1
            self._stability[full] = (sig, count)
            if count >= STABLE_SCANS and st.st_size > 0:
                ready.append(full)

        for gone in [p for p in self._stability if p not in present]:
            self._stability.pop(gone, None)
        return ready

    # -- claiming -------------------------------------------------------
    def claim(self, job_path):
        """Atomically move a pending job into processing/. None if lost the race."""
        name = os.path.basename(job_path)
        target = self.path(PROCESSING, "%s.%s" % (name, self._instance_tag))
        try:
            os.rename(job_path, target)
        except OSError as exc:
            # FileNotFoundError: another instance claimed it first.
            # PermissionError: the writer still holds the handle - retry next scan.
            log.info("could not claim %s (%s); leaving it for the next scan" % (name, exc))
            return None
        self._stability.pop(job_path, None)
        return target

    def original_name(self, claimed_path):
        base = os.path.basename(claimed_path)
        suffix = "." + self._instance_tag
        return base[:-len(suffix)] if base.endswith(suffix) else base

    # -- completion -----------------------------------------------------
    def finish(self, claimed_path, record, ok):
        """Write the completion record into done/ or failed/ and drop the claim."""
        bucket = DONE if ok else FAILED
        name = self.original_name(claimed_path)
        stem = os.path.splitext(name)[0]
        out = self.path(bucket, "%s.json" % stem)
        if os.path.exists(out):
            out = self.path(bucket, "%s_%s.json" % (stem, time.strftime("%Y%m%d_%H%M%S")))

        try:
            with open(out, "w", encoding="utf-8") as fh:
                json.dump(record, fh, indent=2, ensure_ascii=False)
        except OSError as exc:
            log.error("could not write completion record %s: %s" % (out, exc))
            return None

        try:
            os.remove(claimed_path)
        except OSError as exc:
            log.warn("completion record written but %s could not be removed: %s"
                     % (claimed_path, exc))
        log.info("job %s -> %s/%s" % (stem, bucket, os.path.basename(out)))
        return out

    def recover_stale(self, max_age_sec=6 * 3600):
        """Return abandoned claims from a crashed run to pending/ on startup."""
        proc = self.path(PROCESSING)
        if not os.path.isdir(proc):
            return 0
        now, recovered = time.time(), 0
        for name in os.listdir(proc):
            full = os.path.join(proc, name)
            if not os.path.isfile(full):
                continue
            try:
                if now - os.stat(full).st_mtime < max_age_sec:
                    continue
                base = name
                for sep in (".json.",):
                    if sep in base:
                        base = base.split(sep)[0] + ".json"
                        break
                dest = self.path(PENDING, base)
                if os.path.exists(dest):
                    continue
                os.rename(full, dest)
                recovered += 1
                log.warn("recovered stale job %s back to pending/" % base)
            except OSError:
                continue
        return recovered


def read_job(path):
    with open(path, "r", encoding="utf-8-sig") as fh:
        return json.load(fh)
