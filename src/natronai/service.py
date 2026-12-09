"""The GUI-side watcher service.

This exists because of a real defect: the first version tied the engine's
lifetime to the settings panel, so nothing polled until the user opened the
panel from the menu and flipped a toggle. A watcher that has to be switched on
by hand is not autonomous. The service now owns the engine, arms itself when
Natron starts, and the panel is only a view onto it.

Polling runs on a QTimer, i.e. on Qt's main thread, **not** on a worker thread.
Natron's Python bindings are not safe to call concurrently: building a node
graph or calling app.render() from a background thread crashes or corrupts the
project. The cost is that the UI is busy while a job renders, which for an
unattended render node is the right trade.
"""

from . import branding, config, log, watcher

try:
    from PySide2.QtCore import QTimer
except Exception:                       # pragma: no cover - PySide2 is bundled
    QTimer = None

_service = None


class WatcherService(object):
    def __init__(self, app):
        self.app = app
        self.engine = None
        self.timer = None
        self.settings = config.load()
        self._status_listeners = []

    # -- observers ------------------------------------------------------
    def add_status_listener(self, fn):
        """fn(state, detail, service) - called on every status change."""
        if fn not in self._status_listeners:
            self._status_listeners.append(fn)
        fn(self.state, self.detail, self)

    def remove_status_listener(self, fn):
        if fn in self._status_listeners:
            self._status_listeners.remove(fn)

    def _publish(self, state, detail):
        for fn in list(self._status_listeners):
            try:
                fn(state, detail, self)
            except Exception:
                pass

    # -- state ----------------------------------------------------------
    @property
    def running(self):
        return self.engine is not None and self.engine.running

    @property
    def state(self):
        return self.engine.state if self.engine else watcher.IDLE

    @property
    def detail(self):
        return self.engine.detail if self.engine else "stopped"

    @property
    def queue_dir(self):
        return self.settings.get("queue_dir", "")

    def status_text(self):
        if not self.running:
            return "Watcher stopped"
        return self.engine.status_text()

    def counters(self):
        if not self.engine:
            return 0, 0
        return self.engine.jobs_done, self.engine.jobs_failed

    # -- control --------------------------------------------------------
    def start(self, queue_dir=None, persist=True):
        if self.running:
            return True
        if queue_dir:
            self.settings["queue_dir"] = queue_dir
        self.settings["watcher_enabled"] = True
        if persist:
            config.save(self.settings)

        self.engine = watcher.WatcherEngine(self.app, self.settings,
                                            on_status=self._publish)
        if not self.engine.start():
            detail = self.engine.detail
            self.engine = None
            self._publish(watcher.ERROR, detail)
            return False

        if QTimer is None:
            log.error("PySide2 is unavailable; the watcher cannot poll in the GUI")
            self._publish(watcher.ERROR, "PySide2 unavailable")
            return False

        interval = int(max(250, float(self.settings["poll_interval_sec"]) * 1000))
        self.timer = QTimer()
        self.timer.setInterval(interval)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        log.info("%s watcher armed in the GUI, polling every %d ms"
                 % (branding.APP_NAME, interval))
        return True

    def stop(self, persist=True):
        if self.timer is not None:
            try:
                self.timer.stop()
            except Exception:
                pass
            self.timer = None
        if self.engine is not None:
            self.engine.stop()
            self.engine = None
        self.settings["watcher_enabled"] = False
        if persist:
            config.save(self.settings)
        self._publish(watcher.IDLE, "stopped")

    def restart(self, queue_dir=None):
        self.stop(persist=False)
        return self.start(queue_dir)

    def _tick(self):
        if not self.running:
            return
        try:
            self.engine.poll_once(force=True)
        except Exception as exc:
            log.error("watcher tick failed: %s" % exc)


def get(app=None):
    """The one service for this Natron session."""
    global _service
    if _service is None:
        if app is None:
            import NatronGui
            app = NatronGui.natron.getGuiInstance(0)
        _service = WatcherService(app)
    return _service


def autostart(app):
    """Arm the watcher on GUI startup unless the user switched it off."""
    service = get(app)
    settings = config.load()
    service.settings = settings

    if not settings.get("watcher_enabled", True):
        log.info("watcher autostart skipped: disabled in settings")
        return service

    queue = settings.get("queue_dir", "")
    if not queue.strip():
        log.warn("watcher autostart skipped: no queue directory configured")
        return service

    if service.start():
        log.info("watcher watching %s" % queue)
    else:
        log.error("watcher could not start: %s" % service.detail)
    return service
