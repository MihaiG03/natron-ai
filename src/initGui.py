"""Natron GUI startup script - arms the Natron AI V2 watcher.

Natron sources this from every directory on NATRON_PLUGIN_PATH when running
Natron.exe. The module-level functions below are the callables Natron resolves
by name for the menu commands, so they must stay in this script's global
namespace.

The watcher is started here rather than by the panel, so it is running before
anyone opens anything. Startup is deferred with a single-shot timer because at
the moment this script runs the main window does not exist yet, and the status
bar indicator needs it.
"""

import os
import sys


def _natronai_bootstrap():
    """init.py normally ran first; repeat the search so load order cannot matter."""
    candidates = []
    home = os.environ.get("NATRONAI_HOME")
    if home:
        candidates.append(home)
    try:
        candidates.append(os.path.dirname(os.path.abspath(__file__)))
    except NameError:
        pass
    for entry in (os.environ.get("NATRON_PLUGIN_PATH") or "").split(os.pathsep):
        if entry.strip():
            candidates.append(entry.strip())
    candidates.append(os.getcwd())

    for candidate in candidates:
        try:
            if os.path.isdir(os.path.join(candidate, "natronai")):
                root = os.path.abspath(candidate)
                if root not in sys.path:
                    sys.path.insert(0, root)
                return root
        except Exception:
            continue
    return None


_natronai_bootstrap()


def createNatronAiWatcherPanel(app=None):
    """Menu action and panel-restore callback."""
    from natronai import gui_panel
    return gui_panel.create_panel(app)


def natronAiStartWatcher():
    """Arm the watcher and install the status bar indicator."""
    from natronai import config, log, service, statusbar
    try:
        import NatronGui
        app = NatronGui.natron.getGuiInstance(0)
        if app is None:
            return
        running = service.autostart(app)
        statusbar.install(running)
        if not running.running:
            log.info("watcher idle - open Tools > Autonomous Queue Manager to start it")
    except Exception as exc:
        print("Natron AI V2: watcher autostart failed: %s" % exc)


try:
    import NatronGui
    from natronai import branding

    NatronGui.natron.addMenuCommand(
        "Tools/Autonomous Queue Manager (Settings & Logs)",
        "createNatronAiWatcherPanel")
    NatronGui.natron.addMenuCommand(
        "%s/Autonomous Watcher..." % branding.APP_NAME,
        "createNatronAiWatcherPanel")

    # --watcher on the command line forces the watcher on for this launch.
    if os.environ.get("NATRONAI_WATCHER_AUTOSTART") == "1":
        from natronai import config as _config
        _settings = _config.load()
        _settings["watcher_enabled"] = True
        if os.environ.get("NATRONAI_QUEUE_DIR"):
            _settings["queue_dir"] = os.environ["NATRONAI_QUEUE_DIR"]
        _config.save(_settings)

    # The main window is not up yet; come back once Qt is idle.
    try:
        from PySide2.QtCore import QTimer
        QTimer.singleShot(2500, natronAiStartWatcher)
        print("Natron AI V2 watcher scheduled to start")
    except Exception as _timer_error:
        print("Natron AI V2: could not schedule the watcher (%s); "
              "start it from Tools > Autonomous Queue Manager" % _timer_error)
except Exception as _exc:
    print("Natron AI V2 GUI hooks failed to load: %s" % _exc)
