"""The Autonomous Queue Manager panel.

Imported only from initGui.py, i.e. only inside Natron.exe - NatronGui does not
exist in NatronRenderer.

The panel does not own the watcher. service.WatcherService does, and it is
already running by the time this panel is opened; the panel binds to it, shows
its status live, and can start or stop it. Closing the panel does not stop the
watcher.
"""

import os
import subprocess

import NatronEngine
import NatronGui

from . import branding, config, log, service, watcher

_panel = None


class WatcherPanel(NatronGui.PyPanel):
    def __init__(self, script_name, label, app):
        NatronGui.PyPanel.__init__(self, script_name, label, True, app)
        self.app = app
        self.service = service.get(app)
        self._syncing = False

        self.enabled = self.createBooleanParam("watcherEnabled", "Autonomous Watcher Mode")
        self.enabled.setAnimationEnabled(False)
        self.enabled.setAddNewLine(True)
        self.enabled.setHelp("Watch the queue folder and render jobs as they arrive.")

        self.queue_dir = self.createStringParam("queueDir", "Queue directory")
        self.queue_dir.setAnimationEnabled(False)
        try:
            self.queue_dir.setType(NatronEngine.StringParam.TypeEnum.eStringTypeDirectoryPath)
        except Exception:
            pass
        self.queue_dir.setHelp("Contains pending/, processing/, done/ and failed/.")

        self.status = self._label_param("status", "Status")
        self.counters = self._label_param("counters", "Jobs")
        self.logfile = self._label_param("logPath", "Log file")

        self.open_queue = self.createButtonParam("openQueue", "Open queue folder")
        self.open_log = self.createButtonParam("openLog", "Open log file")
        self.rescan = self.createButtonParam("rescan", "Scan now")

        self.refreshUserParamsGUI()

        self.queue_dir.setValue(self.service.queue_dir)
        self.enabled.setValue(self.service.running)
        self.service.add_status_listener(self._on_status)

    def _label_param(self, name, label):
        param = self.createStringParam(name, label)
        param.setAnimationEnabled(False)
        try:
            param.setAsLabel()
        except Exception:
            param.setEnabled(False)
        return param

    # -- Natron callbacks ----------------------------------------------
    def onParamChanged(self, param_name):
        if self._syncing:
            return
        if param_name == "watcherEnabled":
            if self.enabled.get():
                if not self.service.start(self.queue_dir.get()):
                    self._syncing = True
                    self.enabled.setValue(False)
                    self._syncing = False
            else:
                self.service.stop()
        elif param_name == "queueDir":
            new_dir = self.queue_dir.get()
            self.service.settings["queue_dir"] = new_dir
            config.save(self.service.settings)
            if self.service.running:
                self.service.restart(new_dir)
        elif param_name == "openQueue":
            self._reveal(self.service.queue_dir)
        elif param_name == "openLog":
            self._reveal(os.path.join(self.service.queue_dir, config.LOG_NAME), is_file=True)
        elif param_name == "rescan":
            if self.service.running:
                self.service.engine.poll_once(force=True)
            else:
                log.warn("watcher is not running; nothing to scan")

    # -- live status ----------------------------------------------------
    def _on_status(self, state, detail, svc):
        self._syncing = True
        try:
            self.status.setValue(svc.status_text())
            done, failed = svc.counters()
            self.counters.setValue("%d completed / %d failed" % (done, failed))
            self.logfile.setValue(os.path.join(svc.queue_dir, config.LOG_NAME)
                                  if svc.queue_dir else "(no queue directory)")
            if self.enabled.get() != svc.running:
                self.enabled.setValue(svc.running)
        except Exception:
            pass
        finally:
            self._syncing = False

    def _reveal(self, target, is_file=False):
        if not target:
            return
        try:
            if is_file:
                if not os.path.isfile(target):
                    log.warn("no log file yet at %s" % target)
                    return
                subprocess.Popen(["explorer", "/select,", os.path.normpath(target)])
            else:
                if not os.path.isdir(target):
                    os.makedirs(target)
                subprocess.Popen(["explorer", os.path.normpath(target)])
        except Exception as exc:
            log.warn("could not open %s: %s" % (target, exc))


def create_panel(app=None):
    """Menu action: create the panel, or raise the existing one."""
    global _panel
    if app is None:
        app = NatronGui.natron.getGuiInstance(0)
    if _panel is None:
        _panel = WatcherPanel("natronAiWatcher",
                              "Autonomous Queue Manager", app)
    app.registerPythonPanel(_panel, "createNatronAiWatcherPanel")
    return _panel
